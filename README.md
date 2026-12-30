<div dir="rtl">

# 🏗️ O-RAN 5G Digital Twin — MLOps Platform

**منصة توأم رقمي متكاملة لشبكة 5G مع خط أنابيب MLOps ذاتي التشغيل**

</div>

<p align="center">
  <strong>Real-time 5G Network Simulation • Anomaly Detection • Automated Retraining</strong>
</p>

<p align="center">
  <a href="https://github.com/storm-xyz/oran-5g-digitaltwin-mlops/actions/workflows/ci.yml">
    <img src="https://github.com/storm-xyz/oran-5g-digitaltwin-mlops/actions/workflows/ci.yml/badge.svg" alt="MLOps CI" />
  </a>
  &nbsp;
  <a href="https://github.com/storm-xyz/oran-5g-digitaltwin-mlops/releases/download/v1.0.0/oran_5g_demo_1min_2x.mp4">
    <img src="https://img.shields.io/badge/%F0%9F%8E%AC_Watch_Full--HD_1080p_Demo-60s_2x_MP4-0F766E?style=flat" alt="Watch Full-HD 1080p Demo (MP4)" />
  </a>
</p>

<p align="center">
  <a href="https://github.com/storm-xyz/oran-5g-digitaltwin-mlops/releases/download/v1.0.0/oran_5g_demo_1min_2x.mp4">
    <img src="https://github.com/storm-xyz/oran-5g-digitaltwin-mlops/releases/download/v1.0.0/oran_5g_showcase.gif" alt="O-RAN 5G Digital Twin & Autonomous MLOps Live 2x Showcase" width="100%" />
  </a>
  <br />
  <sub><em>⚡ Live 2x end-to-end platform run (11 Docker containers → React Cockpit → Chaos Injection → SHAP/RCA → Closed-Loop RIC Self-Healing → AutoML &amp; MLflow → Grafana NOC). Click the preview above to play/download the Full-HD 1080p MP4.</em></sub>
</p>

---

## 📋 Overview

> **What the data is.** `Dataset_Clean_ML.csv` holds **hourly LTE (4G)** cell counters, not 5G NR. PRB, CQI, RSRP, RSRQ, SINR, latency, packet loss and UE count are **synthesised**, and the anomaly label is a **threshold rule**, not verified ground truth. Accuracy figures shown in the UI and MLflow measure agreement with that rule. What has and has not been proven is in [docs/EVIDENCE.md](docs/EVIDENCE.md).

This platform provides a **complete, containerized MLOps pipeline** for an O-RAN digital twin architecture. It replays real hourly LTE cell counters alongside correlated synthetic RF telemetry, streams them through Kafka with backpressure-safe persistence to InfluxDB, trains `XGBoost` / `LightGBM` / `CatBoost` models using a strict **4-way chronological split** (zero test reuse), monitors data drift via Evidently AI, and executes a **decision-making closed-loop RIC simulation**.

### 🔬 Scientific Scope & Claim Boundaries

