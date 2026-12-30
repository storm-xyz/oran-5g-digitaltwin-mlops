"""
Final End-to-End Live Acceptance Suite (`FINAL_ACCEPTANCE.md`).

Executes and records the full acceptance chain against a clean running stack:
  1. 11/11 containers healthy + MLflow artifacts `umask 002` check (0 world-writable files).
  2. Hourly Next-Reading Forecast objective check (`GET /` & `GET /api/forecast`).
  3. Fault Injection -> ML Detection -> RCA -> WebSocket Event -> Decision-Making Remediation Simulation.
  4. Temporal CSV Upload Training -> verifies `temporal_cell_aware_4way` & separate Gate vs Final Test F1.
  5. Live 4-Way AutoML Retraining -> Promotion Gate Holdout -> Reload -> Rollback -> Restore.
  6. Long InfluxDB Outage Backpressure Pause/Auto-Resume & Bounded Forwarding Backlog (`5,200/5,200` persisted, `0` lost).
"""

import asyncio
import json
import subprocess
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

import websockets

import backpressure_recovery
from e2e_lifecycle import BASE, KEY, PROBE, ROOT, call, in_mlops, served_version

OUT_JSON = ROOT / "evaluation" / "results" / "final_acceptance_demo.json"
OUT_MD = ROOT / "evaluation" / "results" / "FINAL_ACCEPTANCE.md"


def sh(cmd: list[str], timeout: int = 180) -> str:
    res = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=timeout)
    if res.returncode != 0:
        raise RuntimeError(f"Command failed ({cmd}): {res.stderr.strip()}")
    return res.stdout.strip()


