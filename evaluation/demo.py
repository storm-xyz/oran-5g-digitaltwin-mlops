"""
Final demo, scripted: fault injection -> detection -> RCA -> WebSocket event ->
remediation (simulated) -> recovery, plus dataset upload, forecast and report.
The model lifecycle part of the demo is e2e_lifecycle.py.

    python evaluation/demo.py            # needs the stack up
"""

import asyncio
import json
import time
import urllib.request
import uuid
from datetime import datetime, timezone

import websockets

from e2e_lifecycle import BASE, KEY, ROOT, call

checks = []


def check(name, passed, detail=""):
    checks.append({"check": name, "passed": bool(passed), "detail": detail})
    print(f"{'PASS' if passed else 'FAIL'}  {name}  {detail}")


def upload_custom_csv():
    rows = "a,b,label\n" + "".join(f"{i % 7},{i % 11},{int(i % 7 > 3)}\n" for i in range(400))
    boundary = uuid.uuid4().hex
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"target_column\"\r\n\r\nlabel\r\n"
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"demo.csv\"\r\n"
            f"Content-Type: text/csv\r\n\r\n{rows}\r\n--{boundary}--\r\n").encode()
    req = urllib.request.Request(BASE + "/api/data/upload", data=body, headers={
        "X-API-Key": KEY, "Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.status


async def main():
    presets = call("/api/chaos/presets")[1]["presets"]
    async with websockets.connect("ws://127.0.0.1/ws/anomalies") as ws:
        for preset in presets:
            cell = f"demo_{preset['id']}"
            status, injected = call("/api/chaos/inject", {"scenario_id": preset["id"], "cell_id": cell})
            prediction = injected.get("prediction_result", {})
            mode = injected.get("rca_analysis", {}).get("failure_mode_id")
            check(f"{preset['id']}: fault detected", status == 200 and prediction.get("is_anomaly"))
            check(f"{preset['id']}: root cause", mode == preset["id"], f"got {mode}")

            event, deadline = None, time.time() + 10
            while time.time() < deadline and event is None:
                message = json.loads(await asyncio.wait_for(ws.recv(), timeout=10))
                event = message if message.get("cell_id") == cell else None
            check(f"{preset['id']}: event reached WebSocket", event is not None)

            status, fixed = call("/api/ric/remediate", {"cell_id": cell, "failure_mode_id": preset["id"]})
            latest = call("/api/metrics/cells")[1].get(cell, {})
            check(f"{preset['id']}: remediation (simulated) restores state",
                  status == 200 and latest.get("latency_ms") == fixed["recovered_metrics"]["latency_ms"]
                  and fixed["message_en"].startswith("Simulated"))

    champion = call("/model/info")[1]["model_version"]
    status = upload_custom_csv()
    state = {}
    for _ in range(90):
        time.sleep(2)
        state = call("/api/data/status")[1]
        if state.get("status") in ("ready", "error"):
            break
    check("CSV upload trains in background", status == 200 and state.get("status") == "ready",
          state.get("message", "")[:80])
    check("custom-schema upload leaves the champion alone",
          call("/model/info")[1]["model_version"] == champion, f"v{champion}")

    status, forecast = call("/api/forecast")
    check("forecast served", status == 200 and forecast.get("status") == "ok", forecast.get("cell_id", ""))
    status, report = call("/api/reports/incident")
    check("incident report", status == 200 and report.get("total_anomalies_detected", 0) > 0)

    out = ROOT / "evaluation" / "results" / "demo.json"
    out.write_text(json.dumps({"generated_at": datetime.now(timezone.utc).isoformat(), "checks": checks}, indent=2),
                   encoding="utf-8")
    return 0 if all(c["passed"] for c in checks) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