| Dimension | Verified Engineering / Empirical Scope | Explicit Boundary (Not Claimed) |
|---|---|---|
| **Dataset & RAT** | `1,959,516` real hourly **LTE (4G)** OSS records across `20,250` cells (~4.4 days) used as a RAN telemetry proxy; `12` measured counters | Not native 5G NR `gNB` telemetry; `9` RF/transport columns (`PRB`, `SINR`, `RSRP`, `CQI`, `latency`, `packet_loss`, `UEs`) are **synthesized** |
| **Detection & Early Warning** | `~99%` serving F1 measures **threshold-rule agreement** (`T0`). On real KPIs only ([REPORT.md](evaluation/results/REPORT.md)), XGBoost shows modest, statistically significant **temporal early-warning** gains on seen cells at **`+3h` (`+0.0243` F1, 95% CI `[+0.0148, +0.0341]`)** and **`+6h` (`+0.0327` F1, 95% CI `[+0.0196, +0.0471]`)** | No confirmed gain at `+1h` (`+0.0036`, CI crosses 0). On **unseen cells**, `+3h` (`-0.0039`) and `+6h` (`+0.0289`) 95% CIs include zero — **cross-cell generalization and independent ground-truth fault discovery are not claimed** |
| **Train / Gate / Final Test Split** | Strict **4-way chronological split** (`60% Train / 15% Val / 15% Promotion Gate Holdout / 10% Untouched Final Scientific Test`) in `train.py` & temporal/cell-aware splitting in `upload_service.py` ([SPLIT_INTEGRITY.md](evaluation/results/SPLIT_INTEGRITY.md)) | Final Scientific Test slice is never reused for candidate selection or Champion/Challenger promotion |
| **Adaptive Retraining** | Drift-triggered policy governs compute (`1` training vs `6` periodic on 4-day natural data) and recovers F1 under simulated concept shift ([RETRAINING_SENSITIVITY.md](evaluation/results/RETRAINING_SENSITIVITY.md)) | Does **not** improve F1 over Static on the 4-day stationary dataset (`0.7075` vs `0.7075`) or under pure covariate shift (`0.6856` vs `0.6899`); multi-month data is needed for field drift proof |
| **Forecasting Objective** | Officially scoped to **Hourly Next-Reading KPI Forecasting** (`+1` hourly step via 6-reading mean `mean6`, evaluated offline at `+1h/+2h/+3h` in [FORECAST.md](evaluation/results/FORECAST.md)) | `5/10/15-minute` forecasting is **not** claimed or validated on hourly data |
| **Self-Healing RIC** | **Decision-Making & Policy Dispatch Simulation** (`100/100` fault detection, `97/100` first-choice RCA-to-xApp match, `0/600` false alarms) | Assumes nominal recovery after action; physical radio control efficacy requires `ns-3` / `srsRAN` / `OAI` |
| **Cloud Deployment** | **Cloud-Ready / Cloud-Deployable Configuration** (`docker-compose.cloud.yaml` + Caddy HTTPS + `deploy/azure/setup-vm.sh`, validated in GitHub Actions CI) | Not currently running on a live public cloud VM |

### Architecture & O-RAN Alliance Mapping

```mermaid
flowchart LR
    subgraph RAN["E2 Nodes (Radio Access Proxy)"]
        DT["digital-twin (LTE/5G Replay & Fault Injector)"]
    end

    subgraph SMO["SMO & Non-RT RIC (Service Management & Orchestration)"]
        KF["Kafka + data-pipeline (O1 / KPM Collector)"]
        IDB["InfluxDB (PM Time-Series Lake)"]
        MLOPS["mlops-pipeline (rApp: Drift & AutoML Retraining)"]
        MLF["MLflow (Model Registry @champion)"]
        UI["React UI + Grafana + Copilot (NOC Portal)"]
    end

    subgraph NEART["Near-RT RIC (Simulated <1s Loop)"]
        API["fastapi-app (xApp: Inference + SHAP + RCA + Closed-Loop)"]
    end

    DT -->|"O1 / E2SM-KPM Stream"| KF
    KF --> IDB
    KF -->|"Live Telemetry"| API
    IDB --> MLOPS
    MLOPS -->|"Champion / Challenger Gate"| MLF
    MLF -->|"A1-ML Model Deployment (/reload)"| API
    API -->|"Simulated E2 Control (/api/ric/remediate)"| UI
    IDB --> UI
```

| Platform Service | O-RAN Alliance Equivalent | Role & Scope |
|---|---|---|
| `digital-twin` + `Dataset_Clean_ML.csv` | **E2-Nodes (eNB / gNB DU & CU Proxy)** | Streams 1.95M real hourly LTE cell records (20,250 cells) as a realistic RAN telemetry proxy alongside stateful fault injection |
| `kafka` + `data-pipeline` + `influxdb` | **O1 / E2SM-KPM Collector & SMO Data Lake** | Low-latency event transport and 30-day time-series storage |
| `mlops-pipeline` + `mlflow` | **SMO / Non-RT RIC AI/ML Workflow (rApp)** | Evidently drift detection, multi-model AutoML (`XGBoost`, `LightGBM`, `CatBoost`), and `@champion` / challenger promotion gate |
| `fastapi-app` | **Simulated Near-RT RIC Anomaly xApp** | Real-time 31-feature inference, SHAP explainability, RCA diagnosis, simulated closed-loop remediation, Prometheus `/metrics`, and Telegram/Webhook alerts |
| `ui` + `grafana` + `nginx` | **SMO Operator Portal & GenAI NOC Copilot** | Live React operator console, HITL approvals, Grafana boards, and Gemini / rule-based Telecom Copilot |

### Key Features

