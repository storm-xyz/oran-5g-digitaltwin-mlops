# Scientific evaluation — real KPIs only

Generated 2026-12-23T21:49:14.893880+00:00 by `evaluation/evaluate.py`.

## Dataset provenance

- File: `Dataset_Clean_ML.csv` (335 MB), rows profiled: 1,959,516
- eNodeBs: 2434, cells: 20250 (whole file); evaluated subset: 2000 cells / 193,457 rows
- Time range: 2025-06-01 00:00:00 → 2025-06-05 09:00:00, sampling step: 0 days 01:00:00 (95.8% of steps)
- RAT: Columns named eNodeB_*, KPIs RRC/E-RAB/CSFB/InterRAT-HO and function suffix '_L' are LTE (4G) counters, not 5G NR (no gNB, no NG/Xn KPIs).
- Label: is_anomaly = DCR>0.05 | RRC_SR<99 | Availability<99 | HOSR<95 (threshold rule, not ground truth) — positive rate 18.7%
- Synthesised by train.py (NOT measured): prb_util_dl, prb_util_ul, cqi_avg, rsrp_avg, rsrq_avg, sinr_avg, connected_ues, latency_ms, packet_loss_rate

## Results (test slice)

| Task | Split | Model | F1 | Precision | Recall | PR-AUC |
|---|---|---|---|---|---|---|
| T0_circular | temporal | baseline_rule_at_t | 1.000 | 1.000 | 1.000 | nan |
| T0_circular | temporal | baseline_always_normal | 0.000 | 0.000 | 0.000 | nan |
| T0_circular | temporal | xgboost | 0.997 | 0.995 | 0.999 | 1.000 |
| T0_circular | unseen_cell | baseline_rule_at_t | 1.000 | 1.000 | 1.000 | nan |
| T0_circular | unseen_cell | baseline_always_normal | 0.000 | 0.000 | 0.000 | nan |
| T0_circular | unseen_cell | xgboost | 0.998 | 0.996 | 0.999 | 1.000 |
| T1_leakage_free | temporal | baseline_rule_at_t | 1.000 | 1.000 | 1.000 | nan |
| T1_leakage_free | temporal | baseline_always_normal | 0.000 | 0.000 | 0.000 | nan |
| T1_leakage_free | temporal | isolation_forest | 0.277 | 0.267 | 0.288 | 0.261 |
| T1_leakage_free | temporal | xgboost | 0.519 | 0.463 | 0.591 | 0.629 |
| T1_leakage_free | unseen_cell | baseline_rule_at_t | 1.000 | 1.000 | 1.000 | nan |
| T1_leakage_free | unseen_cell | baseline_always_normal | 0.000 | 0.000 | 0.000 | nan |
| T1_leakage_free | unseen_cell | isolation_forest | 0.288 | 0.270 | 0.309 | 0.250 |
| T1_leakage_free | unseen_cell | xgboost | 0.499 | 0.413 | 0.628 | 0.642 |
| T1b_leakage_free_strict | temporal | baseline_rule_at_t | 1.000 | 1.000 | 1.000 | nan |
| T1b_leakage_free_strict | temporal | baseline_always_normal | 0.000 | 0.000 | 0.000 | nan |
| T1b_leakage_free_strict | temporal | isolation_forest | 0.332 | 0.318 | 0.346 | 0.271 |
| T1b_leakage_free_strict | temporal | xgboost | 0.519 | 0.462 | 0.592 | 0.624 |
| T1b_leakage_free_strict | unseen_cell | baseline_rule_at_t | 1.000 | 1.000 | 1.000 | nan |
| T1b_leakage_free_strict | unseen_cell | baseline_always_normal | 0.000 | 0.000 | 0.000 | nan |
| T1b_leakage_free_strict | unseen_cell | isolation_forest | 0.388 | 0.355 | 0.426 | 0.280 |
| T1b_leakage_free_strict | unseen_cell | xgboost | 0.502 | 0.419 | 0.625 | 0.645 |
| T2_early_warning | temporal | baseline_rule_at_t | 0.702 | 0.702 | 0.703 | nan |
| T2_early_warning | temporal | baseline_always_normal | 0.000 | 0.000 | 0.000 | nan |
| T2_early_warning | temporal | xgboost | 0.706 | 0.640 | 0.786 | 0.831 |
| T2_early_warning | unseen_cell | baseline_rule_at_t | 0.688 | 0.688 | 0.689 | nan |
| T2_early_warning | unseen_cell | baseline_always_normal | 0.000 | 0.000 | 0.000 | nan |
| T2_early_warning | unseen_cell | xgboost | 0.688 | 0.626 | 0.764 | 0.817 |
| T3_early_warning_3h | temporal | baseline_rule_at_t | 0.631 | 0.629 | 0.633 | nan |
| T3_early_warning_3h | temporal | baseline_always_normal | 0.000 | 0.000 | 0.000 | nan |
| T3_early_warning_3h | temporal | xgboost | 0.655 | 0.582 | 0.750 | 0.787 |
| T3_early_warning_3h | unseen_cell | baseline_rule_at_t | 0.639 | 0.637 | 0.641 | nan |
| T3_early_warning_3h | unseen_cell | baseline_always_normal | 0.000 | 0.000 | 0.000 | nan |
| T3_early_warning_3h | unseen_cell | xgboost | 0.635 | 0.556 | 0.739 | 0.782 |
| T6_early_warning_6h | temporal | baseline_rule_at_t | 0.645 | 0.637 | 0.654 | nan |
| T6_early_warning_6h | temporal | baseline_always_normal | 0.000 | 0.000 | 0.000 | nan |
| T6_early_warning_6h | temporal | xgboost | 0.678 | 0.597 | 0.784 | 0.808 |
| T6_early_warning_6h | unseen_cell | baseline_rule_at_t | 0.652 | 0.642 | 0.662 | nan |
| T6_early_warning_6h | unseen_cell | baseline_always_normal | 0.000 | 0.000 | 0.000 | nan |
| T6_early_warning_6h | unseen_cell | xgboost | 0.681 | 0.598 | 0.789 | 0.819 |

