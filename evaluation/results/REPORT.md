# Scientific evaluation — real KPIs only

Generated 2026-12-28T15:45:26.518324+00:00 by `evaluation/evaluate.py`.

## Dataset provenance

- File: `Dataset_Clean_ML.csv` (335 MB), rows profiled: 1,959,516
- eNodeBs: 2434, cells: 20250 (whole file); evaluated subset: 2000 cells / 193,457 rows
- Time range: 2025-06-01 00:00:00 → 2025-06-05 09:00:00, sampling step: 0 days 01:00:00 (95.8% of steps)
- RAT: Columns named eNodeB_*, KPIs RRC/E-RAB/CSFB/InterRAT-HO and function suffix '_L' are LTE (4G) counters, not 5G NR (no gNB, no NG/Xn KPIs).
- Label: is_anomaly = DCR>0.05 | RRC_SR<99 | Availability<99 | HOSR<95 (threshold rule, not ground truth) — positive rate 18.7%
- Synthesised by train.py (NOT measured): prb_util_dl, prb_util_ul, cqi_avg, rsrp_avg, rsrq_avg, sinr_avg, connected_ues, latency_ms, packet_loss_rate

## Results (test slice)

| Task | Split | Model | F1 | Precision | Recall | ROC-AUC | PR-AUC |
|---|---|---|---|---|---|---|---|
| T0_circular | temporal | baseline_rule_at_t | 1.000 | 1.000 | 1.000 | nan | nan |
| T0_circular | temporal | baseline_always_normal | 0.000 | 0.000 | 0.000 | nan | nan |
| T0_circular | temporal | xgboost | 0.997 | 0.995 | 0.999 | 1.000 | 1.000 |
| T0_circular | unseen_cell | baseline_rule_at_t | 1.000 | 1.000 | 1.000 | nan | nan |
| T0_circular | unseen_cell | baseline_always_normal | 0.000 | 0.000 | 0.000 | nan | nan |
| T0_circular | unseen_cell | xgboost | 0.998 | 0.996 | 0.999 | 1.000 | 1.000 |
| T1_leakage_free | temporal | baseline_rule_at_t | 1.000 | 1.000 | 1.000 | nan | nan |
| T1_leakage_free | temporal | baseline_always_normal | 0.000 | 0.000 | 0.000 | nan | nan |
| T1_leakage_free | temporal | xgboost | 0.522 | 0.465 | 0.594 | 0.797 | 0.629 |
| T1_leakage_free | unseen_cell | baseline_rule_at_t | 1.000 | 1.000 | 1.000 | nan | nan |
| T1_leakage_free | unseen_cell | baseline_always_normal | 0.000 | 0.000 | 0.000 | nan | nan |
| T1_leakage_free | unseen_cell | xgboost | 0.500 | 0.414 | 0.631 | 0.798 | 0.643 |
| T1b_leakage_free_strict | temporal | baseline_rule_at_t | 1.000 | 1.000 | 1.000 | nan | nan |
| T1b_leakage_free_strict | temporal | baseline_always_normal | 0.000 | 0.000 | 0.000 | nan | nan |
| T1b_leakage_free_strict | temporal | xgboost | 0.516 | 0.457 | 0.593 | 0.794 | 0.625 |
| T1b_leakage_free_strict | unseen_cell | baseline_rule_at_t | 1.000 | 1.000 | 1.000 | nan | nan |
| T1b_leakage_free_strict | unseen_cell | baseline_always_normal | 0.000 | 0.000 | 0.000 | nan | nan |
| T1b_leakage_free_strict | unseen_cell | xgboost | 0.504 | 0.420 | 0.630 | 0.797 | 0.644 |
| T2_early_warning | temporal | baseline_rule_at_t | 0.702 | 0.702 | 0.703 | nan | nan |
| T2_early_warning | temporal | baseline_always_normal | 0.000 | 0.000 | 0.000 | nan | nan |
| T2_early_warning | temporal | xgboost | 0.707 | 0.642 | 0.787 | 0.921 | 0.830 |
| T2_early_warning | unseen_cell | baseline_rule_at_t | 0.688 | 0.688 | 0.689 | nan | nan |
| T2_early_warning | unseen_cell | baseline_always_normal | 0.000 | 0.000 | 0.000 | nan | nan |
| T2_early_warning | unseen_cell | xgboost | 0.685 | 0.625 | 0.758 | 0.915 | 0.817 |
| T2_3h_early_warning | temporal | baseline_rule_at_t | 0.631 | 0.629 | 0.633 | nan | nan |
| T2_3h_early_warning | temporal | baseline_always_normal | 0.000 | 0.000 | 0.000 | nan | nan |
| T2_3h_early_warning | temporal | xgboost | 0.655 | 0.583 | 0.748 | 0.899 | 0.787 |
| T2_3h_early_warning | unseen_cell | baseline_rule_at_t | 0.639 | 0.637 | 0.641 | nan | nan |
| T2_3h_early_warning | unseen_cell | baseline_always_normal | 0.000 | 0.000 | 0.000 | nan | nan |
| T2_3h_early_warning | unseen_cell | xgboost | 0.638 | 0.559 | 0.741 | 0.898 | 0.783 |
| T2_6h_early_warning | temporal | baseline_rule_at_t | 0.645 | 0.637 | 0.654 | nan | nan |
| T2_6h_early_warning | temporal | baseline_always_normal | 0.000 | 0.000 | 0.000 | nan | nan |
| T2_6h_early_warning | temporal | xgboost | 0.676 | 0.593 | 0.785 | 0.914 | 0.808 |
| T2_6h_early_warning | unseen_cell | baseline_rule_at_t | 0.652 | 0.642 | 0.662 | nan | nan |
| T2_6h_early_warning | unseen_cell | baseline_always_normal | 0.000 | 0.000 | 0.000 | nan | nan |
| T2_6h_early_warning | unseen_cell | xgboost | 0.681 | 0.597 | 0.791 | 0.917 | 0.816 |
| T3_unsupervised_iforest_all | temporal | isolation_forest | 0.117 | 0.715 | 0.064 | 0.892 | 0.671 |
| T3_unsupervised_iforest_all | unseen_cell | isolation_forest | 0.047 | 0.571 | 0.025 | 0.882 | 0.618 |
| T3_unsupervised_iforest_clean | temporal | isolation_forest | 0.067 | 0.226 | 0.039 | 0.645 | 0.261 |
| T3_unsupervised_iforest_clean | unseen_cell | isolation_forest | 0.057 | 0.192 | 0.034 | 0.660 | 0.250 |

