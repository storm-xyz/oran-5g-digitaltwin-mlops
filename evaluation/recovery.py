"""
Failure recovery: stop MLflow, InfluxDB and Kafka one at a time.
While a dependency is down /predict must keep answering with the same model;
after it returns, the path through it must work again.

    python evaluation/recovery.py        # stops and starts containers of this stack
"""

import json
import subprocess
import time
import urllib.request
from datetime import datetime, timezone

from e2e_lifecycle import ENV, PROBE, ROOT, call

checks = []


def check(name, passed, detail=""):
    checks.append({"check": name, "passed": bool(passed), "detail": detail})
    print(f"{'PASS' if passed else 'FAIL'}  {name}  {detail}", flush=True)


def docker(*args):
    subprocess.run(["docker", *args], check=True, capture_output=True, timeout=180)


def predict_ok(version, n=20):
    good = 0
    for _ in range(n):
        try:
            status, body = call("/predict", PROBE)
            good += status == 200 and body["model_version"] == version
        except Exception:
            pass
        time.sleep(0.2)
    return good, n


def stored_points(seconds=30):
    """Telemetry rows that reached InfluxDB in the last `seconds`."""
    org = ENV.get("INFLUXDB_ORG", "oran_lab").strip()
    bucket = ENV.get("INFLUXDB_BUCKET", "five_g_metrics").strip()
    flux = (f'from(bucket:"{bucket}") |> range(start:-{seconds}s) |> filter(fn:(r)=> r._field=="latency_ms") '
            '|> group() |> count()')
    req = urllib.request.Request(f"http://127.0.0.1:8086/api/v2/query?org={org}", data=flux.encode(), headers={
        "Authorization": f"Token {ENV['INFLUXDB_TOKEN'].strip()}", "Content-Type": "application/vnd.flux"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            lines = [line for line in r.read().decode().splitlines() if line.strip()]
        return int(lines[1].split(",")[lines[0].split(",").index("_value")]) if len(lines) > 1 else 0
    except Exception:
        return 0


def ingestion_resumes(timeout=240):
    start = time.time()
    while time.time() - start < timeout:
        time.sleep(10)
        if stored_points(15) > 0:
            return round(time.time() - start)
    return None


def main():
    version = call("/model/info")[1]["model_version"]
    check("ingestion running before the test", stored_points() > 0)
    for name in ("oran-mlflow", "oran-influxdb", "oran-kafka"):
        docker("stop", name)
        try:
            good, n = predict_ok(version)
            check(f"{name} down: /predict keeps serving v{version}", good == n, f"{good}/{n}")
            if name == "oran-mlflow":
                try:
                    status, _ = call("/reload", method="POST")
                except Exception as e:
                    status = type(e).__name__
                good, n = predict_ok(version, 5)
                check("reload with MLflow down keeps the old model", status == 503 and good == n, f"reload={status}")
        finally:
            docker("start", name)
        waited = ingestion_resumes()
        check(f"{name} back: telemetry is stored again", waited is not None, f"after ~{waited}s")
    time.sleep(30)
    status = None
    for _ in range(12):
        try:
            status, _ = call("/reload", method="POST")
            if status == 200:
                break
        except Exception:
            pass
        time.sleep(10)
    check("reload works after MLflow returned", status == 200)

    out = ROOT / "evaluation" / "results" / "recovery.json"
    out.write_text(json.dumps({"generated_at": datetime.now(timezone.utc).isoformat(), "checks": checks}, indent=2),
                   encoding="utf-8")
    return 0 if all(c["passed"] for c in checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
