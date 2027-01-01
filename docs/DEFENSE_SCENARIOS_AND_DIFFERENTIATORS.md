# Defense Guide: Problem Scenarios, Capacity & Parameters, Differentiators & Field Gap

**Purpose:** Single evidence-backed reference answering the three advisor defense questions directly — every number below is copied verbatim from `evaluation/results/*.json` (generated on `2026-12-28` through `2026-12-31`). Nothing is invented or rounded upward.

---

## 1. Complete Problem Scenarios Matrix (Training → Handling → Time-to-Resolve → Outcome)

| Track | Scenario / Problem | How Trained / Detected | Mitigation Action | Time-to-Resolve (Measured) | Outcome / Recovery | Extra Mechanism Added |
|---|---|---|---|---|---|---|
| **5G Flows (`v4 @champion`)** | **DDoS** (`420,282` flows; `9.32% REJ`, `50.77% RST*`, `22.81%` half-open) | Grouped-by-pattern `train=149,684` (`0` overlap w/ test `49,972`), 6-family benchmark + `SoftVoting_Ensemble` (`thr=0.325` from `val`), `LightGBM` 6-class | `Traffic-Guard-xApp`: `RATE_LIMIT_QUARANTINE` (`500 pps`, `300s` TTL) | Inference **`6.15 ms / 1k flows`** (`6.15 µs/flow`); `ns-3.41` dynamic steer **`~0.5 s`** (`68.33→19.42→7.42 ms`) | Binary test `ROC-AUC 0.9933`, `Macro F1 0.9222`; Multiclass `DDoS F1 0.8881`; `xApp` policy state **simulated** | `service` + ratios (`FPR 6.93%→4.45%`), `L1Norm` XAI (`TreeSHAP`+`Grad×Input`), live `error_trigger` |
| **5G Flows (`v4 @champion`)** | **DoS** (`632,507` flows; `24.87% S0`, `50.65% REJ`, `14.95% RST*`) | Same `v4` pipeline (`LOAO` Ensemble `AUC 0.9931`, `F1 0.9563`) | `Traffic-Guard-xApp`: `CONNECTION_CAP_DROP` (`syn_backlog_cap=128`, `180s` TTL) | Inference `6.15 µs/flow` | Multiclass `DoS F1 0.9150`; `xApp` policy **simulated** | Same-day `2025-07-01` RF check (`PUCCH 13.59` vs `PUSCH 12.60 dB`, `DL BLER 0.323`) |
| **5G Flows (`v4 @champion`)** | **Probe / Recon** (`183,293` flows; **`72.47% REJ`**, `23.71% S0`) | Same `v4` pipeline (`LOAO` Ensemble `AUC 0.9924`, `F1 0.9511`) | `Recon-Shield-xApp`: `WATCHLIST_THROTTLE` (`sampling=0.25`, `600s` TTL) | Inference `6.15 µs/flow` | Multiclass `Probe F1 0.9221` (up from `0.9159` → `0.9543` val w/ `+service`) | Explicit `cs_REJ` & `cs_S0` L4 blocked/unanswered signaling proxies |
| **5G Flows (`v4 @champion`)** | **BruteForce** (`28,566` flows; `82.55% SF`, `3.62% REJ`) | Same `v4` pipeline (`LOAO` Ensemble `F1 0.4375`; `MLP` recall `0.8781`!) | `Auth-Guard-xApp`: `AUTH_BACKOFF_LOCK` (`backoff=300s`, `max_failed=5`) | Inference `6.15 µs/flow` | **Honest weak class:** Multiclass `F1 0.4852` (looks like normal SSH `SF` traffic!) | `review_disagreement` → `HITL-Triage-xApp` (`HITL_ADVISORY_HOLD`) when binary ≠ multiclass |
| **5G Flows (`v4 @champion`)** | **Web Attacks** (`288,304` flows; `99.57% SF`, `0.00% REJ`) | Same `v4` pipeline (`LOAO` Ensemble `AUC 0.9689`, `F1 0.9493`) | `App-Filter-xApp`: `WAF_SLICE_ISOLATE` (`waf_mode=block_signature`, `600s` TTL) | Inference `6.15 µs/flow` | Multiclass **`Web F1 0.9911`** | Disagreement guard avoids blind auto-blocking on borderline benign flows |
| **5G-LENA v3.1 NR (5 seeds)** | **16-UE Signaling-Pressure Storm** (`15× 64 B` high-pps vs `1` benign UE) | Discrete-event NR `n78` (`3.5 GHz`, `20 MHz`, `µ=1`, `UMi_StreetCanyon`) | `TbfQueueDisc 1.5 Mbps` on PGW branch | Immediate queue-policy shaping (`simTime=1.5s`) | Delay **`8.955 → 6.640 ms`** (`-25.9%`, matches baseline `6.554 ms`); attacker **`14.908 → 1.496 Mbps`** (`-90.0%`); benign stays `1.762 Mbps` (air-interface sharing of 15 camped UEs remains!) | Honest disclosure: `TBF` caps packets at PGW, does **not** de-register camped UEs or expose commercial CCE counters |
| **5G-LENA v3.1 NR (5–10 seeds)** | **User-Plane Volumetric DDoS** (`50 Mbps`, `1200 B` flood) | Same NR `n78` (`5` seeds contention suite + `10` seeds main suite) | `TbfQueueDisc 1.5 Mbps` | Immediate queue-policy shaping | 5-seed: **`40.227 → 6.603 ms`** (`-83.6%`), loss **`3.578% → 0.0%`**, atk `41.75 → 1.745 Mbps`; 10-seed: **`65.83 → 6.72 ms`** (`-89.8%`), loss **`3.61% → 0.01%`** | Paired `ns-3.41` mid-sim dynamic steering proof (`68.33 → 19.42 → 7.42 ms`, `-89.1%` at `t=5.0s`) |
| **5G-LENA v3.1 NR (10 seeds)** | **Cell-Edge Degradation (`650 m` & `1600 m`)** | NR `n78` (`24 dBm → 30 dBm` Tx power boost) | Power boost (`+6 dB`) | Immediate per-scenario run | `650 m`: loss **`16.21% → 8.16%`**, delay **`227.18 → 92.41 ms`**; `1600 m` extreme edge: **`46.71%` loss / `576.67 ms`** (honest failure boundary!) | Shows physical limits where power boost alone cannot recover extreme-edge coverage |
| **srsRAN + Open5GS ZMQ** | **Real 5G NR SA Stack + Traffic Flood Cap** | Real `release_24_10` gNB + `srsUE 23_11` + Open5GS Core (`Band 3`, `10 MHz`, `15 kHz SCS`) | Linux `tc tbf 1.5mbit` on `ogstun` | Real-time OS shaping | NGAP/RRC attached (`10.45.0.2`); `iperf3` **`25.58 → 1.258 Mbps`** (`-95.1%`); ping `31.473 → 37.405 ms` (`0%` loss) | Debugged `prach_config_index=1`; extracted exact `PBCH/SIB1/Paging/PRACH/PDCCH/PUCCH/SRB/PDSCH/PUSCH/DRB` counts |
| **LTE Harness (`selfheal.json`, sim)** | **Congestion** (`20` episodes) | `v140` classifier (threshold-rule labels) + deterministic RCA | Load offload (`Stage-1` + `Stage-2` escalation) | Delay `0.0` readings; exposure **`13.1 → 1.0`** readings | `20/20` first & eventual; thr `8.04 → 40.10 Mbps`, lat `60.07 → 11.98 ms`; `remediation.json` (300/cell): `69.3% → 100%` | Shared `escalation_policy.py` (`Stage-2` re-measures after 3 readings) |
| **LTE Harness (`selfheal.json`, sim)** | **Interference** (`20` episodes) | Same `v140` + RCA | Power / frequency / ICIC (`Stage-1/2`) | Delay `0.0` readings; exposure **`13.7 → 1.0`** | `20/20` first & eventual; thr `11.99 → 39.93 Mbps`, SINR `-0.53 → 18.01 dB`; `remediation.json`: `84.0% → 100%` | `simulated: true` explicitly flagged in JSON and UI |
| **LTE Harness (`selfheal.json`, sim)** | **Handover Storm / Call Drop Wave** (`20` episodes) | Same `v140` + RCA (`DCR/HOSR`) | CIO / hysteresis tune | Delay `0.0` readings; exposure **`11.2 → 1.0`** | `20/20` first & eventual; HOSR `84.91% → 99.50%`, lat `36.01 → 12.02 ms`; `remediation.json`: `100%` | Tracks `attempt1_after` vs post-escalation `after` in UI |
| **LTE Harness (`selfheal.json`, sim)** | **Coverage Hole** (`20` episodes) | Same `v140` + RCA | Tilt + TX power boost (`Stage-1/2`) | Delay `0.0` readings; exposure **`15.05 → 1.3`** | `16/20` first / `20/20` eventual; `remediation.json` (300/cell): **`43.0% → 76.3%`** (`23.7%` unrecovered extreme!) | Honest non-100% result — severe holes stay `not_recovered` |
| **LTE Harness (`selfheal.json`, sim)** | **Hardware Drift** (`20` episodes) | Same `v140` + RCA | Escalated recovery action | Delay **`5.7` readings**; exposure **`11.9 → 6.7`** | `20/20` first & eventual; thr `29.36 → 39.96 Mbps` | Shows slower ramp-up detection vs sudden faults |

