"""
Live end-to-end proof of the model lifecycle against the running compose stack:
train -> champion/challenger gate -> register -> reload -> actual serving ->
rollback -> restore, while /predict is hammered in the background.

    python evaluation/e2e_lifecycle.py            # needs `docker compose up -d`

Writes evaluation/results/e2e_lifecycle.json. Exit code 1 if any check fails.
It leaves the registry's champion on the version it ended up promoting/keeping.
"""

import json
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:8000"
ENV = dict(line.split("=", 1) for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines()
           if "=" in line and not line.lstrip().startswith("#"))
KEY = ENV["API_KEY"].strip().strip('"')

PROBE = {"cell_id": "e2e_probe", "gnb_id": "e2e", "prb_util_dl": 45, "prb_util_ul": 25, "cqi_avg": 12,
         "rsrp_avg": -85, "rsrq_avg": -9, "sinr_avg": 18, "connected_ues": 100,
         "dl_throughput_mbps": 40, "ul_throughput_mbps": 6, "latency_ms": 12, "packet_loss_rate": 0,
         "handover_success_rate": 99.5, "kpi_rrc_sr": 99.8, "kpi_dcr": 0, "kpi_erab_sr": 99.8,
         "cell_availability": 100, "csfb_sr": 100}


def call(path, body=None, key=KEY, method=None):
    headers = {"Content-Type": "application/json"}
    if key:
        headers["X-API-Key"] = key
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, headers=headers,
                                 method=method or ("POST" if data else "GET"))
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, {}


def served_version():
    status, body = call("/predict", PROBE)
    assert status == 200, f"/predict -> {status}"
    return body["model_version"]


def registry():
    return {v["version"]: v for v in call("/api/models/history")[1]["registered_versions"]}


def in_mlops(code):
    # Same uid and umask as the pipeline service (docker exec defaults to root, whose
    # artifact dirs the unprivileged API cannot write into).
    out = subprocess.run(["docker", "exec", "-u", "10001:10001", "oran-mlops-pipeline",
                          "sh", "-c", 'umask 002 && exec python -c "$0"', code],
                         capture_output=True, text=True, timeout=1500)
    for line in out.stdout.splitlines():
        if line.startswith("RESULT="):
            return json.loads(line[7:])
    raise RuntimeError(out.stderr[-2000:])


def train():
    return in_mlops(
        "import json; from train import train_model; "
        "r = train_model(data_minutes=120, retrain_reason='e2e_validation'); "
        "print('RESULT=' + json.dumps({k: r[k] for k in ('registered_version','promoted','gate','f1_score')}, default=str))")


def main():
    checks, traffic = [], {"ok": 0, "failed": 0, "versions": []}
    stop = threading.Event()

    def check(name, passed, detail=""):
        checks.append({"check": name, "passed": bool(passed), "detail": detail})
        print(f"{'PASS' if passed else 'FAIL'}  {name}  {detail}")

    def hammer():
        while not stop.is_set():
            try:
                v = served_version()
                traffic["ok"] += 1
                if not traffic["versions"] or traffic["versions"][-1] != v:
                    traffic["versions"].append(v)
            except Exception:
                traffic["failed"] += 1
            time.sleep(0.1)

    before = served_version()
    thread = threading.Thread(target=hammer, daemon=True)
    thread.start()

    # 1. Real training run through the real gate (same function the trigger calls).
    result = train()
    new = str(result["registered_version"])
    check("training registered a new version", new in registry(), f"v{new}")
    status, _ = call("/reload", method="POST")
    check("reload succeeds", status == 200, f"HTTP {status}")
    expected = new if result["promoted"] else before
    check("serving follows the gate decision", served_version() == expected,
          f"gate={result['gate'].get('decision')} served=v{served_version()} expected=v{expected}")

    # 2. Rollback to the previous good version, then forward again.
    current = served_version()
    # Older versions first; on a young registry there may be only newer (rejected) ones.
    older = sorted((int(v) for v in registry() if v != current), key=lambda v: (v > int(current), -v))
    rolled_to = None
    for candidate in map(str, older[:5]):
        status, _ = call(f"/api/models/rollback/{candidate}", method="POST")
        if status == 200:
            rolled_to = candidate
            break
    check("rollback succeeds", rolled_to is not None, f"v{current} -> v{rolled_to}")
    check("predictions use the rolled-back version", served_version() == rolled_to)
    call("/reload", method="POST")
    check("rollback survives a reload (alias moved)", served_version() == rolled_to)

    status, _ = call(f"/api/models/rollback/999999", method="POST")
    check("rollback to a missing version is refused, serving unchanged",
          status == 404 and served_version() == rolled_to, f"HTTP {status}")
    status, _ = call(f"/api/models/rollback/{current}", method="POST", key=None)
    check("rollback without API key is refused", status == 401, f"HTTP {status}")

    status, _ = call(f"/api/models/rollback/{current}", method="POST")
    check("restore original champion", status == 200 and served_version() == current, f"v{current}")

    # 3. The pipeline must still be able to score a champion the API has loaded.
    #    (The API writes into the artifact dir on load; this once blocked every
    #    later promotion until the API was restarted.)
    second = train()
    check("next training can still score the serving champion",
          second["gate"].get("decision") != "rejected_incumbent_unscorable",
          f"gate={second['gate'].get('decision')}")
    call("/reload", method="POST")
    expected = str(second["registered_version"]) if second["promoted"] else current
    check("serving follows the second gate decision", served_version() == expected, f"v{expected}")

    stop.set()
    thread.join(timeout=10)
    check("no failed /predict during the whole cycle", traffic["failed"] == 0 and traffic["ok"] > 0,
          f"ok={traffic['ok']} failed={traffic['failed']}")

    report = {"generated_at": datetime.now(timezone.utc).isoformat(), "served_before": before,
              "training": result, "second_training": second, "traffic": traffic, "checks": checks}
    out = ROOT / "evaluation" / "results" / "e2e_lifecycle.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    sys.exit(0 if all(c["passed"] for c in checks) else 1)


if __name__ == "__main__":
    main()
