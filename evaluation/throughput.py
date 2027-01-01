"""
Readings per second through the whole live path: Kafka -> consumer -> API (model,
incident log, early warning) -> InfluxDB. Raises the rate until live predictions are
dropped, and compares it with one call per reading.

    python evaluation/throughput.py        # about 2 minutes, needs the stack up

The load is complete readings: every KPI, the measurement hour, and one fault in five.
Its cells are named loadtest_NNN, which training and drift leave out.
"""

import json
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from e2e_lifecycle import ENV, PROBE, ROOT, call
from outage_test import stats

RATES = (250, 500, 750, 1000, 1500)  # stops at the first rate that drops a prediction
SECONDS = 12
PIPELINE = "oran-data-pipeline"
FEED = """
import json, os, random, sys, time
from datetime import datetime, timezone
from confluent_kafka import Producer
rate, seconds, probe = int(sys.argv[1]), int(sys.argv[2]), json.loads(sys.argv[3])
rng = random.Random(1)
p = Producer({'bootstrap.servers': os.environ['KAFKA_BROKER'], 'acks': 'all', 'queue.buffering.max.messages': 200000})
start, n = time.time(), 0
for tick in range(seconds * 10):
    for _ in range(rate // 10):
        r = {k: v * rng.uniform(.97, 1.0) if isinstance(v, float) else v for k, v in probe.items()}
        r.update(cell_id=f'loadtest_{n % 500:03d}', gnb_id='loadtest', timestamp=datetime.now(timezone.utc).isoformat(),
                 source_hour=float(n // 500 % 24))
        if rng.random() < .2:
            r.update(kpi_dcr=rng.uniform(.5, 5), handover_success_rate=rng.uniform(70, 94))
        p.produce(sys.argv[4], key=r['cell_id'], value=json.dumps(r)); n += 1
    p.poll(0)
    time.sleep(max(0, start + (tick + 1) / 10 - time.time()))
took = time.time() - start
print('FED=' + json.dumps({'sent': n, 'seconds': round(took, 1), 'left': p.flush(60)}))
"""


def single(seconds=12, workers=8):
    end, n = time.time() + seconds, 0

    def loop(_):
        done = 0
        while time.time() < end:
            done += call("/predict", PROBE)[0] == 200
        return done
    with ThreadPoolExecutor(workers) as pool:
        n = sum(pool.map(loop, range(workers)))
    return n / seconds


def main():
    one = single()
    print(f"one call per reading: {one:.0f}/s", flush=True)
    topic, steps, best = ENV.get("KAFKA_TOPIC", "5g_metrics").strip(), [], 0
    for rate in RATES:
        before, seen = stats(PIPELINE)["forward"], call("/api/incidents")[1]["total"]
        out = subprocess.run(["docker", "exec", PIPELINE, "python", "-c", FEED, str(rate), str(SECONDS), json.dumps(PROBE), topic],
                             capture_output=True, text=True, timeout=180).stdout
        fed = json.loads(out.split("FED=")[1])
        for _ in range(30):  # the stats file is written every few seconds
            time.sleep(1)
            after = stats(PIPELINE)["forward"]
            if after["submitted"] - before["submitted"] >= fed["sent"] and not after["queued"]:
                break
        step = {"offered_per_s": round(fed["sent"] / fed["seconds"]), "sent": fed["sent"],
                "predicted": after["forwarded"] - before["forwarded"],
                "dropped": after["dropped_overflow"] - before["dropped_overflow"],
                "incidents_logged": call("/api/incidents")[1]["total"] - seen}
        steps.append(step)
        print(json.dumps(step), flush=True)
        if step["dropped"] or fed["left"]:
            break
        best = step["offered_per_s"]
    result = {"generated_at": datetime.now(timezone.utc).isoformat(), "single_calls_per_s": round(one, 1),
              "live_path_per_s": best, "seconds_per_step": SECONDS, "fault_share": 0.2, "steps": steps}
    (ROOT / "evaluation" / "results" / "throughput.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(f"live path without a dropped prediction: {best} readings/s")


if __name__ == "__main__":
    main()
