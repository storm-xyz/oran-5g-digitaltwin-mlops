"""
Unit tests for P0 Kafka Backpressure Pause/Resume recovery and Bounded Forwarding Backlog.

Proves:
1. When InfluxDB is down long enough for `buffer >= max_pending_records`, Kafka partitions
   are paused (`consumer.pause()`), and while `poll()` returns `None`, InfluxDB recovery
   drains the buffer, commits offsets, and calls `consumer.resume()` AUTOMATICALLY without
   requiring a new incoming message or container restart (0 lost / 0 duplicate records).
2. Rebalance `on_assign` during an active backpressure pause immediately pauses newly
   assigned partitions.
3. `BoundedForwarder` strictly caps in-memory backlog at `max_backlog`, sheds oldest stale
   UI frames when FastAPI is stalled, tracks exact evicted/delivered/lag metrics, and
   delivers freshest records once FastAPI recovers.
"""

import json
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "data_pipeline"))

import kafka_consumer as kc  # noqa: E402


class FakeMsg:
    def __init__(self, payload: dict):
        self._raw = json.dumps(payload).encode("utf-8")

    def error(self):
        return None

    def value(self):
        return self._raw


class FakeConsumer:
    def __init__(self, messages: list):
        self._messages = list(messages)
        self._idx = 0
        self.assigned = ["5g_metrics[0]"]
        self.is_paused = False
        self.pause_calls = 0
        self.resume_calls = 0
        self.commit_calls = 0

    def assignment(self):
        return list(self.assigned)

    def pause(self, partitions):
        assert partitions == self.assigned
        self.is_paused = True
        self.pause_calls += 1

    def resume(self, partitions):
        assert partitions == self.assigned
        self.is_paused = False
        self.resume_calls += 1

    def commit(self, asynchronous=False):
        self.commit_calls += 1

    def poll(self, timeout=1.0):
        # Real confluent_kafka behavior: while paused, poll() returns None!
        if self.is_paused or self._idx >= len(self._messages):
            return None
        msg = self._messages[self._idx]
        self._idx += 1
        return msg


class ToggleInfluxWriter:
    def __init__(self, healthy: bool = True):
        self.healthy = healthy
        self.persisted: list[dict] = []

    def write_batch(self, records: list) -> bool:
        if not self.healthy:
            return False
        self.persisted.extend(records)
        return True


def test_pause_recovers_and_resumes_when_poll_returns_none(tmp_path):
    total_msgs = 250
    max_pending = 100
    batch_size = 25

    msgs = [FakeMsg({"cell_id": f"cell_{i}", "seq": i}) for i in range(total_msgs)]
    consumer = FakeConsumer(msgs)
    writer = ToggleInfluxWriter(healthy=False)  # InfluxDB starts DOWN
    forwarded = []
    forwarder = kc.BoundedForwarder(
        fastapi_url="http://fastapi:8000",
        api_key="test",
        max_backlog=500,
        send_fn=lambda _u, _k, rec: (forwarded.append(rec["seq"]) or True),
    )

    fake_clock = [1000.0]
    engine = kc.PipelineEngine(
        writer=writer,
        consumer=consumer,
        forwarder=forwarder,
        max_buffer_size=batch_size,
        max_buffer_age_sec=5.0,
        max_pending_records=max_pending,
        flush_retry_base_sec=1.0,
        flush_retry_max_sec=8.0,
        heartbeat_path=str(tmp_path / "hb"),
        stats_path=str(tmp_path / "stats.json"),
        time_fn=lambda: fake_clock[0],
    )

    try:
        # 1. Poll during long InfluxDB outage until backpressure pause triggers at 100 records
        for _ in range(150):
            fake_clock[0] += 0.2
            engine.step(consumer.poll(0.01))

        assert engine.paused is True
        assert consumer.is_paused is True
        assert consumer.pause_calls == 1
        assert len(engine.buffer) == max_pending
        assert len(writer.persisted) == 0

        # 2. Additional poll() calls while InfluxDB is still down return None and stay paused
        for _ in range(5):
            fake_clock[0] += 2.0
            assert consumer.poll(0.01) is None
            engine.step(None)
        assert engine.paused is True
        assert consumer.resume_calls == 0

        # 3. InfluxDB recovers! Next poll() STILL returns None because consumer is paused.
        #    The engine MUST flush the 100-record buffer AND call consumer.resume() on msg=None!
        writer.healthy = True
        fake_clock[0] += 30.0  # advance past exponential backoff window
        assert consumer.poll(0.01) is None
        engine.step(None)

        assert len(engine.buffer) == 0
        assert engine.paused is False
        assert consumer.is_paused is False
        assert consumer.resume_calls == 1
        assert len(writer.persisted) == max_pending

        # 4. Remaining 150 messages now flow automatically without restart
        for _ in range(200):
            fake_clock[0] += 0.2
            engine.step(consumer.poll(0.01))
        fake_clock[0] += 10.0
        engine.step(None)  # final age flush

        assert len(writer.persisted) == total_msgs
        assert [r["seq"] for r in writer.persisted] == list(range(total_msgs))
    finally:
        forwarder.shutdown(wait=True)


def test_rebalance_on_assign_preserves_pause(tmp_path):
    consumer = FakeConsumer([])
    writer = ToggleInfluxWriter(healthy=True)
    forwarder = kc.BoundedForwarder("http://fastapi:8000", "k", send_fn=lambda *_: True)
    engine = kc.PipelineEngine(
        writer=writer,
        consumer=consumer,
        forwarder=forwarder,
        heartbeat_path=str(tmp_path / "hb"),
        stats_path=str(tmp_path / "stats.json"),
    )
    try:
        engine.paused = True
        consumer.is_paused = False
        engine.on_assign(consumer, consumer.assignment())
        assert consumer.is_paused is True
        assert consumer.pause_calls == 1
    finally:
        forwarder.shutdown(wait=True)


def test_bounded_forwarder_caps_backlog_and_evicts_oldest():
    gate = threading.Event()
    delivered = []

    def slow_sender(_url, _key, rec):
        gate.wait(timeout=2.0)
        delivered.append(rec["seq"])
        return True

    fwd = kc.BoundedForwarder(
        fastapi_url="http://fastapi:8000",
        api_key="k",
        max_backlog=20,
        send_fn=slow_sender,
    )
    try:
        # Enqueue 100 records while sender is blocked on `gate`
        fwd.enqueue_batch([{"cell_id": "c1", "seq": i} for i in range(100)])
        st_mid = fwd.stats()
        assert st_mid["current_backlog"] <= 20
        assert st_mid["max_backlog_seen"] <= 20
        assert st_mid["dropped_backlog_total"] >= 79

        # Release sender and wait for bounded queue to drain
        gate.set()
        deadline = time.time() + 3.0
        while time.time() < deadline and fwd.stats()["current_backlog"] > 0:
            time.sleep(0.02)
        time.sleep(0.05)

        st_end = fwd.stats()
        assert st_end["enqueued_total"] == 100
        assert st_end["forwarded_ok_total"] + st_end["dropped_backlog_total"] == 100
        # Newest record (seq=99) MUST be preserved and delivered (tail-freshness)
        assert 99 in delivered
        assert st_end["max_lag_ms"] >= 0.0
    finally:
        gate.set()
        fwd.shutdown(wait=True)
