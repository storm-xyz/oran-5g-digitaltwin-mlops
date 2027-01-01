# 5G O-RAN Short-Horizon Forecasting & 53-Day Real RF Drift

Generated 2026-12-30T19:49:38.588814+00:00 by `evaluation/eval_5g_horizon_and_drift.py`.
- Source: `Lower_Layer_Data.db` (45,244 raw rows → 43,695 1-second rows across **81 contiguous UE segments**, gap > 5s breaks session).
- Horizon matching: **STRICT `sec(t+h) - sec(t) == h`** (zero ±1s slack).

## 1A. Primary: Strict Chronological Day Split (Train Earlier Days → Test Unseen Future Days, MAE)
| Horizon | KPI | n_test | persistence | mean5 | ridge_res | xgb_res | xgb_raw | best (MAE) |
|---|---|---|---|---|---|---|---|---|
| 10s | sinr | 18,176 | 1.394 | 1.337 | 1.764 | 1.463 | 2.071 | **mean5** |
| 10s | rsrp | 18,176 | 1.208 | 1.202 | 1.910 | 1.488 | 2.497 | **mean5** |
| 10s | dlBler | 18,176 | 0.053 | 0.044 | 0.098 | 0.047 | 0.251 | **mean5** |
| 10s | ulBler | 18,176 | 0.051 | 0.043 | 0.102 | 0.112 | 0.298 | **mean5** |
| 10s | dlMcs | 18,176 | 1.793 | 1.595 | 6.551 | 2.118 | 2.630 | **mean5** |
| 30s | sinr | 17,456 | 1.786 | 1.704 | 2.514 | 2.030 | 1.985 | **mean5** |
| 30s | rsrp | 17,456 | 1.628 | 1.568 | 1.765 | 2.028 | 2.618 | **mean5** |
| 30s | dlBler | 17,456 | 0.056 | 0.047 | 0.114 | 0.054 | 0.264 | **mean5** |
| 30s | ulBler | 17,456 | 0.055 | 0.048 | 0.138 | 0.103 | 0.308 | **mean5** |
| 30s | dlMcs | 17,456 | 1.987 | 1.788 | 6.612 | 2.360 | 3.239 | **mean5** |
| 60s | sinr | 16,376 | 2.030 | 1.943 | 5.008 | 1.935 | 2.764 | **xgb_residual** |
| 60s | rsrp | 16,376 | 1.808 | 1.746 | 2.564 | 2.092 | 2.638 | **mean5** |
| 60s | dlBler | 16,376 | 0.060 | 0.052 | 0.119 | 0.059 | 0.290 | **mean5** |
| 60s | ulBler | 16,376 | 0.059 | 0.052 | 0.190 | 0.136 | 0.304 | **mean5** |
| 60s | dlMcs | 16,376 | 2.122 | 1.950 | 6.900 | 2.634 | 3.891 | **mean5** |

Winner counts (MAE): `mean5`=14, `xgb_residual`=1

## 1B. Secondary: Shuffled `seg_id` Group Split (Comparison Only, MAE)
| Horizon | KPI | n_test | persistence | mean5 | ridge_res | xgb_res | xgb_raw | best (MAE) |
|---|---|---|---|---|---|---|---|---|
| 10s | sinr | 11,138 | 1.474 | 1.408 | 1.400 | 1.386 | 1.439 | **xgb_residual** |
| 10s | rsrp | 11,138 | 1.224 | 1.216 | 1.276 | 1.235 | 1.293 | **mean5** |
| 10s | dlBler | 11,138 | 0.055 | 0.046 | 0.046 | 0.046 | 0.048 | **xgb_residual** |
| 10s | ulBler | 11,138 | 0.061 | 0.051 | 0.051 | 0.051 | 0.053 | **xgb_residual** |
| 10s | dlMcs | 11,138 | 2.638 | 2.384 | 2.389 | 2.322 | 2.311 | **xgboost** |
| 30s | sinr | 9,892 | 1.618 | 1.556 | 1.643 | 1.598 | 1.772 | **mean5** |
| 30s | rsrp | 9,892 | 1.275 | 1.228 | 1.399 | 1.264 | 1.375 | **mean5** |
| 30s | dlBler | 9,892 | 0.048 | 0.041 | 0.041 | 0.041 | 0.042 | **mean5** |
| 30s | ulBler | 9,892 | 0.048 | 0.042 | 0.042 | 0.041 | 0.041 | **xgboost** |
| 30s | dlMcs | 9,892 | 2.561 | 2.355 | 2.340 | 2.290 | 2.299 | **xgb_residual** |
| 60s | sinr | 14,981 | 1.682 | 1.613 | 1.727 | 1.657 | 2.545 | **mean5** |
| 60s | rsrp | 14,981 | 1.563 | 1.526 | 1.657 | 1.478 | 1.779 | **xgb_residual** |
| 60s | dlBler | 14,981 | 0.034 | 0.030 | 0.033 | 0.033 | 0.035 | **mean5** |
| 60s | ulBler | 14,981 | 0.044 | 0.039 | 0.039 | 0.038 | 0.038 | **xgb_residual** |
| 60s | dlMcs | 14,981 | 2.356 | 2.219 | 2.368 | 2.316 | 2.572 | **mean5** |

Winner counts (MAE): `mean5`=7, `xgb_residual`=6, `xgboost`=2

## 2. Real 53-Day RF Drift vs `2025-05-09` Benign Baseline (1,791 rows)
| Day | Rows | Benign Rows | Dominant Mix | Drifted (All) | Drifted (Benign-only) | Benign SINR KS | Benign RSRP KS | Med RSRP | Med SINR | Med dlBler |
|---|---|---|---|---|---|---|---|---|---|---|
| 2025-05-09 | 1,791 | 1,791 | Benign:1791 | 0/7 (0%) | 0/7 | — | — | -93 | 23.5 | 0.000 |
| 2025-05-12 | 2,218 | 2,218 | Benign:2218 | 3/7 (43%) | 3/7 | 0.051 | 0.404 | -94 | 23.5 | 0.000 |
| 2025-05-13 | 3,397 | 3,397 | Benign:3397 | 6/7 (86%) | 6/7 | 0.191 | 0.387 | -92 | 23.5 | 0.000 |
| 2025-05-15 | 901 | 901 | Benign:901 | 7/7 (100%) | 7/7 | 1.000 | 0.981 | -98 | 11.5 | 0.000 |
| 2025-06-25 | 8,445 | 0 | Probe:8445 | 7/7 (100%) | — | — | — | -100 | 19.0 | 0.000 |
| 2025-06-27 | 6,145 | 0 | DoS:3088, BruteForce:3057 | 6/7 (86%) | — | — | — | -100 | 21.0 | 0.059 |
| 2025-06-30 | 3,273 | 0 | Web Attacks:3273 | 7/7 (100%) | — | — | — | -102 | 7.0 | 0.071 |
| 2025-07-01 | 19,074 | 2,357 | DDoS:15084, Benign:2357 | 7/7 (100%) | 7/7 | 0.816 | 0.797 | -102 | 14.5 | 0.102 |