## Early warning across horizons: model minus rule (95% bootstrap over cells)

| Horizon | Split | Rule F1 | XGBoost F1 | F1 gain | 95% CI | Test cells |
|---|---|---|---|---|---|---|
| +1h (`T2_early_warning`) | temporal | 0.702 | 0.706 | +0.0036 | [-0.0032, +0.0108] | 1996 |
| +1h (`T2_early_warning`) | unseen_cell | 0.688 | 0.688 | -0.0003 | [-0.0154, +0.0157] | 397 |
| +3h (`T3_early_warning_3h`) | temporal | 0.631 | 0.655 | +0.0243 | [+0.0148, +0.0341] | 1995 |
| +3h (`T3_early_warning_3h`) | unseen_cell | 0.639 | 0.635 | -0.0039 | [-0.0262, +0.0219] | 397 |
| +6h (`T6_early_warning_6h`) | temporal | 0.645 | 0.678 | +0.0327 | [+0.0196, +0.0471] | 1989 |
| +6h (`T6_early_warning_6h`) | unseen_cell | 0.652 | 0.681 | +0.0289 | [-0.0002, +0.0624] | 397 |

## How to read this

- **T0** — the rule reaches F1 = 1.000 because it *is* the label. Any model score here only shows it re-learned the rule; it is not evidence of AI value.
- **T1** — whether the KPIs that do not define the label carry signal about it. This is the honest same-time detection score. **T1b** also drops inter-freq / inter-RAT HO SR, which are components of HOSR; trust T1b if T1 and T1b differ a lot. `isolation_forest` is fit strictly unsupervised (`X` only, no labels).
- **T2 / T3 / T6** — early warning 1h, 3h, and 6h ahead; training rows whose future label timestamp reaches or crosses the train/test cutoff are purged to prevent label leakage. The model adds value wherever its 95% bootstrap CI over `baseline_rule_at_t` (persistence) lies above 0.
- `unseen_cell` tests generalisation to cells absent from training, later in time.

## Scientific Claim Boundaries (What Is and Is Not Proven)

1. **Threshold-Rule Fidelity (~99%), Not Independent Ground Truth:** `is_anomaly` is defined by a deterministic KPI threshold rule on **hourly LTE (4G)** counters; `~99.7%` F1 in `T0_circular` (and live serving) only measures agreement with that rule.
2. **Modest Temporal Early-Warning Value on Seen Cells Only:** At `+1h`, there is **no statistically confirmed gain** over persistence (`+0.0036`, 95% CI `[-0.0032, +0.0108]` includes 0). At `+3h` (`+0.0243`, CI `[+0.0148, +0.0341]`) and `+6h` (`+0.0327`, CI `[+0.0196, +0.0471]`) on `temporal` holdout, XGBoost achieves modest, statistically significant gains.
3. **No Proven Generalisation to Unseen Cells Yet:** On `unseen_cell`, F1 differences (`-0.0039` at `+3h`, `+0.0289` at `+6h`) have 95% CIs (`[-0.0262, +0.0219]` and `[-0.0002, +0.0624]`) that include zero; strong cross-cell generalisation is therefore **not** claimed.