| Feature | Description |
|---------|-------------|
| 📂 **Real Telecom Dataset Proxy** | Real-time replay engine for `Dataset_Clean_ML.csv` (1.95M LTE cell telemetry records across 20,250 cells used as an operational RAN proxy) |
| 🔄 **Stateful RAN Simulator** | Correlated KPI generation with diurnal patterns and realistic physics-based correlations |
| ⚡ **Real-time Streaming** | Apache Kafka for low-latency data streaming between services |
| 📊 **Time-Series Storage** | InfluxDB 2.x with Flux query language for efficient KPI storage |
| 🤖 **Multi-Model AutoML & Gate** | `XGBoost`, `LightGBM`, and `CatBoost` trained chronologically behind an MLflow `@champion` / challenger promotion gate |
| 📉 **Drift Detection** | Evidently AI for statistical data drift monitoring |
| 🔁 **Auto-Retraining** | Closed-loop retraining triggered by detected drift with cooldown protection |
| 🌐 **REST & WebSocket API** | FastAPI with hot-reload model serving, SHAP root-cause explanations, and rollback |
| 📈 **Observability & Alerting** | Grafana 15+ panel KPI board, Prometheus `/metrics` endpoint, and optional Telegram / Webhook anomaly & lifecycle alerts |
| 🔄 **CI/CD Ready** | GitHub Actions pipeline (`.github/workflows/ci.yml`) running unit/parity/security tests and Docker Compose builds |
| 🚨 **Anomaly Injection** | Telecom rules (DCR, RRC SR, Cell Availability, HOSR) + 5 synthetic anomaly profiles |

---

## 🚀 Quick Start

### Prerequisites

