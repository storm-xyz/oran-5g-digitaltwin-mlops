# 4-Way Split Integrity Report — Zero Test Reuse

Generated `2026-12-30T22:56:28.294820+00:00` by `evaluation/split_integrity_eval.py` across `2000` cells (`193,457` rows).

## Chronological Partition Design (Strict Separation of Roles)

| Slice | Time Share | Cutoff Window | Operational / Scientific Role | Decision Reuse? |
|---|---|---|---|---|
| **1. Train** | `0% – 60%` | `< 2025-06-03 14:00:00` | Fit candidate parameters & class weights | Training only |
| **2. Validation** | `60% – 75%` | `[2025-06-03 14:00:00, 2025-06-04 07:00:00)` | Candidate model selection (`XGBoost d5`, `XGBoost d3`, `HistGB`) | Selection only |
| **3. Promotion Gate Holdout** | `75% – 90%` | `[2025-06-04 07:00:00, 2025-06-04 21:00:00)` | Champion vs. Challenger operational promotion decision | Promotion gate only |
| **4. Final Scientific Test** | `90% – 100%` | `>= 2025-06-04 21:00:00` | **Untouched final scientific evaluation** | **NEVER used for any decision** |

> Boundary rows whose `+1h / +3h / +6h` target timestamp reaches or crosses the next cutoff are purged at every split boundary.

## Results Across Slices (No Test Reuse)

| Task | Train / Val / Gate / Final Rows | Selected on Val (`Val F1`) | Promotion Holdout (`Model` vs `Rule` F1) | Untouched Final Test (`Model` vs `Rule` F1) | Final Test F1 Gain (95% CI) |
|---|---|---|---|---|---|
| `T0_circular` | `115,087` / `29,838` / `27,868` / `20,664` | `xgboost_d3_conservative` (`0.997`) | `0.996` vs `1.000` | **`0.997`** vs `1.000` | `-0.0027` (`[-0.0039, -0.0016]`) |
| `T1_leakage_free` | `115,087` / `29,838` / `27,868` / `20,664` | `xgboost_d5` (`0.518`) | `0.516` vs `1.000` | **`0.522`** vs `1.000` | `-0.4779` (`[-0.5087, -0.4487]`) |
| `T2_early_warning` | `109,075` / `25,856` / `25,861` / `16,687` | `xgboost_d5` (`0.708`) | `0.704` vs `0.702` | **`0.702`** vs `0.695` | `+0.0069` (`[-0.0025, +0.0160]`) |
| `T3_early_warning_3h` | `97,071` / `17,896` / `21,858` / `12,703` | `xgboost_d5` (`0.660`) | `0.676` vs `0.667` | **`0.611`** vs `0.575` | `+0.0365` (`[+0.0217, +0.0531]`) |
| `T6_early_warning_6h` | `79,107` / `5,963` / `15,878` / `6,734` | `hist_gradient_boosting` (`0.680`) | `0.660` vs `0.663` | **`0.677`** vs `0.612` | `+0.0651` (`[+0.0427, +0.0851]`) |

## Codebase Enforcement

- **`mlops_pipeline/train.py` (`split_chronological_4way`)**: enforces `60% Train / 15% Val / 15% Promotion Gate Holdout / 10% Final Scientific Test`; `champion_challenger_gate()` receives only `(X_gate, y_gate)`.
- **`fastapi_app/services/upload_service.py` (`split_uploaded_dataset`)**: automatically selects `temporal_cell_aware_4way` / `temporal_4way` when timestamps exist, `group_cell_aware_4way` when cell IDs exist without timestamps, and `stratified_iid_4way` only for generic i.i.d. tables, evaluating promotion exclusively on `X_gate`.
