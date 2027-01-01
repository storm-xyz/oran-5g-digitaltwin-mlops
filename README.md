<div dir="rtl">

# O-RAN 5G Digital Twin — Drift-Aware MLOps Platform

**منصة توأم رقمي وخط أنابيب MLOps متكامل: مسار 5G O-RAN حقيقي (`NetsLab-5GORAN-IDD`, `v4 @champion`) + مسار LTE ساعي لاختبار البث والضغط + تحقق `5G-LENA v3.1` و`srsRAN/Open5GS ZMQ`**

</div>

<p align="center">
  <strong>Real 5G O-RAN Core (<code>v4 @champion</code>) • LTE Stress-Test Harness • 6 Models + Ensemble • Live <code>error_trigger</code> • <code>5G-LENA v3.1</code> &amp; <code>srsRAN/Open5GS ZMQ</code> • Gemini Copilot</strong>
</p>

---

## Scope & Honest Data Note

> **Dual-track architecture — real 5G O-RAN core + LTE streaming/closed-loop harness.**
> - **Primary Core (5G O-RAN):** Uses real measured **`NetsLab-5GORAN-IDD`** data (`Network_Dataset.csv`: 1,723,817 Zeek flows; `Lower_Layer_Data.db`: 45,244 1-second RF/MAC rows across 9 UEs, real attack labels: `DoS`, `DDoS`, `Probe`, `BruteForce`, `Web`). Labels represent **cyber/traffic attacks**, NOT commercial tower hardware trouble tickets.
> - **Secondary Track (LTE Harness):** `Dataset_Clean_ML.csv` holds **hourly LTE (4G)** cell counters (`eNodeB_*`, suffix `_L` = 96.4%). PRB, CQI, RSRP, RSRQ, SINR, latency, packet loss, and UE count are **synthesized**, the anomaly label is a **threshold rule** (`DCR>0.05 | RRC_SR<99 | Availability<99 | HOSR<95`), and in-app remediation runs on a **simulated RAN**.
> - **NR Protocol Validation:** Validated across 4 independent layers — `ran_simulator.py`, `ns-3.41` (LTE/EPC), **`5G-LENA v3.1` (`ns-3.42`, Band `n78`)**, and **`srsRAN Project + Open5GS + srsUE` (ZeroMQ virtual RF)**. None of these are commercial operator RF towers.
> - Full evidence matrix: [docs/EVIDENCE.md](docs/EVIDENCE.md) · Sign-off sheet: [docs/SIGN_OFF_SHEET.md](docs/SIGN_OFF_SHEET.md).

---

## O-RAN Architecture Mapping

```mermaid
flowchart LR
  subgraph RAN["Simulated E2 Node / O-CU + O-DU"]
    DT["digital-twin\n(LTE Replay + Synthetic RF)"]
  end

  subgraph BUS["E2 / O1 Telemetry & Storage"]
    K["Kafka + ZooKeeper\n(Streaming Bus)"]
    DP["data-pipeline\n(Consumer & Writer)"]
    IDB["InfluxDB 2.7\n(O1 Time-Series DB)"]
  end

  subgraph NONRT["Non-RT RIC / rApp Layer"]
    ML["mlops-pipeline\n(Evidently Drift + AutoML:\nXGBoost / LightGBM / CatBoost\n+ Champion/Challenger Gate)"]
    MLF["MLflow 2.19\n(Model Registry)"]
  end

  subgraph NEARRT["Near-RT RIC / xApp Layer (Simulated Closed-Loop)"]
    API["fastapi-app\n(Predict + Online Rolling/Lag\n+ TreeSHAP + RCA + Remediation)"]
    ALT["alerts.py / notifier.py\n(Optional Webhook / Telegram)"]
  end

  subgraph SMO["O1 / SMO Observability & UI"]
    PROM["Prometheus (internal)\n(via /prometheus/, admin login)"]
    GRF["Grafana :3001\n(Dashboards + Alert Rules)"]
    UI["React UI via Nginx :80\n(Operator Console)"]
  end

  DT --> K --> DP --> IDB
  DP -->|"POST /predict"| API
  IDB --> ML -->|"Register & Gate"| MLF
  ML -->|"POST /reload (if promoted)"| API
  MLF --> API
  API --> PROM --> GRF
  IDB --> GRF
  API --> UI
  API -.-> ALT
  ML -.-> ALT
```