## Early warning: model minus persistence rule (95% bootstrap over cells)

| Horizon | Split | F1 gain | 95% CI | Test cells |
|---|---|---|---|---|
| +1h | temporal | +0.0052 | [-0.0016, +0.0125] | 1996 |
| +1h | unseen_cell | -0.0030 | [-0.0182, +0.0144] | 397 |
| +3h | temporal | +0.0243 | [+0.0144, +0.0336] | 1995 |
| +3h | unseen_cell | -0.0012 | [-0.0225, +0.0224] | 397 |
| +6h | temporal | +0.0305 | [+0.0176, +0.0443] | 1989 |
| +6h | unseen_cell | +0.0289 | [-0.0007, +0.0595] | 397 |

## How to read this

- **T0** — the rule reaches F1 = 1.000 because it *is* the label. Any model score here only shows it re-learned the rule; it is not evidence of AI value.
- **T1 / T1b** — honest same-time detection without label-defining KPIs.
- **T2 (+1h / +3h / +6h)** — early warning with purged horizon boundaries at the cutoff. The model adds value only where the 95% CI over cells stays strictly above `0.000` vs `baseline_rule_at_t` (persistence).
- **T3 (Isolation Forest)** — unsupervised baseline trained with ZERO labels (`contamination='auto'`), evaluated post-hoc against the rule label to check whether label-free outliers align with rule anomalies.
- **Core project framing:** Because the dataset lacks verified incident ground truth, the primary contribution is the reproducible end-to-end MLOps platform (parity, gating, rollback, drift, observability, recovery).
