# Demo Recording Script (4–5 minutes)

A repeatable recording guide for the defense backup video. Keep the live Docker stack running before starting (`docker compose ps` shows all **14/14** services `healthy`).

## Pre-flight (before hitting Record)

1. Open 4 browser tabs:
   - Dashboard UI: `http://localhost` (sign in, press `Ctrl+F5` — opens directly on **5G O-RAN Lab** `CORE`), dual **Model Arena**, **Copilot (`5G Security`)**, and `http://localhost/ops`
   - MLflow Registry: `http://localhost/mlflow/` (`admin` login required; raw port `5000` is closed)
   - Grafana: `http://localhost:3001` (open **5G Security & MLOps** dashboard `oran-5g-security-mlops`)
   - Prometheus Targets: `http://localhost/prometheus/targets` (`admin` login required; raw port `9090` is closed)
2. Ensure **`oran-5g-replay`** is running (`docker compose -f docker-compose.yaml -f docker-compose.code.yaml -f docker-compose.oran5g.yaml up -d --no-build --pull never`) so Kafka topic `oran_5g_flows` streams live into the UI, `auto-drift-check`, and Prometheus (`/metrics`: `oran_5g_*`, `oran_5g_drift_share`).
3. **Gemini Copilot (`gemini-3-flash-preview`)** is live (`ask source: gemini`, `suggest source: gemini`). If quota or internet ever drops, Copilot falls back automatically to the deterministic rule engine (`rules_5g`).
4. Open a terminal inside the project directory with `$API_KEY` loaded in your shell session (never display `.env` on screen).

## Shot-by-shot flow

| Time | Segment | Action | What to say |
|---|---|---|---|
| `0:00–0:40` | **Dual-Track Scope & Honesty** | Show Dashboard Overview & README | "We combine two honest tracks: real **5G O-RAN** data (`NetsLab-5GORAN-IDD`: 1.72M Zeek flows + 45k 1s RF/MAC rows, real attack labels) for our **`v4 @champion`** 6-model ensemble (50 behavioral features: `+service + 8` ratios), plus an **LTE hourly** streaming/closed-loop harness (synthesized RF, threshold labels, simulated RAN) proving 1,000 rows/s, 10-min outage resilience, RBAC, and audit." |
| `0:40–1:35` | **5G O-RAN Lab, Live `+5/+10/+15m` (`v4`) & Arena** | Open **Model Arena** (default: **5G O-RAN Flows**) then **5G O-RAN Lab** (`/#oran5g`). Click presets, toggle `+5/+10/+15m` live radio forecast (`GET /api/5g/forecast?ue_id=1`), `Chrono Days` vs `seg_id`, and **`ns-3.41` / `5G-LENA` / `srsRAN` reports** | "Identical flows never cross train and test (`128,745` distinct patterns). At threshold `0.325` (`<=5%` val FPR), `v4` hits `AUC 0.9933`, `Macro F1 0.9222`, `LOAO AUC 0.9756`, catches `97.55%` of attacks (`7.8%` test FPR; live Kafka stream `0` FP on 150 rows). Over 53 days of drift, `v4` forecast wins **`14/15`** at `+5/+10/+15m` (plus **Per-UE** for `9` UEs); only `+15m ulBler` falls back honestly to `last_value`." |
| `1:35–2:25` | **Simulated Closed-Loop + `5G-LENA v3.1` + `srsRAN/Open5GS ZMQ`** | Inject `congestion` in **Chaos Injector**, open **Closed-Loop RIC** (`Attempt 1 → Stage-2`), then cite **`5G-LENA v3.1` (`n78`)**, **`srsRAN + Open5GS + srsUE (ZMQ)`**, and `ns-3.41` Mid-Sim (`7.25→68.33→7.42 ms`) | "In-app actions run on `ran_simulator.py`. Independently: (1) `ns-3.41` mid-sim drops delay `-89.1%`; (2) `5G-LENA v3.1` (`n78 3.5 GHz / 20 MHz / μ=1`, 10 seeds) halves `650 m` loss (`16.21%→8.16%`) and slashes `DDoS+TBF` delay `65.83→6.72 ms (-89.8%)`; (3) real **Open5GS 5GC + srsRAN gNB + srsUE (ZMQ)** establishes `NGAP/RRC/PDU 10.45.0.2` and shapes DL `iperf3 -R` **`25.58→1.258 Mbps (-95.1%)`** with `0.0%` loss. Software/ZMQ only — no commercial tower RF." |
| `2:25–3:25` | **MLOps Lifecycle (LTE `v150` + 5G `v4` + Live `error_trigger`)** | Open `/mlflow/` (show `oran_5g_flow_ids v4 @champion` with all 8 files), then show `pytest tests/` (`256 passed`) or `evaluation/e2e_lifecycle.py` | "Both pipelines enforce Champion/Challenger gates (`v154` rejected vs `v150`; `v4` replaced `v3` on same val rows: `0.9300` vs `0.9253`). `retraining_trigger.py` calls BOTH `auto-drift-check` AND `error-trigger-check` every `300s` (Prometheus `oran_5g_live_error_rate/macro_f1`, staging gated retries in `oran5g_retrain_queue`). Rollback validates artifacts (`v999→404`, legacy `v1→503`)." |
| `3:25–4:10` | **Security, Ops & Observability** | Open `/ops` (admin-only links to `/mlflow/` & `/prometheus/`), Grafana **`5G Security & MLOps`** dashboard, Prometheus `/targets` | "3-role RBAC protects every API route (`401` unauth), internal tools return a friendly `403` HTML page for lower roles, raw ports `5000`/`9090` are closed, and Prometheus scrapes `/metrics` every 15s." |
| `4:10–4:50` | **Backup & Reproducibility** | Show `restore_drill.json` (`23s`, `252,855` InfluxDB rows, backup `20261230_225023`) or run `python scripts/backup.py drill` | "CI runs tests, UI build, and Docker builds automatically. The backup restores into throw-away volumes and verifies row counts and the champion model in 23 seconds." |

## Automated Backup Video (`1080p` MP4)

An automated silent H.264 walkthrough built from live UI screenshots and verified evaluation JSON outputs is already generated at [`docs/demo_walkthrough.mp4`](demo_walkthrough.mp4) (`53.4s`, rebuild via `python scripts/build_demo_video.py`).

## Backup automated script run

If anything misbehaves live during recording or Q&A, run the deterministic scripts:

```bash
uv run --python 3.11 --with-requirements tests/requirements.txt --with lightgbm --with catboost pytest tests/ -q  # 256 passed
python evaluation/acceptance.py   # clean restart + 49/49 checks, writes results/ACCEPTANCE.md
python evaluation/demo.py
python evaluation/e2e_lifecycle.py
python evaluation/ns3_validation/run_ns3_eval.py  # independent ns-3.41 validation (5 seeds)
```
