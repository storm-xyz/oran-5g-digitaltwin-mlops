"""
Long-outage acceptance test for the ingestion path, with late and lost records measured.

InfluxDB and FastAPI are stopped together for --minutes, then started again.
Nothing else is touched: recovery has to happen by itself.

  live      the running stack at its normal rate.
  overload  a second consumer (same image and code, its own topic, bucket and
            FastAPI stand-in) receives --burst records during the outage. That is
            more than MAX_PENDING_RECORDS, so it must pause and later resume.

Loss is not taken from the consumer's own counters: every (cell, timestamp) in
Kafka is looked up in InfluxDB.

    python evaluation/outage_test.py --minutes 10     # stops and starts containers of this stack
"""

import argparse
import json
import os
import subprocess
import time
from datetime import datetime, timezone

from e2e_lifecycle import ENV, PROBE, ROOT, call

CONSUMER, STUB = "oran-outage-consumer", "oran-outage-api"
TOPIC = BUCKET = "outage_test"
LIMIT = 5000  # default MAX_PENDING_RECORDS
checks = []

HELPER = r'''
import json, os, sys, time
from datetime import datetime, timedelta, timezone
from confluent_kafka import Consumer, Producer, TopicPartition
from confluent_kafka.admin import AdminClient, NewTopic
from influxdb_client import InfluxDBClient
args = json.loads(sys.argv[1]); action = args["action"]
broker = os.environ["KAFKA_BROKER"]; org = os.environ["INFLUXDB_ORG"]
influx = InfluxDBClient(url=os.environ["INFLUXDB_URL"], token=os.environ["INFLUXDB_TOKEN"], org=org, timeout=60000)

def offsets(topic):
    c = Consumer({"bootstrap.servers": broker, "group.id": "outage-probe", "enable.auto.commit": False})
    parts = c.list_topics(topic, timeout=10).topics[topic].partitions
    out = {str(p): c.get_watermark_offsets(TopicPartition(topic, p), timeout=10)[1] for p in parts}
    c.close(); return out

admin = AdminClient({"bootstrap.servers": broker})

def micros(t):
    return round(t.timestamp() * 1e6)

if action == "setup":
    admin.create_topics([NewTopic(args["topic"], 2, 1)])[args["topic"]].result(20)
    influx.buckets_api().create_bucket(bucket_name=args["bucket"], org=org)
    out = "ok"
elif action == "cleanup":
    try: admin.delete_topics([args["topic"]])[args["topic"]].result(20)
    except Exception as e: print(e, file=sys.stderr)
    b = influx.buckets_api().find_bucket_by_name(args["bucket"])
    if b: influx.buckets_api().delete_bucket(b)
    out = "ok"
elif action == "burst":
    p = Producer({"bootstrap.servers": broker, "acks": "all", "queue.buffering.max.messages": 200000})
    start = datetime.now(timezone.utc)
    for n in range(args["count"]):
        cell = f"outage_{n % 50:02d}"
        p.produce(args["topic"], key=cell, value=json.dumps({"cell_id": cell, "timestamp": (start + timedelta(microseconds=n)).isoformat(),
                  "latency_ms": 10.0}))
        if n % 1000 == 0: p.poll(0)
    out = p.flush(60)
elif action == "offsets":
    out = offsets(args["topic"])
elif action == "compare":
    c = Consumer({"bootstrap.servers": broker, "group.id": "outage-probe", "enable.auto.commit": False})
    left = {int(p): (args["start"].get(p, 0), end) for p, end in args["end"].items()}
    c.assign([TopicPartition(args["topic"], p, a) for p, (a, b) in left.items() if b > a])
    want, todo, deadline = set(), sum(b - a for a, b in left.values()), time.time() + 90
    while todo > 0 and time.time() < deadline:
        for m in c.consume(1000, 1.0):
            if m.error() or m.offset() >= left[m.partition()][1]: continue
            r = json.loads(m.value()); todo -= 1
            t = datetime.fromisoformat(r["timestamp"])
            want.add((r["cell_id"], micros(t if t.tzinfo else t.replace(tzinfo=timezone.utc))))
    c.close()
    flux = f'from(bucket:"{args["bucket"]}") |> range(start:-{args["hours"]}h, stop: 1h) |> filter(fn:(r)=> r._field=="latency_ms") |> keep(columns:["_time","_value","cell_id"])'
    have = {(r["cell_id"], micros(r.get_time())) for t in influx.query_api().query(flux) for r in t.records}
    out = {"unread": todo, "in_kafka": len(want), "in_influxdb": len(want & have), "lost": len(want - have)}
print("RESULT=" + json.dumps(out))
'''
STUB_CODE = '''
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"])); self.send_response(200)
        self.send_header("Content-Length", "2"); self.end_headers(); self.wfile.write(b"{}")
    def log_message(self, *a): pass
ThreadingHTTPServer(("", 8000), H).serve_forever()
'''


