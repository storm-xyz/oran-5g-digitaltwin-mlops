"""A fatal Kafka producer error is survived in-process, and the refused records are resent."""

import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


class FakeError:
    def __init__(self, fatal):
        self._fatal = fatal

    def fatal(self):
        return self._fatal


class FakeMessage:
    def __init__(self, key, value):
        self._key, self._value = key, value

    def key(self):
        return self._key

    def value(self):
        return self._value

    def topic(self):
        return "t"

    def partition(self):
        return 0


@pytest.fixture
def twin(monkeypatch):
    kafka = types.ModuleType("confluent_kafka")
    kafka.KafkaException = type("KafkaException", (Exception,), {})
    made = []

    class Producer:
        def __init__(self, _config):
            self.broken = not made  # only the first one hits the fatal error
            self.queue, self.sent = [], []
            made.append(self)

        def produce(self, topic, key, value, callback):
            self.queue.append((key, value, callback))

        def _drain(self, err):
            queue, self.queue = self.queue, []
            for key, value, callback in queue:
                if err is None:
                    self.sent.append(value)
                callback(err, FakeMessage(key, value))

        def poll(self, _timeout):
            if self.broken:
                raise kafka.KafkaException(FakeError(True))
            self._drain(None)

        def purge(self):
            pass

        def flush(self, timeout=None):
            self._drain("purged" if self.broken else None)
            return 0

    kafka.Producer = Producer
    engine = types.ModuleType("twin_engine")
    monkeypatch.setitem(sys.modules, "confluent_kafka", kafka)
    monkeypatch.syspath_prepend(str(ROOT / "digital_twin"))
    for name in ("config", "kafka_producer", "anomaly_injector"):
        monkeypatch.delitem(sys.modules, name, raising=False)

    class Engine:
        replayer = None
        ticks = 0

        def __init__(self, *_):
            pass

        def generate_tick(self):
            Engine.ticks += 1
            if Engine.ticks == 3:
                module.running = False
            return [{"cell_id": "c1", "n": Engine.ticks}]

        def close(self):
            pass

    engine.DigitalTwinEngine = Engine
    monkeypatch.setitem(sys.modules, "twin_engine", engine)
    import kafka_producer as module
    monkeypatch.setattr(module, "AnomalyInjector", lambda _p: types.SimpleNamespace(maybe_inject=lambda _c, m: m))
    monkeypatch.setattr(module, "touch_heartbeat", lambda: None)
    monkeypatch.setattr(module.signal, "signal", lambda *_: None)
    monkeypatch.setattr(module.time, "sleep", lambda _s: None)
    yield module, made
    for name in ("config", "kafka_producer", "anomaly_injector"):
        sys.modules.pop(name, None)


def test_fatal_error_rebuilds_the_producer_and_loses_nothing(twin):
    module, made = twin
    module.main()
    assert len(made) == 2
    assert [b'"n": %d' % n in value for n, value in zip((1, 2, 3), made[1].sent)] == [True, True, True]