### Real vs Synthesized vs Simulated

| Layer | Type | Notes |
|---|---|---|
| 10 KPIs in `Dataset_Clean_ML.csv` (`RRC_SR`, `DCR`, `ERAB_SR`, `DL/UL Thrp`, `HOSR`, `InterFreq/InterRAT`, `Availability`, `CSFB_SR`) | **Real measured (LTE 4G, hourly)** | `1,959,516` rows, `2,434` eNodeBs, `20,250` cells, 2025-06-01 → 2025-06-05 |
| `prb_util_dl/ul`, `cqi_avg`, `rsrp_avg`, `rsrq_avg`, `sinr_avg`, `connected_ues`, `latency_ms`, `packet_loss_rate` | **Synthesized** | Generated in `train.py` / `twin_engine.py` |
| `is_anomaly` label | **Threshold rule** | Not verified incident tickets |
| Closed loop / Chaos Injector | **Simulated RAN** | The twin applies faults and RIC actions as physical causes (load, interference, path loss, delay, handover). The result is measured from the readings that follow, and an action can fail. Fault and action strengths are this project's assumptions ([remediation.json](evaluation/results/remediation.json)) |

---

## Key Features

- **5G O-RAN Security & Drift-Aware MLOps Core (`oran_5g_flow_ids v4 @champion`):** Primary landing experience (**`5G O-RAN Lab`**, dual **`Model Arena`**, and **`5G Security` Copilot** powered by live **Gemini `gemini-3-flash-preview`** with `rules_5g` fallback), backed by real **NetsLab-5GORAN-IDD** (`Lower_Layer_Data.db`: 45,244 1s RF/MAC rows; `Network_Dataset.csv`: 1,723,817 Zeek flows, behavioral only). Trains **6 families + Soft-Voting Ensemble** (`50` features: `+service + 8` ratios, zero IPs/ports/UIDs) on a strict **60/20/20 train/val/test split** (identical flows stay in one part, threshold `0.325` chosen on validation, full LOAO), serves live ensemble votes + `TreeSHAP (XGB+LGB+Cat) + Grad×Input (MLP)` + disagreement checks, replays real 5G flows through **Kafka (`oran_5g_flows`)** (`docker-compose.oran5g.yaml` → `POST /api/5g/stream/ingest` → SQLite + Prometheus `/metrics`), provides a **Simulated 5G Security xApp** policy engine (`Traffic-Guard`, `Recon-Shield`, `Auth-Guard`, `App-Filter`, `HITL-Triage` — no real RAN attached), runs automated **`auto-drift-check`** and **`error-trigger-check`** every `300s`, and exposes MLflow lifecycle routes (`/api/5g/mlops/{status,drift-check,error-trigger-check,reload,rollback/{version}}`).
- **AutoML & Promotion Gate (LTE track):** Compares **XGBoost**, **LightGBM**, and **CatBoost** on chronological `train / val / promotion holdout / final test` slices. A challenger takes `@champion` only if it is not worse than the live champion on the **promotion holdout**; the **final test** is only reported and never reaches the gate ([SPLITS.md](evaluation/results/SPLITS.md)). Uploaded CSVs are split by time (plus unseen cells), by cell when there is no time column, and randomly only as a reported fallback.
- **Train/Serve Feature Parity:** Exact per-cell `roll5 / std5 / lag1` computation (`fastapi_app/online_features.py`) using original measurement timestamps, persisted on graceful shutdown.
- **Explainability & RCA:** TreeSHAP attribution + deterministic 5-mode telecom RCA (`5/5` Chaos presets verified) + optional Gemini Copilot (with clean rule fallback).
- **Observability & Alerting:** Zero-dependency Prometheus `/metrics` endpoint + internal `prometheus` container (proxied at `/prometheus/`, `admin` login required) + Grafana Prometheus datasource + provisioned Alert Rules (`monitoring/grafana/provisioning/alerting/alerts.yml`) + optional Webhook/Telegram alerts (`ALERT_WEBHOOK_URL`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`).
- **CI/CD Automation:** GitHub Actions workflow (`.github/workflows/ci.yml`) runs Python compile check, `pytest`, UI production build (`npm ci && npm run build`), Compose manifest validation, and Docker image builds.
- **`5G-LENA v3.1` (`ns-3.42` + `nr`) & Real `srsRAN Project + Open5GS + srsUE (ZMQ)` ([5G_LENA_NR_VALIDATION.md](evaluation/results/5G_LENA_NR_VALIDATION.md), [SRSRAN_OPEN5GS_ZMQ.md](evaluation/results/SRSRAN_OPEN5GS_ZMQ.md)):**
  - **`5G-LENA v3.1` (`Band n78 / 3.5 GHz / 20 MHz / μ=1`, `UMi_StreetCanyon + Shadowing`, `10` seeds):** `650 m +6 dB` power boost halves loss (`16.21% → 8.16%`) and slashes latency `-59.3%` (`227.18 → 92.41 ms`); `1,600 m` ceiling hits `46.71%` loss; `DDoS 43.78 Mbps` + `TbfQueueDisc 1.5 Mbps` cuts attacker `-96.4%`, loss `3.61% → 0.01%`, and delay **`65.83 → 6.72 ms` (`-89.8%`)**.
  - **Real `Open5GS 5GC + srsRAN Project gNB + srsUE (ZeroMQ)`:** `NGAP=True` (`Number of gNBs is now 1`), `RRC=True` (`SIB1 acquired -> rrcSetupRequest`), **`PDU Session IP: 10.45.0.2`** (`6s`), `ping: 0.0% loss / 31.47 ms`, DL `iperf3 -R`: **`25.58 → 1.258 Mbps` (`-95.1%`)** after `tc tbf 1.5mbit` on `ogstun`. *(Software 5G NR / ZeroMQ virtual RF — no physical RF tower hardware.)*
- **Academic Rigor & Literature Context ([5G_ACADEMIC_RIGOR.md](evaluation/results/5G_ACADEMIC_RIGOR.md), [5G_LITERATURE_BENCHMARK.md](evaluation/results/5G_LITERATURE_BENCHMARK.md)):** 4-way pattern-disjoint split (`train/val_thr/promo_holdout/final_test`), 3-seed stability, paired **DeLong/McNemar/Bootstrap 95% CIs**, prevalence-adjusted operating points (`0.1%–90%` at `FPR<=5%/1%/0.5%`), full **`1.72M`** scaling curve (`625,608` patterns, `29.5%` collisions), **XAI Deletion/Insertion faithfulness** (verifying `L1-normalized` ensemble beats raw averaging & random baseline), and adversarial jitter/padding robustness.
- **Backups & Optional Postgres Backend:** `scripts/backup.py` copies the models, telemetry, accounts and logs, and its restore drill proves the copy works ([restore_drill.json](evaluation/results/restore_drill.json)); optional PostgreSQL 16 MLflow override (`docker-compose.postgres.yaml`).
- **Outage handling:** the Kafka consumer pauses at 5,000 unwritten records and resumes by itself; offsets are committed only after InfluxDB accepts the data. Live forwarding to the API is a bounded queue with counted retries and drops ([outage.json](evaluation/results/outage.json)).
- **Forecasting (Dual-Horizon):** **LTE track** serves the **next hourly reading** per cell (`h=1`, mean of last 6 hourly readings). **5G O-RAN radio track** serves live **`+5 / +10 / +15 min`** and **`Per-UE` (9 UEs)** forecasts via `GET /api/5g/forecast?minutes=5|10|15&ue_id=<id>` (`v4`: **`14/15`** proven wins over `last_value` with zero test peeking; `+15m ulBler` falls back honestly; [5G_MINUTES_V4.md](evaluation/results/5G_MINUTES_V4.md)).
- **Early warning in the app:** a separate model warns 3 and 6 readings (hours) ahead, for every live cell, and the app counts how many of its own warnings came true ([EARLY_WARNING.md](evaluation/results/EARLY_WARNING.md)).
- **Accounts and audit:** sign-in with viewer, engineer and admin roles, and a log of who did what. Incidents, actions and accounts are stored in SQLite and survive restarts. `/ops` shows them.
- **Live source:** `live-connector` takes CSV files dropped in `incoming/` or `POST :8100/telemetry`, and rejects bad rows with the reason.
- **Security:** every API route needs a session or the service `X-API-Key` (`401` otherwise). **MLflow** (`/mlflow/`) and **Prometheus** (`/prometheus/`) sit behind Nginx `admin` auth with a friendly `403` page for lower roles and raw host ports `5000`/`9090` closed. Localhost-only binding (`BIND_ADDR=127.0.0.1`), optional Azure HTTPS + login overlay (`docker-compose.cloud.yaml`).

---

## Quick Start

```bash
# Prerequisites: Docker Engine 24+, Docker Compose v2+, 8 GB RAM (16 GB recommended)
cd oran-5g-digitaltwin-mlops
cp .env.example .env   # fill required secrets (never commit .env)
# Place in the project root BEFORE the first start (Docker creates an empty folder for a missing file):
#   Dataset_Clean_ML.csv   LTE readings
#   Lower_Layer_Data.db    5G radio rows (NetsLab-5GORAN-IDD), for the radio charts of the 5G Lab
# Network_Dataset.csv (same dataset) is needed only to retrain the 5G model: the served
# model and the flows of the live stream are in the repository.

# Start the 13 services, and with the last file the 5G flow stream (14 containers)
docker compose -f docker-compose.yaml -f docker-compose.oran5g.yaml up --build -d

# First account. The password (10+ characters) is read from standard input and stored only as a hash
docker exec -i -u 1000 oran-fastapi python -m core.users admin admin

# Check health & logs
docker compose ps
docker compose logs -f mlops-pipeline
```

### Optional Overrides

```bash
# Run this folder's Python code in the images you already have: no build, no download
docker compose -f docker-compose.yaml -f docker-compose.code.yaml up -d --no-build --pull never

# Optional: add live real 5G O-RAN Kafka flow replay worker (topic: oran_5g_flows)
docker compose -f docker-compose.yaml -f docker-compose.code.yaml -f docker-compose.oran5g.yaml up -d --no-build --pull never

# Switch MLflow backend from SQLite to PostgreSQL 16 (requires MLFLOW_DB_PASSWORD)
docker compose -f docker-compose.yaml -f docker-compose.postgres.yaml up -d

# Linux-only host: add cAdvisor container metrics (not for Windows Docker Desktop)
docker compose -f docker-compose.yaml -f docker-compose.cadvisor.yaml up -d

# Cloud HTTPS + basic-auth overlay (Azure steps in deploy/azure/README.md)
docker compose -f docker-compose.yaml -f docker-compose.cloud.yaml up -d
```

---

## Service URLs

All ports bind to `127.0.0.1` by default (configurable via `BIND_ADDR`).

| Service | URL | Credentials / Notes |
|---|---|---|
| **Web UI (via Nginx)** | http://localhost | Sign in with an app account |
| **Operations page** | http://localhost/ops | Early warnings, incident log, actions, audit trail, accounts |
| **Live connector** | http://localhost:8100/telemetry | `X-API-Key` required |
| **FastAPI Docs** | http://localhost:8000/docs | Session or `X-API-Key` required |
| **FastAPI Prometheus Metrics** | http://localhost:8000/metrics | Scraped by Prometheus every 15s |
| **Prometheus UI** | http://localhost/prometheus/ | Behind `admin` login (raw port `9090` closed) |
| **Grafana Dashboard & Alerts** | http://localhost:3001 | `GRAFANA_ADMIN_USER` / `GRAFANA_ADMIN_PASSWORD` |
| **MLflow Registry** | http://localhost/mlflow/ | Behind `admin` login (raw port `5000` closed; SQLite by default) |
| **InfluxDB UI** | http://localhost:8086 | `INFLUXDB_USER` / `INFLUXDB_PASSWORD` |
| **Kafka** | `localhost:9092` | Single-node dev broker (RF=1; cluster needed for HA) |

---

## Scientific Evaluation Highlights (`2,000` cells / `193,457` rows)

Full report: [evaluation/results/REPORT.md](evaluation/results/REPORT.md) (`evaluation/evaluate.py`).

- **T0 (circular, label KPIs included):** Rule = `1.000`, XGBoost = `0.997–0.998` → proves in-app ~99% accuracy merely reflects the threshold rule.
- **T1 / T1b (leakage-free, label KPIs dropped):** XGBoost F1 = `0.500–0.522` (ROC-AUC about `0.80`, PR-AUC `0.63–0.64`).
- **T2 Early Warning vs Persistence Rule (95% bootstrap CI over cells):**

| Horizon | Split | Persistence F1 | XGBoost F1 | F1 Gain | 95% CI | Significant? |
|---|---|---:|---:|---:|---:|---|
| `+1h` | temporal | `0.702` | `0.707` | `+0.0052` | `[-0.0016, +0.0125]` | No |
| `+1h` | unseen_cell | `0.688` | `0.685` | `-0.0030` | `[-0.0182, +0.0144]` | No |
| `+3h` | **temporal** | `0.631` | **`0.655`** | **`+0.0243`** | **`[+0.0144, +0.0336]`** | **Yes** |
| `+3h` | unseen_cell | `0.639` | `0.638` | `-0.0012` | `[-0.0225, +0.0224]` | No |
| `+6h` | **temporal** | `0.645` | **`0.676`** | **`+0.0305`** | **`[+0.0176, +0.0443]`** | **Yes** |
| `+6h` | unseen_cell | `0.652` | `0.681` | `+0.0289` | `[-0.0007, +0.0595]` | No |

How to state it: on LTE cells already seen in training, the model beats the persistence rule by about 0.02–0.03 F1 at +3h and +6h. At +1h, and on cells it never saw, no advantage is proven. The label is a threshold rule, so this is not evidence about real incidents or 5G. Library versions move these F1 values by up to 0.005.

- **T3 Unsupervised Isolation Forest (zero labels used):** `ROC-AUC 0.892 / PR-AUC 0.671` (temporal, all KPIs) and `0.882 / 0.618` (unseen cells, all KPIs); `0.645 / 0.261` without label KPIs.

### Adaptive retraining ([RETRAINING.md](evaluation/results/RETRAINING.md))

| Scenario | Static (1 training) | Periodic | Drift policy at the live 30% threshold |
|---|---|---|---|
| Real data, unchanged | 0.7073 | 0.7059 (6 trainings) | 0.7073 (1 training) |
| Synthetic: throughput halves | 0.6967 | 0.7002 (6) | 0.7015 (4) |
| Synthetic: three counters change meaning | 0.3811 | 0.5737 (6) | 0.5743 (4) |

Retraining did not help on 4 days of unchanged data, helped slightly after a load shift, and was necessary after the counters changed meaning. The drift policy decides **how often** training runs; it is not claimed to be more accurate than periodic retraining.

---

### Real 5G O-RAN Track (`NetsLab-5GORAN-IDD` — `oran_5g_flow_ids v4 @champion`)

Full reports: [5G_ORAN_REPORT.md](evaluation/results/5G_ORAN_REPORT.md), [5G_MODEL_ARENA.md](evaluation/results/5G_MODEL_ARENA.md), and [5G_HORIZON_DRIFT.md](evaluation/results/5G_HORIZON_DRIFT.md). Labels are real ground-truth **cyber/traffic attacks** (`DoS`, `DDoS`, `Probe`, `BruteForce`, `Web`), NOT commercial tower hardware trouble tickets.

- **Attack detection on the test split** (`149,684` train / `50,095` val / `49,972` test, `50` behavioral features `+service + 8` ratios). Flows repeat a lot in this dataset, so identical flows are kept in one part only (`128,745` distinct patterns): no test row has a copy in training. The threshold (`0.325` for Ensemble) is the lowest that flags at most 5% of benign validation flows.

| Algorithm | Thr (val) | ROC-AUC | Macro F1 | Attacks caught | Benign flagged | Unseen-attack AUC | 6-Class Macro F1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| **SoftVoting_Ensemble** *(served `v4`)* | `0.33` | `0.9933` | `0.9222` | `97.55%` | `7.8%` | `0.9756` | — |
| **LightGBM** *(6-class val leader)* | `0.25` | `0.9940` | `0.9213` | `97.51%` | `7.9%` | `0.9773` | `0.8448` |
| **XGBoost** *(LOAO co-leader)* | `0.22` | `0.9923` | `0.9215` | `97.51%` | `7.8%` | `0.9773` | `0.8396` |
| **CatBoost** | `0.20` | `0.9917` | `0.9190` | `97.39%` | `7.8%` | `0.9741` | `0.8233` |
| **MLP_NeuralNet** *(LOAO Macro F1 `0.8811`)* | `0.65` | `0.9914` | `0.9102` | `96.89%` | `7.4%` | `0.9543` | — |
| **ExtraTrees** | `0.25` | `0.9919` | `0.9121` | `97.09%` | `8.1%` | `0.9684` | — |
| **LogisticRegression** | `0.40` | `0.9884` | `0.8890` | `95.83%` | `7.8%` | `0.9531` | — |

- **Precision depends on how common attacks are.** The test set is 90% attacks. With `v4`, expected precision is `0.93` when 50% of traffic is attacks, `0.58` at 10%, and `0.11` at 1%.
- **Label ceiling:** `61,207` of `249,751` sampled rows have exactly the same features as a row of another class, so no model can separate them (`bruteforce` F1 is `0.485`). *(Note: `ns-3.41` closed-loop coupled run and academic rigor/DeLong/XAI audit in `5G_ACADEMIC_RIGOR.md` were measured on `v3`.)*
- **Strict Short-Horizon RF Forecasting (`+10s/+30s/+60s`, exact `Δt == h`, `43,695` 1s rows / `81` segments):** Under the primary **strict chronological day split**, `mean5` wins **14/15** and `xgb_residual` wins **1/15** (`60s sinr: 1.935 vs 1.943`) because real **53-day channel drift** shifts even **Benign-only** days `7/7 (100%)` (`SINR 23.5 → 11.5 dB`, `Benign SINR KS = 1.000`, `RSRP KS = 0.981`). Under the secondary shuffled `seg_id` split, `xgb_residual`/`xgboost` win **8/15** vs `mean5` **7/15**.
- **Drift and retraining over 53 days ([5G_DRIFT_ADAPTATION.md](evaluation/results/5G_DRIFT_ADAPTATION.md), `+30s` radio forecast):** drift fired on all 7 later days, so the drift trigger retrained as often as the periodic policy (8 fits) and gave no saving. Retraining nearly halves the error of a raw model that is never updated (`sinr` `6.30 → 3.42`), but periodic retraining is better (`3.22`) and the plain mean of the last 5 seconds is best (`1.41`). No benefit from the drift trigger is proven.
- **Retraining when the error rises ([5G_ERROR_TRIGGER.md](evaluation/results/5G_ERROR_TRIGGER.md)):** better than never retraining on 3 of 3 KPIs, not better than periodic retraining with a similar number of trainings, and the mean of the last 5 seconds beats every policy.
- **5G Flow IDS `v4 @champion` (`50` feats: `+service + 8 ratios`):** Promoted live via MLflow Champion/Challenger gate (`serves_champion: True`, `load_errors: {}`). Test: **`ROC-AUC 0.9933`, `Macro F1 0.9222`, `Benign F1 0.8611`, `Recall 97.55%`, `LOAO AUC 0.9756`**, 6-class `LightGBM 0.8448`.
- **Live `error_trigger` Monitoring:** `POST /api/5g/mlops/error-trigger-check` runs automatically every `300s` inside `mlops_pipeline/retraining_trigger.py` (Prometheus: `oran_5g_live_error_rate`, `oran_5g_live_macro_f1`, `oran_5g_error_trigger_fired`), queuing gated challenger retrains in `oran5g_retrain_queue` (backed by [5G_FLOW_ADAPTIVE_RETRAINING.md](evaluation/results/5G_FLOW_ADAPTIVE_RETRAINING.md): **`0.8811`** vs `static 0.6102`).
- **5, 10 and 15 minutes ahead (`v4` + `Per-UE` — [5G_MINUTES_V4.md](evaluation/results/5G_MINUTES_V4.md)):** served live via `GET /api/5g/forecast?minutes=5|10|15&ue_id=<id>` across all `9` UEs in `Lower_Layer_Data.db`. `EWMA`, `median_60s`, `median_300s`, and `mean_60s` (selected strictly on all val days `<= 2025-06-25`, zero test peeking) win **`14 / 15`** cases (`+15m ulBler` falls back honestly to `last_value`).
- **Non-leaky feature ablation ([5G_FEATURE_ABLATION.md](evaluation/results/5G_FEATURE_ABLATION.md)):** adding Zeek `service` + 8 flow ratios (`50` feats, zero IPs/ports/UIDs) lifts LightGBM `Bin Macro F1: 0.8927 → 0.9223`, cuts **`FPR: 6.93% → 4.45%`**, and lifts `6-Class: 0.8413 → 0.8518` (`Benign F1: 0.8663 → 0.8843`). Collisions stay `24.44%` even with TCP `history`.
- **Automated walkthrough video:** `1080p` silent H.264 MP4 generated from live UI captures & verified evaluation JSONs: [docs/demo_walkthrough.mp4](docs/demo_walkthrough.mp4) (`53.4s`).
- **Live check on 600 test flows (100 per class):** 78 of 100 benign flows judged benign, 15 sent for review, 7 called attacks. Attack flows judged benign: 8 of 500.
- **MLOps lifecycle, monitoring & streaming:** training writes a candidate folder; `evaluation/oran5g_mlops.py promote` registers it in MLflow and installs it only if the gate approves. `v4` replaced `v3` on the same validation rows (`0.9300` vs `0.9253`; `v3` had previously replaced `v2`: benign flagged `14.2% → 4.9%`). At start the API checks that the files it serves are the `@champion`. The `oran-5g-replay` worker streams test flows through Kafka → SQLite → Prometheus → UI, and keeps trying a flow until the API accepts it. `mlops_pipeline/retraining_trigger.py` calls both `auto-drift-check` and `error-trigger-check` every `300s` on streamed flows (`oran_5g_drift_share`, `oran_5g_live_error_rate`, `oran_5g_live_macro_f1`, `oran_5g_error_trigger_fired` + Grafana `5g_security_mlops_board.json`), staging gated retries in `oran5g_retrain_queue`.

---

## Backups, Tests & Demo Script

```bash
# Back up models, MLflow, accounts, incident log, telemetry and Grafana (stack running)
python scripts/backup.py backup
# Restore the newest backup into throw-away volumes and compare it with the original
python scripts/backup.py drill

# Tests (256 passed)
pip install -r tests/requirements.txt
python -m pytest tests -q

# Offline evaluations, academic rigor & demo video (docs/demo_walkthrough.mp4)
pip install -r evaluation/requirements.txt
python evaluation/train_5g_model.py             # trains 5G v4 candidate (50 feats)
python evaluation/eval_5g_minutes_v4_online.py  # +5/+10/+15m v4 (14/15 + Per-UE)
python evaluation/eval_5g_flow_adaptive_retraining.py
python evaluation/eval_5g_feature_ablation.py
python evaluation/eval_5g_academic_rigor.py
python scripts/build_demo_video.py              # rebuilds 1080p silent MP4 walkthrough

# Independent 5G NR & discrete-event validation containers
python evaluation/ns3_validation/run_mid_sim_eval.py
python evaluation/5g_lena_validation/run_5g_lena_eval.py
python evaluation/srsran_open5gs_zmq/run_srsran_stack.py

# Offline scientific evaluation
python evaluation/evaluate.py --max-cells 2000
python evaluation/forecast_eval.py
python evaluation/retraining_eval.py
python evaluation/split_eval.py
python evaluation/early_warning_train.py        # trains and evaluates the in-app early warning
python evaluation/remediation_eval.py           # every fault against every action, simulated RAN

# Live stack verification & defense demo
python evaluation/e2e_lifecycle.py
python evaluation/ws_load.py
python evaluation/throughput.py                 # readings per second, Kafka to API
python evaluation/selfheal_eval.py
python evaluation/demo.py
python evaluation/recovery.py
python evaluation/outage_test.py --minutes 10   # stops InfluxDB and the API together
python evaluation/acceptance.py                 # clean restart, then demo + lifecycle + recovery
```

Defense video recording guide: [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md).

---

## Project Structure

```text
oran-5g-digitaltwin-mlops/
├── .github/workflows/ci.yml        # GitHub Actions CI (tests, UI build, compose build)
├── docker-compose.yaml             # Core 13-service stack (incl. Prometheus)
├── docker-compose.oran5g.yaml      # Real 5G O-RAN Kafka replay (14th container)
├── docker-compose.code.yaml        # Optional: current code in existing images, no build
├── docker-compose.postgres.yaml    # Optional PostgreSQL 16 backend for MLflow
├── docker-compose.cadvisor.yaml    # Optional Linux-only cAdvisor override
├── docker-compose.cloud.yaml       # Optional HTTPS + login overlay
├── deploy/azure/                   # Azure VM deployment scripts
├── docs/                           # EVIDENCE, KNOWN_ISSUES, SIGN_OFF_SHEET, DEMO_SCRIPT, demo_walkthrough.mp4
├── digital_twin/                   # LTE & 5G replay, simulated RAN, escalation policy, live connector
├── data_pipeline/                  # Kafka consumer (pause/resume backpressure) & InfluxDB writer
├── mlops_pipeline/                 # AutoML (XGB/LGBM/CatBoost), drift/error triggers, gate, notifier
├── fastapi_app/                    # Inference (v4 5G + v150 LTE), XAI, RCA, Gemini Copilot, Security xApp, /metrics
├── monitoring/
│   ├── prometheus/prometheus.yml   # Scrapes fastapi-app:8000/metrics (behind admin auth)
│   └── grafana/                    # LTE + 5G Security & MLOps boards, datasources, alerts.yml
├── incoming/                       # Drop CSV exports here for the live connector
├── scripts/                        # backup.py, build_demo_video.py
├── evaluation/                     # requirements.txt, 5G v4/rigor/ablation/forecast scripts
│   ├── ns3_validation/             # ns-3.41 deterministic, stochastic & mid-sim TBF suite
│   ├── 5g_lena_validation/         # 5G-LENA v3.1 (ns-3.42, Band n78, 10 seeds)
│   ├── srsran_open5gs_zmq/         # srsRAN Project gNB + Open5GS 5GC + srsUE (ZeroMQ)
│   └── results/                    # Verified Markdown + JSON reports
├── tests/                          # 256 automated unit & integration tests
└── ui/                             # React + Vite dashboard (5G O-RAN Lab, dual Model Arena, /ops)
```

---

## Troubleshooting

Known issues and why they are accepted: [docs/KNOWN_ISSUES.md](docs/KNOWN_ISSUES.md).

```bash
docker compose logs -f
docker compose restart fastapi-app
docker compose down        # stop stack (keep volumes)
docker compose down -v     # stop and wipe all volumes
```

- **No data in Grafana:** wait ~30s and check `docker compose logs data-pipeline`.
- **FastAPI `503` on reload / no model yet:** check `docker compose logs mlops-pipeline`.
- **Single-node Kafka note:** dev broker runs with replication factor `1`; production HA requires ≥3 brokers + ZooKeeper/KRaft quorum.

---

## Future Work

- Validate closed-loop & Security xApp mitigation on **physical SDR / commercial gNB** hardware (software 5G NR is already validated via `5G-LENA v3.1` and `srsRAN Project + Open5GS + srsUE` over ZeroMQ).
- Add **ESLint** and component/unit tests (`vitest`) inside `ui/package.json`.
- Connect an automated challenger training worker to consume staged jobs from `oran5g_retrain_queue` (currently queued safely behind the Champion/Challenger gate).
- Collect commercial **5G NR** telemetry with verified hardware trouble tickets to replace LTE threshold labels and synthetic RF KPIs.
- Push this local Git repo to a private GitHub repository to activate `.github/workflows/ci.yml` automatically on every push.

---

## License

For educational and research purposes.
