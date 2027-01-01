"""Replays real 5G flows through Kafka to the API.

The flows are random rows of the model's TEST split (`oran5g_flows.json`, written by
evaluation/train_5g_model.py), 100 per class, with no IPs, ports or UIDs. Classes take
turns, so the stream has far more attacks than a real network: it shows the classes,
not a real attack rate.

Each flow is published to Kafka topic `oran_5g_flows`, read back, and sent to
POST /api/5g/stream/ingest. A message is committed only when the API accepted it; while
the API is down the worker keeps trying the same message, so none is skipped.

Usage:
  python oran5g_replay.py --mode once --count 12
  python oran5g_replay.py --mode loop --interval 3.0
"""

import argparse
import json
import logging
import os
import random
import signal
import threading
import time
import urllib.error
import urllib.request
from collections import defaultdict
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("oran5g_replay")

KAFKA_BROKER = os.getenv("KAFKA_BROKER", "kafka:9092")
KAFKA_5G_TOPIC = os.getenv("KAFKA_5G_TOPIC", "oran_5g_flows")
FASTAPI_URL = os.getenv("FASTAPI_URL", "http://fastapi-app:8000").rstrip("/")
API_KEY = os.getenv("API_KEY", "")
FLOWS_FILE = Path(os.getenv("ORAN5G_FLOWS_FILE", Path(__file__).with_name("oran5g_flows.json")))
HEARTBEAT_FILE = os.getenv("ORAN5G_HEARTBEAT_FILE", "/tmp/oran5g_replay_heartbeat")

stop_event = threading.Event()


def load_flows(path: Path = FLOWS_FILE, seed=None) -> list[dict]:
    """The saved flows in a new random order, one class after the other."""
    by_class = defaultdict(list)
    for flow in json.loads(path.read_text(encoding="utf-8")):
        by_class[flow["ground_truth_category"]].append({**flow, "source": "kafka_replay"})
    rng = random.Random(seed)
    for flows in by_class.values():
        rng.shuffle(flows)
    return [flow for turn in zip(*by_class.values()) for flow in turn]


def _post_ingest(event: dict) -> dict:
    body = json.dumps(event).encode("utf-8")
    headers = {"Content-Type": "application/json", "X-API-Key": API_KEY}
    req = urllib.request.Request(f"{FASTAPI_URL}/api/5g/stream/ingest", data=body, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _touch_heartbeat():
    try:
        Path(HEARTBEAT_FILE).write_text(str(time.time()), encoding="utf-8")
    except OSError:
        pass


def deliver(event: dict, post=_post_ingest, wait=stop_event.wait):
    """Sends one flow until the API accepts it. None: the API refused it for good, or we are stopping."""
    delay = 1.0
    while not stop_event.is_set():
        try:
            return post(event)
        except urllib.error.HTTPError as e:
            if e.code in (400, 413, 422):
                logger.error("The API refused flow %s (HTTP %d), skipped", event.get("flow_ref"), e.code)
                return None
            logger.warning("Ingest failed (HTTP %d), trying the same flow again", e.code)
        except (urllib.error.URLError, OSError, ValueError) as e:
            logger.warning("Ingest failed (%s), trying the same flow again", e)
        wait(delay)
        delay = min(delay * 2, 15.0)
    return None


def produce_and_consume(mode: str, count: int, interval: float) -> dict:
    from confluent_kafka import Consumer, Producer

    flows = load_flows()
    logger.info("Loaded %d held-out real 5G flows -> topic=%s", len(flows), KAFKA_5G_TOPIC)
    producer = Producer({"bootstrap.servers": KAFKA_BROKER, "acks": "all", "message.timeout.ms": 15000})
    consumer = Consumer({
        "bootstrap.servers": KAFKA_BROKER,
        "group.id": "oran5g-stream-ingester",
        "auto.offset.reset": "earliest",
        "enable.auto.commit": False,
    })
    consumer.subscribe([KAFKA_5G_TOPIC])

    produced = ingested = refused = 0
    started = time.time()
    try:
        while not stop_event.is_set() and not (mode == "once" and produced >= count):
            flow = {**flows[produced % len(flows)], "flow_ref": f"kafka5g_{time.time_ns() // 1_000_000}_{produced}"}
            producer.produce(KAFKA_5G_TOPIC, key=flow["ground_truth_category"].encode(), value=json.dumps(flow).encode())
            if producer.flush(20):
                raise RuntimeError("Kafka did not confirm the flow")
            produced += 1

            # Read up to the flow just sent, including any left over from before a restart.
            deadline = time.monotonic() + 30
            while not stop_event.is_set() and time.monotonic() < deadline:
                msg = consumer.poll(0.5)
                if msg is None:
                    continue
                if msg.error():
                    logger.warning("Kafka consumer error: %s", msg.error())
                    continue
                try:
                    event = json.loads(msg.value())
                except ValueError:
                    logger.error("Unreadable message at offset %s, skipped", msg.offset())
                    consumer.commit(msg, asynchronous=False)
                    continue
                result = deliver(event)
                if stop_event.is_set() and result is None:
                    break  # not committed: it is read again after the restart
                consumer.commit(msg, asynchronous=False)
                _touch_heartbeat()
                deadline = time.monotonic() + 30
                if result is None:
                    refused += 1
                else:
                    ingested += 1
                    if mode == "once":
                        logger.info("%s | true=%s pred=%s prob=%.3f verdict=%s", event.get("flow_ref"),
                                    event.get("ground_truth_category"), result.get("predicted_category"),
                                    result.get("attack_probability", 0.0), result.get("verdict"))
                if event.get("flow_ref") == flow["flow_ref"]:
                    break
            stop_event.wait(max(0.2, interval) if mode == "loop" else interval)
    finally:
        consumer.close()

    return {"mode": mode, "topic": KAFKA_5G_TOPIC, "produced": produced, "ingested": ingested,
            "refused": refused, "elapsed_sec": round(time.time() - started, 2)}


def main():
    p = argparse.ArgumentParser(description="Real 5G O-RAN Flow Kafka Replay Worker")
    p.add_argument("--mode", choices=("once", "loop"), default="loop")
    p.add_argument("--count", type=int, default=12)
    p.add_argument("--interval", type=float, default=4.0)
    args = p.parse_args()

    signal.signal(signal.SIGTERM, lambda *_: stop_event.set())
    signal.signal(signal.SIGINT, lambda *_: stop_event.set())

    summary = produce_and_consume(args.mode, args.count, args.interval)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