> **Overall `selfheal.json` (`100` episodes, `600` healthy readings):** `0` false alarms, `100/100` detected, mean detection delay **`1.14` readings**, `96/100` first-action correct, `100/100` eventual, outage exposure **`12.99 → 2.20` readings (`-83.1%`)** — *inside `ran_simulator.py` only, not a live radio tower.*

---

## 2. Capacity & Standard Telecom Parameters Matrix

### A. Radio & Core Parameters Tracked

| Domain | Parameter / Counter | Dataset / Stack Source | Measured Value / Range |
|---|---|---|---|
| **LTE Operator Dataset (`provenance.json`)** | `Dataset_Clean_ML.csv` (`2,434` eNodeBs, `20,250` cells, hourly `2025-06-01 → 2025-06-05`) | `1,959,516` rows (`334.6 MB`) | **10 real KPIs:** `KPI_RRC_SR`, `KPI_DCR`, `KPI_ERAB_SR`, `DL/UL Throughput`, `HOSR`, `Inter-Freq HO`, `Inter-RAT HO`, `Cell_Availability`, `CSFB_SR` (+ **9 explicitly labeled synthetic RF KPIs:** `PRB`, `CQI`, `RSRP`, `RSRQ`, `SINR`, `Connected UEs`, `Latency`, `Loss`) |
| **5G RF Layer (`Lower_Layer_Data.db`)** | `1` cell, `9` UEs, `1 s` granularity across `53` days (`2025-05-09 → 2025-07-01`) | `45,244` rows (controlled `2025-07-01`) | `Benign` (`2,357`): **`PUCCH 15.95 dB`**, **`PUSCH 16.42 dB`**, `DL BLER 0.2246`, `UL BLER 0.2737`, `CQI 14.57`, `100%` in-sync. `DDoS` (`15,084`): **`PUCCH 13.44 dB`**, **`PUSCH 12.86 dB`**, `DL BLER 0.3536`, `UL BLER 0.4263`, `CQI 14.32` |
| **5G Flow Layer (`Network_Dataset.csv`)** | Zeek L4 flows (`1.72M` rows, `0` IP/port/uid leakage) | `1,723,817` flows | `conn_state` (`SF / S0 / REJ / RST*`), `proto` (incl. `unknown_transport`), `service` (`http/dns/ssl/ftp/ssh/quic/ntp/dhcp/gtpv1`), byte/packet ratios |
| **5G-LENA v3.1 NR Config** | Band `n78` (`3.5 GHz`), `20 MHz`, `µ=1` (`30 kHz SCS`), `4×8` gNB / `2×4` UE MIMO | `60 + 25 = 85` multi-seed runs | Nominal `2 UEs` (`200 m`, `30 dBm`): `3.14–3.38 Mbps`, `6.55–6.86 ms`, `0–0.02%` loss. Stress: **`16 UEs`** (`15` signaling-storm UEs) |
| **srsRAN + Open5GS ZMQ Config** | Band `3` FDD, `10 MHz`, `15 kHz SCS`, `11.52 MSps` ZMQ | Real OSS 5G SA stack | Real `PBCH (1)`, `SIB1 (2/4)`, `Paging (2)`, `PRACH (6/7)`, `PDCCH (6,530 / 1,011,470)`, `PUCCH (5,172 / 8,816)`, `SRB0/SRB1`, `PDSCH/PUSCH/DRB` counts |

