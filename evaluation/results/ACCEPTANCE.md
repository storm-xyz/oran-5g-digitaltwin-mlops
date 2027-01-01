# Final live acceptance run

- Run: 2026-12-30T22:07:27.312623+00:00 on local Docker Desktop, 5 minutes
- Code: git `c7ef27d` plus 140 uncommitted files; SHA-256 of the service code `e359182f5a70`
- Model served: v150 at the start, v150 at the end
- Result: **49/49 checks passed**

Remediation runs on a simulated RAN: no real RAN is attached. Its outcome is measured from the readings that follow the action.

## Clean restart

| Check | Result | Detail |
|---|---|---|
| clean restart: a model is served and live readings arrive | pass | v150 after 60s |
| clean restart: the 5G stream delivers new flows | pass | 1244 -> 1247 stored flows in 12s |

## Fault → detection → RCA → simulated remediation, upload, forecast

| Check | Result | Detail |
|---|---|---|
| interference: fault detected | pass |  |
| interference: root cause | pass | got interference |
| interference: event reached WebSocket | pass |  |
| interference: action runs on the simulated RAN and its outcome is measured | pass | remediated_successfully |
| congestion: fault detected | pass |  |
| congestion: root cause | pass | got congestion |
| congestion: event reached WebSocket | pass |  |
| congestion: action runs on the simulated RAN and its outcome is measured | pass | remediated_successfully |
| coverage_hole: fault detected | pass |  |
| coverage_hole: root cause | pass | got coverage_hole |
| coverage_hole: event reached WebSocket | pass |  |
| coverage_hole: action runs on the simulated RAN and its outcome is measured | pass | not_recovered |
| latency_storm: fault detected | pass |  |
| latency_storm: root cause | pass | got latency_storm |
| latency_storm: event reached WebSocket | pass |  |
| latency_storm: action runs on the simulated RAN and its outcome is measured | pass | remediated_successfully |
| call_drop_wave: fault detected | pass |  |
| call_drop_wave: root cause | pass | got call_drop_wave |
| call_drop_wave: event reached WebSocket | pass |  |
| call_drop_wave: action runs on the simulated RAN and its outcome is measured | pass | remediated_successfully |
| CSV upload trains in background | pass | Training complete (temporal split). Final test: Accuracy: 100.0%, F1: 100.0%, Pr |
| uploaded data is split by time, with a separate promotion holdout | pass | {"train": 561, "val": 153, "promotion": 153, "test": 153, "unseen_cells": 27} |
| custom-schema upload leaves the champion alone | pass | v150 |
| next hourly reading is forecast | pass | demo_call_drop_wave |
| incident report | pass |  |

## Retraining → gate → register → serving → rollback

| Check | Result | Detail |
|---|---|---|
| training registered a new version | pass | v154 |
| reload succeeds | pass | HTTP 200 |
| serving follows the gate decision | pass | gate=rejected_worse served=v150 expected=v150 |
| rollback succeeds | pass | v150 -> v149 |
| predictions use the rolled-back version | pass |  |
| rollback survives a reload (alias moved) | pass |  |
| rollback to a missing version is refused, serving unchanged | pass | HTTP 404 |
| rollback without API key is refused | pass | HTTP 401 |
| restore original champion | pass | v150 |
| next training can still score the serving champion | pass | gate=rejected_worse |
| serving follows the second gate decision | pass | v150 |
| no failed /predict during the whole cycle | pass | ok=623 failed=0 |

## Failure recovery: MLflow, InfluxDB, Kafka

| Check | Result | Detail |
|---|---|---|
| ingestion running before the test | pass |  |
| oran-mlflow down: /predict keeps serving v150 | pass | 20/20 |
| reload with MLflow down keeps the old model | pass | reload=503 |
| oran-mlflow back: telemetry is stored again | pass | after ~10s |
| oran-influxdb down: /predict keeps serving v150 | pass | 20/20 |
| oran-influxdb back: telemetry is stored again | pass | after ~10s |
| oran-kafka down: /predict keeps serving v150 | pass | 20/20 |
| oran-kafka back: telemetry is stored again | pass | after ~20s |
| reload works after MLflow returned | pass |  |
| after the MLflow, InfluxDB and Kafka outages: the 5G stream delivers new flows | pass | 1284 -> 1287 stored flows in 12s |
