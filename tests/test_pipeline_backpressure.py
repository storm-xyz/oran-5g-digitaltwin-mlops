"""
Kafka consumer behaviour during long outages: pause/resume, retained records,
bounded forwarding. confluent_kafka and influx_writer are stubbed, so this runs
without Docker. The live counterpart is evaluation/outage_test.py.

    python -m pytest tests/test_pipeline_backpressure.py
"""

import json
import signal
import sys
import threading
import time
import types
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def kc(monkeypatch, tmp_path):
    kafka = types.ModuleType("confluent_kafka")
    kafka.Consumer = object
    kafka.KafkaError = type("KafkaError", (), {"_PARTITION_EOF": -191})
    kafka.KafkaException = type("KafkaException", (Exception,), {})
    influx = types.ModuleType("influx_writer")
    influx.InfluxWriter = object
    monkeypatch.setitem(sys.modules, "confluent_kafka", kafka)
    monkeypatch.setitem(sys.modules, "influx_writer", influx)
    monkeypatch.syspath_prepend(str(ROOT / "data_pipeline"))
    monkeypatch.delitem(sys.modules, "kafka_consumer", raising=False)
    import kafka_consumer as module
    monkeypatch.setattr(module, "HEARTBEAT_FILE", str(tmp_path / "hb"))
    monkeypatch.setattr(module, "STATS_FILE", str(tmp_path / "stats.json"))
    yield module
    sys.modules.pop("kafka_consumer", None)


class Message:
    def __init__(self, value):
        self._value = value

    def error(self):
        return None

    def value(self):
        return self._value


class FakeKafka:
    """One partition; like the real client, poll() returns nothing while paused."""

    def __init__(self, messages):
        self.messages, self.position, self.committed, self.paused = messages, 0, 0, False

    def subscribe(self, topics): pass
    def assignment(self): return ["p0"]
    def pause(self, parts): self.paused = True
    def resume(self, parts): self.paused = False
    def close(self): pass

    def poll(self, timeout):
        if self.paused or self.position >= len(self.messages):
            time.sleep(0.001)
            return None
        self.position += 1
        return Message(self.messages[self.position - 1])

    def commit(self, asynchronous):
        self.committed = self.position


def test_long_influx_outage_pauses_then_recovers_without_loss(kc, monkeypatch):
    kc_total, limit = 60, 20
    monkeypatch.setattr(kc, "MAX_PENDING_RECORDS", limit)
    monkeypatch.setattr(kc, "MAX_BUFFER_SIZE", 5)
    monkeypatch.setattr(kc, "MAX_BUFFER_AGE_SEC", 0.01)
    monkeypatch.setattr(kc, "FLUSH_RETRY_BASE_SEC", 0.005)
    monkeypatch.setattr(kc, "FLUSH_RETRY_MAX_SEC", 0.02)
    monkeypatch.setattr(signal, "signal", lambda *a: None)
    messages = [json.dumps({"cell_id": "A", "n": n}).encode() for n in range(kc_total)]
    messages.insert(3, b"{broken")
    kafka, stored, sent, down = FakeKafka(messages), [], [], threading.Event()
    down.set()

    class Writer:
        def health_check(self): return True
        def close(self): pass

        def write_batch(self, records):
            assert len(records) <= limit
            if down.is_set():
                return False
            stored.extend(r["n"] for r in records)
            return True

    monkeypatch.setattr(kc, "InfluxWriter", Writer)
    monkeypatch.setattr(kc, "Consumer", lambda conf: kafka)
    monkeypatch.setattr(kc, "forward_to_fastapi", lambda url, key, batch: sent.extend(r["n"] for r in batch) or ("ok", 0))
    monkeypatch.setattr(kc, "running", True)
    thread = threading.Thread(target=kc.main, daemon=True)
    thread.start()

    def wait(condition):
        end = time.time() + 5
        while not condition() and time.time() < end:
            time.sleep(0.005)
        return condition()

    try:
        assert wait(lambda: kafka.paused), "backpressure never paused"
        assert kafka.committed == 0, "offsets committed for records that were never stored"
        down.clear()
        assert wait(lambda: len(stored) == kc_total), f"stalled after recovery at {len(stored)}"
        assert wait(lambda: len(sent) == kc_total)
    finally:
        kc.running = False
        thread.join(5)
    assert stored == sent == list(range(kc_total))
    assert kafka.committed == len(messages) and not kafka.paused
    stats = json.loads(Path(kc.STATS_FILE).read_text())
    assert (stats["written"], stats["invalid"], stats["pauses"], stats["resumes"]) == (kc_total, 1, 1, 1)


def test_partitions_assigned_while_paused_are_paused_too(kc):
    calls = []
    consumer = types.SimpleNamespace(assignment=lambda: ["new"], pause=calls.append, resume=None)
    assert kc.apply_backpressure(consumer, kc.MAX_BUFFER_SIZE, True) is True
    assert calls == [["new"]]


def test_forward_queue_is_bounded_ordered_and_accounted(kc, monkeypatch):
    monkeypatch.setattr(kc, "FORWARD_RETRY_BASE_SEC", 0.005)
    down, sent = threading.Event(), []
    down.set()
    old = (datetime.now(timezone.utc) - timedelta(seconds=120)).isoformat()

    def send(batch):
        if down.is_set():
            return "retry", 0
        sent.extend(r["n"] for r in batch)
        return "ok", sum(r["n"] == 95 for r in batch)

    forwarder = kc.Forwarder(send, max_queue=10, batch=4)
    forwarder.submit([{"n": n, "timestamp": old} for n in range(100)])
    assert forwarder.snapshot()["queued"] == 10
    down.clear()
    end = time.time() + 5
    while forwarder.snapshot()["queued"] and time.time() < end:
        time.sleep(0.005)
    forwarder.close()
    s = forwarder.snapshot()
    assert sent == list(range(90, 100))
    assert s["submitted"] == s["forwarded"] + s["rejected"] + s["dropped_overflow"] + s["dropped_shutdown"] == 100
    assert (s["forwarded_late"], s["rejected"], s["dropped_overflow"]) == (10, 1, 90)


@pytest.mark.parametrize("error,expected", [
    (urllib.error.URLError("refused"), "retry"), (TimeoutError(), "retry"),
    (urllib.error.HTTPError("u", 503, "x", {}, None), "retry"),
    (urllib.error.HTTPError("u", 401, "x", {}, None), "rejected"),
    (urllib.error.HTTPError("u", 422, "x", {}, None), "rejected")])
def test_only_temporary_failures_are_retried(kc, monkeypatch, error, expected):
    def fail(*a, **k):
        raise error
    monkeypatch.setattr(kc.urllib.request, "urlopen", fail)
    assert kc.forward_to_fastapi("http://x", "k", [{"cell_id": "A"}]) == (expected, 0)


def test_a_reading_with_a_bad_value_does_not_block_the_batch(kc, monkeypatch):
    sent = []

    class Answer:
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def read(self): return b'{"rejected": [{"index": 1, "error": "x"}]}'
    monkeypatch.setattr(kc.urllib.request, "urlopen", lambda req, timeout: sent.extend(json.loads(req.data)) or Answer())
    batch = [{"cell_id": "A"}, {"cell_id": "B", "sinr_avg": "bad"}, {"cell_id": "C", "sinr_avg": 99}]
    assert kc.forward_to_fastapi("http://x", "k", batch) == ("ok", 2)
    assert [r["cell_id"] for r in sent] == ["A", "C"]
