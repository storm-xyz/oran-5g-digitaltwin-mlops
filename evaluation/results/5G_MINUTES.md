# Real 5G radio KPIs, 5 / 10 / 15 minutes ahead

Generated 2026-12-30T22:04:24.607864+00:00 by `evaluation/eval_5g_minutes.py`. An offline evaluation: the API does not serve it.

The method is chosen on 2025-06-25 and tested once on 2025-06-27, 2025-06-30, 2025-07-01. MAE, lower is better. Intervals are 95%, over 10-minute blocks.

| Ahead | KPI | Test rows (blocks) | Chosen | Its MAE | Last value | Difference [95% CI] | Better than last value |
|---|---|---|---|---|---|---|---|
| 5 min | sinr | 15,068 (71) | mean_300s | 2.312 | 2.806 | -0.494 [-0.728, -0.274] | yes |
| 5 min | rsrp | 15,068 (71) | mean_300s | 2.032 | 2.333 | -0.301 [-0.494, -0.109] | yes |
| 5 min | dlBler | 15,068 (71) | mean_300s | 0.079 | 0.080 | -0.001 [-0.010, +0.013] | not proven |
| 5 min | ulBler | 15,068 (71) | mean_300s | 0.083 | 0.084 | -0.001 [-0.011, +0.015] | not proven |
| 5 min | dlMcs | 15,068 (71) | mean_300s | 2.809 | 3.051 | -0.242 [-0.448, -0.004] | yes |
| 10 min | sinr | 10,120 (47) | mean_60s | 2.651 | 2.968 | -0.317 [-0.487, -0.151] | yes |
| 10 min | rsrp | 10,120 (47) | mean_300s | 2.197 | 2.486 | -0.289 [-0.486, -0.089] | yes |
| 10 min | dlBler | 10,120 (47) | train_median | 0.289 | 0.115 | +0.173 [+0.086, +0.277] | not proven |
| 10 min | ulBler | 10,120 (47) | xgboost | 0.124 | 0.119 | +0.004 [-0.006, +0.019] | not proven |
| 10 min | dlMcs | 10,120 (47) | mean_300s | 3.329 | 3.639 | -0.309 [-0.551, -0.030] | yes |
| 15 min | sinr | 10,898 (47) | mean_300s | 2.623 | 3.055 | -0.432 [-0.678, -0.189] | yes |
| 15 min | rsrp | 10,898 (47) | mean_300s | 2.220 | 2.530 | -0.310 [-0.486, -0.147] | yes |
| 15 min | dlBler | 10,898 (47) | train_median | 0.316 | 0.106 | +0.210 [+0.114, +0.325] | not proven |
| 15 min | ulBler | 10,898 (47) | train_median | 0.361 | 0.105 | +0.256 [+0.130, +0.407] | not proven |
| 15 min | dlMcs | 10,898 (47) | mean_300s | 2.866 | 3.381 | -0.515 [-0.703, -0.331] | yes |

## Test MAE of every method

| Ahead | KPI | last_value | mean_5s | mean_60s | mean_300s | train_median | ridge | xgboost | KPI spread (SD) |
|---|---|---|---|---|---|---|---|---|---|
| 5 min | sinr | 2.806 | 2.716 | 2.496 | 2.312 | 6.638 | 9.628 | 2.800 | 5.350 |
| 5 min | rsrp | 2.333 | 2.258 | 2.104 | 2.032 | 5.462 | 9.502 | 2.895 | 3.280 |
| 5 min | dlBler | 0.080 | 0.072 | 0.071 | 0.079 | 0.265 | 0.117 | 0.078 | 0.347 |
| 5 min | ulBler | 0.084 | 0.076 | 0.076 | 0.083 | 0.313 | 0.178 | 0.091 | 0.394 |
| 5 min | dlMcs | 3.051 | 2.820 | 2.711 | 2.809 | 5.411 | 14.599 | 3.999 | 5.538 |
| 10 min | sinr | 2.968 | 2.862 | 2.651 | 2.565 | 6.919 | 6.519 | 3.281 | 5.413 |
| 10 min | rsrp | 2.486 | 2.404 | 2.244 | 2.197 | 4.858 | 5.675 | 3.299 | 2.983 |
| 10 min | dlBler | 0.115 | 0.107 | 0.106 | 0.107 | 0.289 | 0.176 | 0.124 | 0.354 |
| 10 min | ulBler | 0.119 | 0.112 | 0.111 | 0.111 | 0.334 | 0.182 | 0.124 | 0.408 |
| 10 min | dlMcs | 3.639 | 3.443 | 3.323 | 3.329 | 5.302 | 6.114 | 4.706 | 5.481 |
| 15 min | sinr | 3.055 | 2.981 | 2.834 | 2.623 | 6.449 | 6.434 | 3.910 | 4.703 |
| 15 min | rsrp | 2.530 | 2.480 | 2.327 | 2.220 | 3.214 | 5.607 | 3.596 | 3.305 |
| 15 min | dlBler | 0.106 | 0.098 | 0.094 | 0.093 | 0.316 | 0.272 | 0.103 | 0.361 |
| 15 min | ulBler | 0.105 | 0.098 | 0.094 | 0.093 | 0.361 | 0.322 | 0.120 | 0.420 |
| 15 min | dlMcs | 3.381 | 3.188 | 2.947 | 2.866 | 5.056 | 15.698 | 3.428 | 5.504 |

## What this shows

- The chosen method beats repeating the last value in 9 of 15 cases. A trained model (ridge or XGBoost) has the lowest test error in 0 of 15: simple averages forecast better here.
- Few days: training before validation has 5,435 rows at 5 min, 3,048 rows at 10 min, 677 rows at 15 min.
- Unbroken recordings of the test days give 12,660 rows at 5 min, 2,415 rows at 10 min, 294 rows at 15 min; the other pairs cross a recording gap, and a ue_id could have reconnected in between. Scores on unbroken pairs only are in the JSON.
- One laboratory network with attack traffic, not a commercial one. The hourly LTE data cannot be used for minutes.