### B. Platform Capacity, Latency & Resilience (Measured, Not Estimated)

| Metric | Measured Result | Limit / Honest Boundary |
|---|---|---|
| **Ingestion Throughput (`throughput.json`)** | **`1,000 rows/s`** live Kafka batch path (`12,000/12,000`, `0` dropped); single HTTP `48.8 rows/s` | At **`1,500 rows/s`**: predicts `2,827`, drops `15,200` stale records (overload ceiling disclosed) |
| **5G Flow Inference Latency (`5g_model_arena.json`)** | `CatBoost 0.21 ms`, `LogReg 0.29`, `MLP 0.74`, `XGBoost 1.04`, `ExtraTrees 3.36`, `LightGBM 4.16`, **`Ensemble 6.15 ms / 1k flows` (`6.15 µs/flow`)** | Measured batch CPU inference; does not include network HTTP hop |
| **Long Outage Durability (`outage.json`)** | **`602 s` (`10.0 min`)** InfluxDB outage: `live 927/927` (`0` lost), `overload 12,000/12,000` (`0` lost), `1` pause / `1` resume, bounded at `5,000` pending | `4,000` stale forward predictions dropped in overload burst; telemetry itself intact |
| **WebSocket Fan-Out (`ws_load.json`)** | **`50` concurrent clients** for `60 s`: `50/50` stayed connected, `1,824` `/predict` (`0` failed), `1,862` msgs/client | Higher fan-out not benchmarked |
| **Fault-Isolation Recovery (`recovery.json`)** | Killing `MLflow`, `InfluxDB`, or `Kafka` individually keeps `/predict` serving `v150` **`20/20`**; reloads safely return `503`; auto-recover **`~10–20 s`** | Single host: if the whole PC fails, system stops until backup restored |
| **Zero-Downtime Model Lifecycle (`e2e_lifecycle.json`)** | `v154`/`v155` rejected by holdout gate; rollback `v150 → v149 → v150`; **`623/623`** `/predict` OK (`0` failed) | `incident` SQLite cap = `100,000` rows (`store.py`, `KEEP`) |
| **Backup Restore Drill (`restore_drill.json`)** | Restored in **`23 s`**, `sha256` verified (`151` MLflow versions, `607` runs, `6,742` events, `649` audit, `3` Grafana dashboards, `252,855` InfluxDB rows) | Local backup folder — user should copy offsite |
| **Live Security & Governance** | RBAC (`admin/engineer/viewer`), lockout `5` fails / `300 s`, MLflow & Prometheus behind nginx admin auth (`403` HTML for lower roles, ports `5000`/`9090` closed externally) | Single-machine deployment; no TLS/SSO enterprise IdP |