def check(name, passed, detail=""):
    checks.append({"check": name, "passed": bool(passed), "detail": str(detail)})
    print(f"{'PASS' if passed else 'FAIL'}  {name}  {detail}", flush=True)


def docker(*args, ok=True, env=None):
    r = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=240,
                       env={**os.environ, **(env or {})})
    if ok and r.returncode:
        raise RuntimeError(f"docker {args[0]}: {r.stderr[-800:]}")
    return r.stdout.strip()


def helper(action, **kw):
    out = docker("exec", "oran-data-pipeline", "python", "-c", HELPER, json.dumps({"action": action, **kw}))
    return json.loads(next(line[7:] for line in out.splitlines() if line.startswith("RESULT=")))


def stats(container):
    try:
        return json.loads(docker("exec", container, "cat", "/tmp/pipeline_stats.json"))
    except (RuntimeError, ValueError):
        return {}


def wait(condition, seconds):
    start = time.time()
    while time.time() - start < seconds:
        if condition():
            return round(time.time() - start)
        time.sleep(3)
    return None


def predict_ok():
    try:
        return call("/predict", PROBE)[0] == 200
    except Exception:
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=10)
    ap.add_argument("--burst", type=int, default=12000)
    a = ap.parse_args()
    live_topic, live_bucket = ENV.get("KAFKA_TOPIC", "5g_metrics").strip(), ENV.get("INFLUXDB_BUCKET", "five_g_metrics").strip()
    network = docker("inspect", "-f", "{{range $k,$v := .NetworkSettings.Networks}}{{$k}}{{end}}", "oran-data-pipeline")
    image = docker("inspect", "-f", "{{.Config.Image}}", "oran-data-pipeline")
    started_at = docker("inspect", "-f", "{{.State.StartedAt}}", "oran-data-pipeline")
    docker("rm", "-f", CONSUMER, STUB, ok=False)
    helper("cleanup", topic=TOPIC, bucket=BUCKET)
    time.sleep(3)
    helper("setup", topic=TOPIC, bucket=BUCKET)
    result = {"outage_minutes": a.minutes, "burst_records": a.burst, "max_pending_records": LIMIT}
    try:
        docker("run", "-d", "--pull", "never", "--name", CONSUMER, "--network", network, "--memory", "512m",
               "-v", f"{ROOT / 'data_pipeline'}:/app:ro", "-e", "PYTHONDONTWRITEBYTECODE=1", "-e", "KAFKA_BROKER=kafka:9092",
               "-e", f"KAFKA_TOPIC={TOPIC}", "-e", "CONSUMER_GROUP=outage-test", "-e", "INFLUXDB_URL=http://influxdb:8086",
               "-e", "INFLUXDB_TOKEN", "-e", "INFLUXDB_ORG", "-e", f"INFLUXDB_BUCKET={BUCKET}",
               "-e", f"FASTAPI_URL=http://{STUB}:8000", image, "python", "kafka_consumer.py",
               env={"INFLUXDB_TOKEN": ENV["INFLUXDB_TOKEN"].strip(), "INFLUXDB_ORG": ENV.get("INFLUXDB_ORG", "oran_lab").strip()})
        check("both consumers are running", wait(lambda: stats(CONSUMER) and stats("oran-data-pipeline"), 60) is not None)

        begin, before = helper("offsets", topic=live_topic), stats("oran-data-pipeline")
        docker("stop", "oran-influxdb", "oran-fastapi")
        down_at = time.time()
        print(f"InfluxDB and FastAPI are down for {a.minutes} min", flush=True)
        check("overload: Kafka accepted the burst", helper("burst", topic=TOPIC, count=a.burst) == 0, f"{a.burst} records")
        check("overload: consumer paused at the limit", wait(lambda: stats(CONSUMER).get("paused"), 120) is not None)
        time.sleep(max(0, a.minutes * 60 - (time.time() - down_at)))
        during = {"live": stats("oran-data-pipeline"), "overload": stats(CONSUMER)}
        s = during["overload"]
        check("overload: memory stays bounded", s["paused"] and s["pending"] == s["max_pending"] == LIMIT,
              f"held {s['pending']} of {a.burst}")
        result["during_outage"] = during

        docker("run", "-d", "--pull", "never", "--name", STUB, "--network", network, image, "python", "-c", STUB_CODE)
        docker("start", "oran-influxdb", "oran-fastapi")
        up_at = time.time()
        result["outage_seconds"] = round(up_at - down_at)
        drained = wait(lambda: stats(CONSUMER).get("written", 0) >= a.burst and not stats(CONSUMER)["paused"], 240)
        check("overload: resumed by itself and caught up", drained is not None, f"{drained}s after restart")
        caught = wait(lambda: stats("oran-data-pipeline").get("pending", 99) < 50
                      and stats("oran-data-pipeline")["written"] > during["live"]["written"], 240)
        check("live: storing again by itself", caught is not None, f"{round(time.time() - up_at)}s after restart")
        check("live: /predict answers again", wait(predict_ok, 240) is not None)
        sent = wait(lambda: stats("oran-data-pipeline")["forward"]["queued"] < 10, 240)
        check("live: forwarding queue drained", sent is not None, f"{round(time.time() - up_at)}s after restart")
        wait(lambda: stats(CONSUMER)["forward"]["queued"] == 0, 60)

        end = helper("offsets", topic=live_topic)
        time.sleep(12)  # longer than the flush interval, so everything up to `end` is written
        hours = int(a.minutes // 60) + 2
        result["live"] = helper("compare", topic=live_topic, bucket=live_bucket, start=begin, end=end, hours=hours)
        result["overload"] = helper("compare", topic=TOPIC, bucket=BUCKET, start={}, end=helper("offsets", topic=TOPIC), hours=hours)
        for name in ("live", "overload"):
            r = result[name]
            check(f"{name}: no stored telemetry lost", r["lost"] == 0 and r["unread"] == 0 and r["in_kafka"] > 0,
                  f"{r['in_influxdb']}/{r['in_kafka']} in InfluxDB")
        after = {"live": stats("oran-data-pipeline"), "overload": stats(CONSUMER)}
        result["after"] = after
        o, f = after["overload"], after["overload"]["forward"]
        check("overload: exactly one pause and one resume", (o["pauses"], o["resumes"]) == (1, 1))
        for name, s in after.items():
            f = s["forward"]
            total = f["forwarded"] + f["rejected"] + f["dropped_overflow"] + f["dropped_shutdown"] + f["queued"]
            check(f"{name}: every live prediction is accounted for", f["submitted"] == total,
                  f"forwarded {f['forwarded']} (late {f['forwarded_late']}), dropped {f['dropped_overflow']}, rejected {f['rejected']}")
        result["live_late_written"] = after["live"]["written_late"] - before["written_late"]
        check("consumer was never restarted",
              docker("inspect", "-f", "{{.State.StartedAt}}", "oran-data-pipeline") == started_at)
    finally:
        docker("start", "oran-influxdb", "oran-fastapi")
        docker("rm", "-f", CONSUMER, STUB, ok=False)
        wait(lambda: docker("inspect", "-f", "{{.State.Health.Status}}", "oran-influxdb") == "healthy", 90)
        helper("cleanup", topic=TOPIC, bucket=BUCKET)

    result = {"generated_at": datetime.now(timezone.utc).isoformat(), **result, "checks": checks}
    (ROOT / "evaluation" / "results" / "outage.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return 0 if all(c["passed"] for c in checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
