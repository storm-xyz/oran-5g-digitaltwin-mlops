"""
Live P0 Backpressure & Forwarding Backlog Recovery Acceptance Test.

Drives the running Docker stack through a genuine long InfluxDB outage:
  1. Verifies `oran-data-pipeline` container ID & `StartedAt` timestamp.
  2. Stops `oran-influxdb` (`docker compose stop influxdb`).
  3. Publishes 5,200 uniquely tagged telemetry records (`gnb_id=bp_audit_<tag>`)
     to Kafka (`5g_metrics`) so `oran-data-pipeline` exceeds `MAX_PENDING_RECORDS`
     (5,000), enters `paused=True` (`consumer.pause()`), and sits in `poll() -> None`
     across multiple backoff cycles.
  4. Restarts `oran-influxdb` (`docker compose start influxdb`) WITHOUT restarting
     `oran-data-pipeline`.
  5. Verifies automatic `consumer.resume()`, zero container restart, 0 lost messages
     in InfluxDB (`5,200 / 5,200` persisted), and bounded FastAPI forwarding backlog
     metrics (`max_backlog_seen <= max_backlog_limit`, lag & evicted stale frame counts).

Writes `evaluation/results/backpressure_recovery.json` and `BACKPRESSURE_RECOVERY.md`.
"""

import json
import subprocess
import time
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_JSON = ROOT / "evaluation" / "results" / "backpressure_recovery.json"
OUT_MD = ROOT / "evaluation" / "results" / "BACKPRESSURE_RECOVERY.md"

ENV = dict(
    line.split("=", 1)
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines()
    if "=" in line and not line.lstrip().startswith("#")
)
INFLUX_TOKEN = ENV["INFLUXDB_TOKEN"].strip().strip('"').strip("'")
INFLUX_ORG = ENV.get("INFLUXDB_ORG", "oran_lab").strip()
INFLUX_BUCKET = ENV.get("INFLUXDB_BUCKET", "five_g_metrics").strip()


def sh(cmd: list[str], timeout: int = 120) -> str:
    res = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=timeout)
    if res.returncode != 0:
        raise RuntimeError(f"Command failed ({cmd}): {res.stderr.strip()}")
    return res.stdout.strip()


def container_started_at(name: str) -> str:
    return sh(["docker", "inspect", "-f", "{{.State.StartedAt}}", name])


def read_pipeline_stats() -> dict:
    raw = sh(["docker", "exec", "oran-data-pipeline", "cat", "/tmp/pipeline_stats.json"])
    return json.loads(raw)


def publish_probes_in_container(gnb_tag: str, count: int) -> None:
    code = f"""
import json
from datetime import datetime, timezone, timedelta
from confluent_kafka import Producer

p = Producer({{'bootstrap.servers': 'kafka:9092', 'linger.ms': 5}})
base_t = datetime.now(timezone.utc) - timedelta(minutes=10)
for i in range({count}):
    ts = (base_t + timedelta(milliseconds=i * 50)).isoformat()
    rec = {{
        'cell_id': f'bp_cell_{{i % 20:02d}}',
        'gnb_id': {gnb_tag!r},
        'timestamp': ts,
        'prb_util_dl': 44.0,
        'prb_util_ul': 21.0,
        'cqi_avg': 12.0,
        'rsrp_avg': -84.0,
        'rsrq_avg': -8.5,
        'sinr_avg': 19.0,
        'connected_ues': i + 1,
        'dl_throughput_mbps': 48.0,
        'ul_throughput_mbps': 8.0,
        'latency_ms': 11.0,
        'packet_loss_rate': 0.0,
        'handover_success_rate': 99.6,
        'kpi_rrc_sr': 99.9,
        'kpi_dcr': 0.0,
        'kpi_erab_sr': 99.9,
        'cell_availability': 100.0,
        'csfb_sr': 100.0,
        'is_anomaly': 0,
    }}
    p.produce('5g_metrics', json.dumps(rec).encode('utf-8'))
    if i % 1000 == 999:
        p.poll(0)
p.flush(30)
print('PUBLISHED', {count})
"""
    sh(["docker", "exec", "oran-data-pipeline", "python", "-c", code], timeout=90)