---

## 3. Unique Differentiators & Novelty in Training / Retraining

### Traditional / Typical Student Project vs This System

| Dimension | Typical Paper / Graduation Project | Our Platform |
|---|---|---|
| **Data Splitting** | Random row split on flow data → massive duplicate leakage | **Pattern-disjoint grouped split (`0` test-train overlap)** across `1.72M` flows; exposed **`29.52%` (`508,952`) label-collision rows** (`5g_academic_rigor.json`) |
| **Single Metric vs Rigor** | Reports `99%` accuracy at `90%` attack share | **4-way split** (`train / val_thr / promo_holdout / final_test`), 3 seeds, **DeLong + McNemar + Bootstrap CIs**, **prevalence-adjusted precision** (`99.2% @ 90%`, `61.2% @ 10%`, `12.6% @ 1%`) |
| **Explainability** | Single-model SHAP claiming to explain an ensemble | **Matched multi-family XAI (`TreeSHAP` + `MLP Grad×Input`, `L1Norm`)** verified by deletion/insertion faithfulness curves (`del 0.8333` / `ins 0.9575` vs random `0.8951` / `0.8913`) |
| **Silent Model Conflict** | Only displays binary flag, hides multiclass attack | **`review_disagreement` guard + `HITL-Triage-xApp`** (`bruteforce` conflicts escalate to engineer, never silently labeled green benign) |
| **Retraining Trigger** | Static model or blind periodic schedule | **Live `error_trigger` (`300 s` cycle)** — on 5G attack waves achieves **`0.8811` Macro F1 (`4` fits)** vs `static 0.6102`, `periodic_2 0.7417`, `ks_drift 0.7794` |
| **Validation Honesty** | Python toy formula claiming `"100% real 5G recovery"` | **4-layer evidence stack:** `ran_simulator.py` + `ns-3.41` dynamic steer (`10` seeds) + `5G-LENA v3.1` NR `n78` (`85` runs incl. 16-UE contention) + **`srsRAN + Open5GS` real 5G SA stack over ZeroMQ** |
| **Negative Results** | Hides any result where ML loses | **Reports every honest loss:** `mean_5s` beats RF XGBoost on `30s` drift; `bruteforce` F1 `0.4852`; `1600 m` extreme edge `46.7%` loss; `coverage_hole` `23.7%` unrecovered Stage-2; LTE retraining did not beat static on 4-day data |

