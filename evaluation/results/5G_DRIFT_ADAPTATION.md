# 5G O-RAN 53-Day Drift-Triggered Adaptation Walk-Forward

Generated 2026-12-30T20:04:27.212253+00:00 by `evaluation/eval_5g_drift_adaptation.py` (causal walk-forward, exact `Δt == +30s`).
- Trigger rule: **KS >= 0.15, p < 0.01 on >= 3/7 RF features vs active model reference**.

## Summary (Mean MAE across 7 unseen future recording days)
| KPI | mean5 (baseline) | Static (raw, 1 fit) | Periodic (raw) | Drift-Triggered (raw) | Static (res) | Periodic (res) | Drift-Triggered (res) | Retrains (S/P/D) |
|---|---|---|---|---|---|---|---|---|
| **sinr** | **1.4138** | 6.2963 | 3.2163 | 3.4152 | 1.4429 | 1.6610 | 1.6259 | 1 / 8 / 8 |
| **rsrp** | **1.2605** | 4.7895 | 2.1925 | 2.5996 | 1.3433 | 1.5692 | 1.6802 | 1 / 8 / 8 |
| **dlBler** | **0.0269** | 0.0664 | 0.0633 | 0.0633 | 0.0272 | 0.0292 | 0.0294 | 1 / 8 / 8 |

## Day-by-day Trigger Log (`sinr` +30s)
| Day | Rows | Drifted | Triggered? | mean5 | static_raw | periodic_raw | drift_raw (causal) |
|---|---|---|---|---|---|---|---|
| 2025-05-12 | 2,128 | 3/7 | YES | 0.214 | 0.293 | 0.293 | 0.293 |
| 2025-05-13 | 3,070 | 5/7 | YES | 0.375 | 0.873 | 0.887 | 0.873 |
| 2025-05-15 | 871 | 6/7 | YES | 1.714 | 10.749 | 8.978 | 9.808 |
| 2025-06-25 | 8,108 | 5/7 | YES | 2.025 | 5.090 | 2.204 | 3.802 |
| 2025-06-27 | 4,947 | 7/7 | YES | 1.232 | 2.253 | 2.711 | 1.587 |
| 2025-06-30 | 3,033 | 4/7 | YES | 2.632 | 15.587 | 5.119 | 5.054 |
| 2025-07-01 | 17,456 | 6/7 | YES | 1.704 | 9.229 | 2.322 | 2.489 |

## What this shows
- Drift fired on every one of the 7 days, so the drift trigger retrained exactly as often as the periodic policy (8 fits each) and saved nothing.
- Retraining cuts the error of the raw model that never retrains (46% on `sinr`), but the periodic policy is as good or better on every target, so this is a gain from retraining, not from the drift trigger.
- The plain `mean5` average (mean of the last 5 seconds) beats every trained model here. It is the forecaster to use at +30s.