def count_persisted_probes_in_influx(gnb_tag: str) -> int:
    flux = f'''
from(bucket: "{INFLUX_BUCKET}")
  |> range(start: -2h)
  |> filter(fn: (r) => r._measurement == "cell_metrics" and r.gnb_id == "{gnb_tag}" and r._field == "connected_ues")
  |> count()
'''
    req = urllib.request.Request(
        f"http://127.0.0.1:8086/api/v2/query?org={INFLUX_ORG}",
        data=flux.encode("utf-8"),
        headers={
            "Authorization": f"Token {INFLUX_TOKEN}",
            "Content-Type": "application/vnd.flux",
            "Accept": "application/csv",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as r:
        csv_text = r.read().decode("utf-8", errors="replace")

    total = 0
    for line in csv_text.splitlines():
        s = line.strip()
        if not s or s.startswith("#") or s.startswith(",result,table"):
            continue
        parts = s.split(",")
        try:
            total += int(parts[-1])
        except ValueError:
            pass
    return total


def wait_influx_http(timeout_sec: int = 45) -> None:
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        try:
            with urllib.request.urlopen("http://127.0.0.1:8086/health", timeout=3) as r:
                if r.status == 200:
                    return
        except Exception:
            pass
        time.sleep(1.0)
    raise RuntimeError("InfluxDB did not become healthy in time")


def main() -> int:
    tag = f"bp_audit_{uuid.uuid4().hex[:8]}"
    probe_count = 5200

    started_before = container_started_at("oran-data-pipeline")
    stats_before = read_pipeline_stats()
    fwd_before = stats_before["forwarding"]

    print(f"[1/5] Baseline stats loaded (consumed={stats_before['consumed_total']}, paused={stats_before['paused']}). Stopping InfluxDB...")
    t_outage_start = time.time()
    sh(["docker", "compose", "stop", "influxdb"])

    try:
        print(f"[2/5] Publishing {probe_count} tagged probes ({tag}) during InfluxDB outage to trigger 5,000-record backpressure pause...")
        publish_probes_in_container(tag, probe_count)

        # Wait until data-pipeline buffers >= 5000 records and sets paused=True
        paused_observed = False
        stats_during = stats_before
        deadline = time.time() + 45
        while time.time() < deadline:
            stats_during = read_pipeline_stats()
            if stats_during.get("paused") and stats_during.get("buffered_records", 0) >= 5000:
                paused_observed = True
                break
            time.sleep(1.0)

        # Hold outage for 8 additional seconds so multiple `poll() -> None` cycles occur while paused
        print(f"[3/5] Backpressure state: paused={stats_during.get('paused')}, buffered={stats_during.get('buffered_records')}. Holding outage across poll()->None cycles...")
        time.sleep(8.0)
        outage_duration_sec = round(time.time() - t_outage_start, 2)
    finally:
        print("[4/5] Starting InfluxDB (WITHOUT restarting oran-data-pipeline)...")
        t_recovery_start = time.time()
        sh(["docker", "compose", "start", "influxdb"])
        wait_influx_http()

    # Wait for automatic flush + consumer.resume() + remaining probes to drain
    resumed_at = None
    persisted_probes = 0
    stats_after = stats_during
    deadline = time.time() + 90
    while time.time() < deadline:
        stats_after = read_pipeline_stats()
        if resumed_at is None and not stats_after.get("paused") and stats_after.get("resume_count", 0) > stats_before.get("resume_count", 0):
            resumed_at = round(time.time() - t_recovery_start, 2)
        if resumed_at is not None and stats_after.get("buffered_records", 0) < 50:
            persisted_probes = count_persisted_probes_in_influx(tag)
            if persisted_probes >= probe_count:
                break
        time.sleep(2.0)

    if persisted_probes < probe_count:
        time.sleep(4.0)
        persisted_probes = count_persisted_probes_in_influx(tag)
        stats_after = read_pipeline_stats()

    started_after = container_started_at("oran-data-pipeline")
    fwd_after = stats_after["forwarding"]

    checks = [
        {"check": "backpressure_pause_triggered", "passed": paused_observed, "detail": f"max_buffered={stats_after['max_buffered_seen']}"},
        {"check": "auto_resumed_without_restart", "passed": resumed_at is not None and started_before == started_after, "detail": f"resume_sec={resumed_at}, restarted={started_before != started_after}"},
        {"check": "zero_lost_messages_in_influxdb", "passed": persisted_probes == probe_count, "detail": f"persisted={persisted_probes}/{probe_count} (lost={probe_count - persisted_probes})"},
        {"check": "forwarding_backlog_strictly_bounded", "passed": fwd_after["max_backlog_seen"] <= fwd_after["max_backlog_limit"], "detail": f"peak_backlog={fwd_after['max_backlog_seen']}/{fwd_after['max_backlog_limit']}"},
    ]
    all_passed = all(c["passed"] for c in checks)

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "probe_tag": tag,
        "all_passed": all_passed,
        "outage_duration_sec": outage_duration_sec,
        "recovery_to_auto_resume_sec": resumed_at,
        "data_pipeline_restarted": started_before != started_after,
        "started_at_before": started_before,
        "started_at_after": started_after,
        "probes_published": probe_count,
        "probes_persisted_in_influx": persisted_probes,
        "lost_messages_in_influx": probe_count - persisted_probes,
        "max_buffered_records_seen": stats_after["max_buffered_seen"],
        "pause_events_delta": stats_after["pause_count"] - stats_before["pause_count"],
        "resume_events_delta": stats_after["resume_count"] - stats_before["resume_count"],
        "forwarding_backlog_metrics": {
            "max_backlog_limit": fwd_after["max_backlog_limit"],
            "peak_backlog_seen": fwd_after["max_backlog_seen"],
            "enqueued_delta": fwd_after["enqueued_total"] - fwd_before["enqueued_total"],
            "forwarded_ok_delta": fwd_after["forwarded_ok_total"] - fwd_before["forwarded_ok_total"],
            "forward_failed_delta": fwd_after["forward_failed_total"] - fwd_before["forward_failed_total"],
            "evicted_stale_ui_frames_delta": fwd_after["dropped_backlog_total"] - fwd_before["dropped_backlog_total"],
            "max_delivery_lag_ms": fwd_after["max_lag_ms"],
        },
        "checks": checks,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(report, indent=2), encoding="utf-8")

    fm = report["forwarding_backlog_metrics"]
    md = [
        "# Kafka Backpressure Pause/Resume & Bounded Forwarding Recovery Report",
        "",
        f"Generated `{report['generated_at']}` by `evaluation/backpressure_recovery.py`.",
        "",
        "## Summary Verdict",
        "",
        f"- **All P0 Checks Passed:** `{all_passed}`",
        f"- **InfluxDB Outage Duration:** `{outage_duration_sec} s` (held after reaching `{stats_after['max_buffered_seen']}` buffered records & `paused=True`)",
        f"- **Time from InfluxDB Start to Auto-Resume (`consumer.resume()`):** `{resumed_at} s`",
        f"- **`oran-data-pipeline` Restarted:** `{report['data_pipeline_restarted']}` (`StartedAt` unchanged: `{started_after}`)",
        "",
        "## Message Integrity & Forwarding Backlog Measurements",
        "",
        "| Metric | Measured Value | Meaning |",
        "|---|---|---|",
        f"| Tagged Probes Published (`{tag}`) | `{probe_count}` | Exceeds `MAX_PENDING_RECORDS=5000` during outage |",
        f"| Probes Persisted in InfluxDB | `{persisted_probes}` | Exact count queried from InfluxDB after auto-resume |",
        f"| **Lost Records in Storage (InfluxDB)** | **`{report['lost_messages_in_influx']}`** | At-least-once offset commit holds through pause/resume |",
        f"| Peak Consumer Buffer Size | `{report['max_buffered_records_seen']}` | Capped at `MAX_PENDING_RECORDS` while paused |",
        f"| Pause / Resume Transitions | `{report['pause_events_delta']} / {report['resume_events_delta']}` | Resumed automatically inside `poll() -> None` branch |",
        f"| Forwarding Backlog Cap (`MAX_FORWARD_BACKLOG`) | `{fm['peak_backlog_seen']} / {fm['max_backlog_limit']}` | Strictly bounded memory for `/predict` UI forwarding |",
        f"| Forwarded to FastAPI `/predict` | `{fm['forwarded_ok_delta']}` | Live predictions delivered during & after recovery |",
        f"| Evicted Stale UI-Preview Frames | `{fm['evicted_stale_ui_frames_delta']}` | Oldest burst frames shed intentionally so UI stays real-time |",
        f"| Peak Forwarding Lag | `{fm['max_delivery_lag_ms']} ms` | Maximum queue wait before `/predict` completion |",
    ]
    OUT_MD.write_text("\n".join(md) + "\n", encoding="utf-8")
    for c in checks:
        print(f"{'PASS' if c['passed'] else 'FAIL'}  {c['check']}  {c['detail']}")
    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