### Key Training & Retraining Innovations (3 Bullet Talking Points)
1. **Leak-Free, Collision-Audited Benchmark:** Eliminated identical-pattern leakage (`0` test rows in training), audited `29.52%` conflicting identical feature tuples across `1,723,817` flows, and kept `val_thr`, `promo_holdout`, and `final_test` strictly disjoint so promotion gates cannot overfit the reported test score.
2. **Error-Triggered Adaptive MLOps (`error_trigger`):** Unlike blind periodic retraining or pure covariate KS drift (which can over-trigger on benign channel shifts across 53 days), `error_trigger` monitors live rolling F1 drops (`0.8811` in `4` fits vs `ks_drift 0.7794` in `4` fits and `static 0.6102`), feeds challengers through the MLflow `@champion` holdout gate, and supports zero-downtime rollback (`623/623` OK).
3. **Dual-Track 5G NR + LTE Architecture:** Fuses a fast flow-level anomaly detector (`6.15 µs/flow`, LOAO `AUC 0.9756`) with a 1-second RF forecasting & drift monitor (`14/15` wins vs `last_value` on `5G_MINUTES_V4`), validated simultaneously on discrete-event NR (`5G-LENA`) and real NGAP/RRC/NAS software (`srsRAN + Open5GS`).

---

## 4. Honest Pre-Deployment Field Gap

To move from this verified pre-deployment digital twin to a live commercial operator network, **five external inputs** are required (none can be fabricated in code):
1. **Commercial OSS PM Counters:** `MO` vs `MT` separated setup counters, `Paging` discard/miss rate, `PRACH` preamble collision probability, `PDCCH CCE` blocking %, and `MIB/SIB1` broadcast drop counts (see [`3GPP_CHANNEL_MAPPING.md`](3GPP_CHANNEL_MAPPING.md)).
2. **Confirmed Operator Trouble Tickets:** Human-verified fault root-cause labels replacing LTE threshold-rule labels (`DCR>0.05 | RRC_SR<99 | Avail<99 | HOSR<95`).
3. **Real Base-Station Attack/Benign Base Rates:** Field prevalence is typically `0.1%–1%` (not NetsLab's `90%`), requiring threshold retuning or multi-stage triage to avoid alert fatigue (`67.6` false alerts/1k at `1%`).
4. **Physical RF / SDR & Commercial gNB Execution:** `ZeroMQ` and `5G-LENA` verify protocols, scheduling, and queue shaping — real multipath, fading, interference, and hardware RF impairments require USRP SDRs or an operator lab RAN.
5. **High-Availability Cloud & Enterprise Security:** Multi-node deployment (eliminating single-host failure), TLS/SSO/IdP integration, and live `E2AP` closed-loop actuation with safety rollback policies.