def upload_temporal_telecom_csv() -> int:
    """Uploads a shuffled timestamped multi-cell CSV to verify temporal_cell_aware_4way splitting."""
    header = "Time,Cell_Name,KPI_DCR,KPI_RRC_SR,KPI_ERAB_SR,KPI_Thrp_DL_Mbps,KPI_Thrp_UL_Mbps,KPI_HOSR,Cell_Availability,is_anomaly\n"
    rows = []
    # 300 rows across 6 cells and 50 hours, intentionally reverse-ordered to test chronological sorting
    for i in range(299, -1, -1):
        cell = f"accept_cell_{i % 6:02d}"
        hr = i // 6
        day = 1 + (hr // 24)
        hh = hr % 24
        ts = f"2025-06-0{day}T{hh:02d}:00:00Z"
        is_anom = 1 if (i % 5 == 0) else 0
        dcr = 0.25 if is_anom else 0.01
        rrc = 96.5 if is_anom else 99.8
        rows.append(f"{ts},{cell},{dcr},{rrc},99.8,32.0,6.0,99.2,100.0,{is_anom}\n")
    csv_payload = header + "".join(rows)

    boundary = uuid.uuid4().hex
    body = (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"target_column\"\r\n\r\nis_anomaly\r\n"
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"temporal_telecom.csv\"\r\n"
        f"Content-Type: text/csv\r\n\r\n{csv_payload}\r\n--{boundary}--\r\n"
    ).encode("utf-8")
    req = urllib.request.Request(
        BASE + "/api/data/upload",
        data=body,
        headers={"X-API-Key": KEY, "Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.status


async def run_suite() -> int:
    checks = []

    def record(stage: str, name: str, passed: bool, detail: str = ""):
        checks.append({"stage": stage, "check": name, "passed": bool(passed), "detail": detail})
        print(f"{'PASS' if passed else 'FAIL'}  [{stage}] {name}  {detail}")

    # ------------------------------------------------------------------
    # 1. Clean Stack Health (11/11) & MLflow umask 002 permissions
    # ------------------------------------------------------------------
    ps_raw = sh(["docker", "compose", "ps", "--format", "json"])
    containers = [json.loads(line) for line in ps_raw.splitlines() if line.strip()]
    healthy_names = sorted(c["Name"] for c in containers if c.get("Health") == "healthy")
    record("1_clean_stack", "11/11 containers healthy", len(healthy_names) == 11, f"healthy={len(healthy_names)}/11")

    ww_files = sh(["docker", "exec", "oran-mlflow", "sh", "-c", "find /mlflow/artifacts -perm -0002 | head -n 5"])
    record("1_clean_stack", "MLflow artifacts non-world-writable (umask 002)", ww_files == "", f"world_writable={ww_files or 'none'}")

    # ------------------------------------------------------------------
    # 2. Forecasting Objective Consistency (Hourly Next-Reading)
    # ------------------------------------------------------------------
    st_root, root_info = call("/")
    features_txt = " | ".join(root_info.get("features", []))
    record(
        "2_forecasting_scope",
        "Root API declares Hourly Next-Reading Forecasting (no 5/10/15 min claim)",
        st_root == 200 and "5/10/15" not in features_txt and "Hourly Next-Reading" in features_txt,
        features_txt,
    )
    # Seed 6 readings for one cell to guarantee a full forecast window
    for _ in range(6):
        call("/predict", dict(PROBE, cell_id="forecast_accept_cell"))
    st_fc, fc_body = call("/api/forecast?cell_id=forecast_accept_cell")
    record(
        "2_forecasting_scope",
        "/api/forecast returns hourly_next_reading_forecast (+1h step)",
        st_fc == 200
        and fc_body.get("objective") == "hourly_next_reading_forecast"
        and fc_body.get("horizon_unit") == "hourly_reading"
        and len(fc_body.get("horizons", [])) == 1
        and fc_body["horizons"][0].get("horizon_hours") == 1,
        f"objective={fc_body.get('objective')}, unit={fc_body.get('horizon_unit')}",
    )

    # ------------------------------------------------------------------
    # 3. Fault -> Detection -> RCA -> WebSocket -> Simulated Remediation
    # ------------------------------------------------------------------
    async with websockets.connect("ws://127.0.0.1/ws/anomalies") as ws:
        cell = "accept_chaos_cell"
        st_inj, inj = call("/api/chaos/inject", {"scenario_id": "congestion", "cell_id": cell})
        pred = inj.get("prediction_result", {})
        rca_mode = inj.get("rca_analysis", {}).get("failure_mode_id")
        record("3_closed_loop_sim", "Chaos fault detected & classified by RCA", st_inj == 200 and pred.get("is_anomaly") and rca_mode == "congestion", f"mode={rca_mode}, prob={pred.get('anomaly_probability')}")

        ws_evt, deadline = None, time.time() + 10
        while time.time() < deadline and ws_evt is None:
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=10))
            if msg.get("cell_id") == cell:
                ws_evt = msg
        record("3_closed_loop_sim", "Anomaly + RCA broadcast over WebSocket", ws_evt is not None)

        st_rem, rem = call("/api/ric/remediate", {"cell_id": cell, "failure_mode_id": "congestion"})
        record(
            "3_closed_loop_sim",
            "Decision-making remediation simulation recovers simulated cell state",
            st_rem == 200 and rem.get("message_en", "").startswith("Simulated:"),
            rem.get("xapp_executed", ""),
        )

    # ------------------------------------------------------------------
    # 4. CSV Upload Temporal Split & Separate Gate vs Final Test Metrics
    # ------------------------------------------------------------------
    up_code = upload_temporal_telecom_csv()
    up_state = {}
    for _ in range(90):
        time.sleep(1.5)
        up_state = call("/api/data/status")[1]
        if up_state.get("status") in ("ready", "error"):
            break
    tr_res = up_state.get("training_result") or {}
    record(
        "4_csv_temporal_split",
        "Timestamped CSV upload uses temporal_cell_aware_4way & separate gate/final_test",
        up_code == 200
        and up_state.get("status") == "ready"
        and tr_res.get("split_strategy") == "temporal_cell_aware_4way"
        and "gate_f1_score" in tr_res
        and "final_test_f1_score" in tr_res,
        f"strategy={tr_res.get('split_strategy')}, gate_f1={tr_res.get('gate_f1_score')}, final_test_f1={tr_res.get('final_test_f1_score')}",
    )

    # ------------------------------------------------------------------
    # 5. Live 4-Way AutoML Retraining -> Gate -> Reload -> Rollback -> Restore
    # ------------------------------------------------------------------
    v_before = served_version()
    train_res = in_mlops("""
import json, mlflow
from train import train_model
r = train_model(data_minutes=60, retrain_reason='final_acceptance_4way')
run = mlflow.get_run(r['parent_run_id'])
print('RESULT=' + json.dumps({
    'registered_version': r['registered_version'],
    'model_type': r['model_type'],
    'promoted': r['promoted'],
    'gate': r['gate'],
    'params': run.data.params,
}))
""")
    p = train_res["params"]
    record(
        "5_mlops_4way_lifecycle",
        "Live AutoML logs 4-way split (train / val / gate_holdout / final_scientific_test)",
        p.get("split") == "chronological_4way_no_test_reuse"
        and int(p.get("gate_holdout_rows", 0)) > 0
        and int(p.get("final_scientific_test_rows", 0)) > 0,
        f"train={p.get('train_rows')}, val={p.get('val_rows')}, gate={p.get('gate_holdout_rows')}, final_test={p.get('final_scientific_test_rows')}",
    )

    st_rel, _ = call("/reload", {})
    v_after_reload = served_version()
    expected_v = train_res["registered_version"] if train_res["promoted"] else v_before
    record(
        "5_mlops_4way_lifecycle",
        "Hot-reload serves version chosen by Promotion Gate Holdout",
        st_rel == 200 and v_after_reload == expected_v,
        f"gate={train_res['gate'].get('decision')}, served=v{v_after_reload}",
    )

    # Rollback to an earlier registered version and restore
    hist = call("/api/models/history")[1]["registered_versions"]
    all_vers = sorted({str(v["version"]) for v in hist}, key=lambda x: int(x))
    rb_target = next((v for v in reversed(all_vers) if v != v_after_reload), v_after_reload)
    st_rb, _ = call(f"/api/models/rollback/{rb_target}", {})
    v_rb = served_version()
    st_rest, _ = call(f"/api/models/rollback/{v_after_reload}", {})
    v_rest = served_version()
    record(
        "5_mlops_4way_lifecycle",
        "Rollback & restore switch serving model cleanly",
        st_rb == 200 and v_rb == rb_target and st_rest == 200 and v_rest == v_after_reload,
        f"v{v_after_reload} -> v{v_rb} -> v{v_rest}",
    )

    # ------------------------------------------------------------------
    # 6. Long InfluxDB Outage Backpressure Pause/Auto-Resume & Bounded Forwarding
    # ------------------------------------------------------------------
    bp_rc = backpressure_recovery.main()
    bp_data = json.loads((ROOT / "evaluation" / "results" / "backpressure_recovery.json").read_text(encoding="utf-8"))
    record(
        "6_backpressure_recovery",
        "Long InfluxDB outage triggers pause, auto-resumes without restart, 0 lost messages",
        bp_rc == 0 and bp_data.get("lost_messages_in_influx") == 0 and not bp_data.get("data_pipeline_restarted"),
        f"persisted={bp_data.get('probes_persisted_in_influx')}/{bp_data.get('probes_published')}, auto_resume={bp_data.get('recovery_to_auto_resume_sec')}s",
    )

    all_passed = all(c["passed"] for c in checks)
    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "all_passed": all_passed,
        "total_checks": len(checks),
        "passed": sum(1 for c in checks if c["passed"]),
        "failed": sum(1 for c in checks if not c["passed"]),
        "serving_model_version": served_version(),
        "checks": checks,
    }
    OUT_JSON.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    md = [
        "# Final Live Acceptance Report",
        "",
        f"Generated `{summary['generated_at']}` by `evaluation/final_acceptance_demo.py`.",
        "",
        f"- **Verdict:** `{summary['passed']}/{summary['total_checks']} PASS` (`failed={summary['failed']}`)",
        f"- **Active Serving Champion After Suite:** `v{summary['serving_model_version']}`",
        "",
        "| Stage | Acceptance Check | Verdict | Measured Evidence |",
        "|---|---|---|---|",
    ]
    for c in checks:
        md.append(f"| `{c['stage']}` | {c['check']} | `{'PASS' if c['passed'] else 'FAIL'}` | `{c['detail']}` |")
    OUT_MD.write_text("\n".join(md) + "\n", encoding="utf-8")
    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run_suite()))