- [Docker](https://docs.docker.com/get-docker/) (v20.10+)
- [Docker Compose](https://docs.docker.com/compose/install/) (v2.0+)
- **8 GB RAM** minimum (recommended: 16 GB)

### Launch

```bash
# Clone the repository
cd oran-5g-digitaltwin-mlops
# Create .env from .env.example and put Dataset_Clean_ML.csv in this folder

# Start all services
docker compose up --build -d

# Watch the logs
docker compose logs -f digital-twin
```

### Verify

```bash
# Check all containers are running
docker compose ps

# Test FastAPI health
curl http://localhost:8000/health

# Test prediction endpoint
curl -X POST http://localhost:8000/predict \
  -H "Content-Type: application/json" -H "X-API-Key: $API_KEY" \
  -d '{
    "cell_id": "cell_001",
    "prb_util_dl": 45.2,
    "prb_util_ul": 22.1,
    "cqi_avg": 12,
    "rsrp_avg": -82.5,
    "rsrq_avg": -8.3,
    "sinr_avg": 20.5,
    "connected_ues": 75,
    "dl_throughput_mbps": 185.4,
    "ul_throughput_mbps": 42.1,
    "latency_ms": 8.5,
    "packet_loss_rate": 0.02,
    "handover_success_rate": 99.5
  }'
```

---

## 🌐 Service URLs

| Service | URL | Credentials |
|---------|-----|-------------|
| **Web UI** | [http://localhost](http://localhost) | API key from `.env` for actions |
| **Grafana Dashboard** | [http://localhost:3001](http://localhost:3001) | `GRAFANA_ADMIN_USER` / `GRAFANA_ADMIN_PASSWORD` from `.env` |
| **MLflow UI** | [http://localhost:5000](http://localhost:5000) | — |
| **FastAPI Docs** | [http://localhost:8000/docs](http://localhost:8000/docs) | — |
| **Prometheus Metrics** | [http://localhost:8000/metrics](http://localhost:8000/metrics) | — |
| **InfluxDB UI** | [http://localhost:8086](http://localhost:8086) | admin / <INFLUXDB_PASSWORD> |
| **Kafka** | localhost:9092 | — |

---

Ports listen on `127.0.0.1` only. Set `BIND_ADDR` in `.env` to change that.

### Cloud (Azure)

`docker-compose.cloud.yaml` adds HTTPS and a login in front of the same stack. Steps: [deploy/azure/README.md](deploy/azure/README.md).

---

## 📁 Project Structure

```
oran-5g-digitaltwin-mlops/
├── docker-compose.yaml             # Orchestrates all 11 services (bound to 127.0.0.1)
├── docker-compose.cloud.yaml       # Optional Azure/Caddy HTTPS + login overlay
├── .env                            # Environment variables & secrets (rotate before sharing)
├── CREDENTIALS.md                  # Local service credentials reference
├── README.md                       # This file
├── docs/
│   └── EVIDENCE.md                 # Authoritative verification & gap matrix
├── deploy/
│   ├── azure/                      # Azure VM setup & Caddyfile
│   └── tunnel/                     # Quick tunnel helper scripts
├── evaluation/                     # Reproducible offline & live validation scripts
│   └── results/                    # JSON/MD evidence outputs (incl. live logs)
├── tests/                          # Unit & parity tests (28 checks)
├── ui/                             # React 18 + Vite dashboard (served via nginx)
├── nginx/                          # Edge reverse proxy (port 80)
│
├── seed_data/                      # Sample data for reference
│   ├── elasticmon_sample.csv       # ElasticMon 5G metrics (PRB, CQI, RSRP)
│   └── tractor_kpm_sample.csv     # O-RAN TRACTOR KPM data
│
├── digital_twin/                   # 5G Network Simulator
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── config.py                   # Simulation parameters
│   ├── twin_engine.py             # Stateful KPI generator
│   ├── anomaly_injector.py        # Fault injection engine
│   └── kafka_producer.py          # Kafka message producer
│
├── data_pipeline/                  # Stream Processing
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── kafka_consumer.py          # Kafka message consumer
│   └── influx_writer.py           # InfluxDB batch writer
│
├── mlops_pipeline/                 # ML Operations
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── utils/
│   │   ├── influx_loader.py       # Historical data loader
│   │   └── feature_engineering.py # Feature extraction
│   ├── train.py                   # Model training & MLflow logging
│   ├── drift_detector.py          # Evidently drift detection
│   └── retraining_trigger.py      # Automated retraining loop
│
├── fastapi_app/                    # Inference API
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── main.py                    # FastAPI endpoints
│   ├── model_loader.py            # MLflow model loader
│   └── schemas.py                 # Pydantic data models
│
└── monitoring/                     # Grafana Dashboards
    └── grafana/
        ├── provisioning/
        │   ├── datasources/
        │   │   └── influxdb.yml   # InfluxDB Flux datasource
        │   └── dashboards/
        │       └── dashboards.yml # Dashboard provisioner
        └── dashboards_json/
            └── 5g_telemetry_board.json  # Interactive KPI dashboard
```

---

## 📊 Simulated 5G KPIs

<div dir="rtl">

| المقياس | الوصف | النطاق الطبيعي | الوحدة |
|---------|-------|----------------|--------|
| PRB Utilization DL/UL | استخدام كتل الموارد الفيزيائية | 20-60% | % |
| CQI | مؤشر جودة القناة | 10-15 | فهرس |
| RSRP | قدرة الإشارة المرجعية المستقبلة | -80 إلى -95 | dBm |
| RSRQ | جودة الإشارة المرجعية المستقبلة | -10 إلى -3 | dB |
| SINR | نسبة الإشارة إلى التداخل والضوضاء | 13-25 | dB |
| Throughput DL/UL | معدل نقل البيانات | 50-300 | Mbps |
| Latency | زمن الوصول | 5-20 | ms |
| Packet Loss | معدل فقدان الحزم | 0-0.5 | % |
| Connected UEs | الأجهزة المتصلة | 20-150 | عدد |
| Handover Success | معدل نجاح التسليم | 98.5-99.9 | % |

</div>

---

## 🚨 Anomaly Types

The digital twin injects 5 realistic 5G anomaly patterns:

| Type | Impact | Duration |
|------|--------|----------|
| **CONGESTION** | PRB↑↑ Throughput↓↓ Latency↑↑ | 10-20 ticks |
| **INTERFERENCE** | SINR↓↓ CQI↓ RSRQ↓ | 8-15 ticks |
| **HANDOVER_STORM** | HO fails↑↑ Latency spikes | 5-12 ticks |
| **COVERAGE_HOLE** | RSRP↓↓ All quality metrics↓ | 10-15 ticks |
| **HARDWARE_DRIFT** | Gradual degradation of all KPIs | 15-30 ticks |

---

## ⚙️ Configuration

All settings are in `.env`:

| Variable | Default | Description |
|----------|---------|-------------|
| `PUBLISH_INTERVAL_SEC` | 2 | Data generation interval (seconds) |
| `NUM_CELLS` | 3 | Number of simulated cells |
| `ANOMALY_PROBABILITY` | 0.10 | Anomaly injection probability per tick |
| `DRIFT_CHECK_INTERVAL_SEC` | 300 | Drift detection interval (seconds) |
| `INFLUXDB_TOKEN` | <INFLUXDB_TOKEN> | InfluxDB admin token |
| `GRAFANA_PORT` | 3001 | Grafana UI port |
| `FASTAPI_PORT` | 8000 | FastAPI port |
| `TELEGRAM_BOT_TOKEN` | *(empty)* | Optional Telegram Bot token for anomaly & model promotion alerts |
| `TELEGRAM_CHAT_ID` | *(empty)* | Optional Telegram target chat ID |
| `ALERT_WEBHOOK_URL` | *(empty)* | Optional generic JSON POST webhook URL (Slack/Discord/custom) |
| `ALERT_COOLDOWN_SEC` | 120 | Per-cell / per-event alert cooldown in seconds |

---

## 🔌 API Reference

### `POST /predict` — Single Cell Prediction

```bash
curl -X POST http://localhost:8000/predict \
  -H "Content-Type: application/json" -H "X-API-Key: $API_KEY" \
  -d '{"cell_id":"cell_001","prb_util_dl":92,"prb_util_ul":55,"cqi_avg":4,"rsrp_avg":-110,"rsrq_avg":-17,"sinr_avg":2,"connected_ues":350,"dl_throughput_mbps":15,"ul_throughput_mbps":5,"latency_ms":85,"packet_loss_rate":3.5,"handover_success_rate":92}'
```

Response:
```json
{
  "cell_id": "cell_001",
  "is_anomaly": true,
  "anomaly_probability": 0.94,
  "model_version": "1",
  "timestamp": "2024-01-15T12:00:00Z"
}
```

### `GET /health` — Health Check

```bash
curl http://localhost:8000/health
```

### `POST /reload` — Reload Model

```bash
curl -X POST http://localhost:8000/reload -H "X-API-Key: $API_KEY"
```

### `POST /api/models/rollback/{version}` — Roll back the serving model

```bash
curl -X POST http://localhost:8000/api/models/rollback/21 -H "X-API-Key: $API_KEY"
```

### `GET /model/info` — Model Information

```bash
curl http://localhost:8000/model/info
```

### `GET /metrics` — Prometheus Service Metrics

```bash
curl http://localhost:8000/metrics
```

---

## ✅ Tests and evidence

```bash
pip install -r tests/requirements.txt
python -m pytest tests -q
# with the stack running:
python evaluation/e2e_lifecycle.py   # train -> gate -> reload -> rollback
python evaluation/ws_load.py         # WebSocket continuity under load
python evaluation/selfheal_eval.py   # closed loop on simulated faults
python evaluation/demo.py            # fault -> RCA -> remediation, upload, forecast, report
python evaluation/recovery.py        # stops/starts MLflow, InfluxDB and Kafka one at a time
python evaluation/routes_audit.py    # all GET routes, POST 401 auth checks, nginx headers & secret guard
# offline, needs only the CSV:
python evaluation/evaluate.py --max-cells 2000
python evaluation/timestamp_validation.py
python evaluation/forecast_eval.py
python evaluation/retraining_eval.py
python evaluation/retraining_sensitivity.py
```

---

## 🛠️ Troubleshooting

<div dir="rtl">

| المشكلة | الحل |
|---------|------|
| خدمة Kafka لا تبدأ | تأكد من أن Zookeeper يعمل: `docker compose logs zookeeper` |
| لا توجد بيانات في Grafana | انتظر 30 ثانية، ثم تحقق: `docker compose logs data-pipeline` |
| FastAPI يرجع 503 | النموذج لم يُدرب بعد، انتظر 5 دقائق أو شغّل: `docker compose logs mlops-pipeline` |
| InfluxDB لا يبدأ | تحقق من المنفذ 8086: `docker compose logs influxdb` |

</div>

### Useful Commands

```bash
# View all service logs
docker compose logs -f

# Restart a specific service
docker compose restart digital-twin

# Stop all services
docker compose down

# Stop and remove all data
docker compose down -v

# Rebuild a specific service
docker compose build --no-cache fastapi-app
```

---

## 📜 License

This project is for educational and research purposes.

---

<div dir="rtl">

**تم تطويره لمحاكاة وتحليل شبكات الجيل الخامس O-RAN باستخدام تقنيات MLOps الحديثة**

</div>
