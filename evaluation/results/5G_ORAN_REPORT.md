# Real 5G O-RAN Evaluation (NetsLab-5GORAN-IDD)

Generated 2026-12-30T19:24:26.199938+00:00 by `evaluation/evaluate_5g_oran.py`.

> Earlier baseline: one XGBoost per layer on a random split, where identical flows can fall in both training and test. It is not the served model. For `oran_5g_flow_ids v3` see [5G_MODEL_ARENA.md](5G_MODEL_ARENA.md).

## Dataset Provenance
- **Lower Layer (`Lower_Layer_Data.db`)**: 45,244 rows, 0 duplicates, 2025-05-09 14:05:06.701000+00:00 -> 2025-07-01 13:09:17.835000+00:00, 1s step (sub-second during DDoS), 1 gNB cell, 9 UEs.
- **Real measured RF/MAC KPIs (ZERO synthesis)**: `dlMcs, dlBler, ulMcs, ulBler, ri, phr, pcmax, rsrq, sinr, rsrp, rssi, cqi, pucchSnr, puschSnr`.
- **Network Flows (`Network_Dataset.csv`)**: 1,723,817 rows (evaluated on reproducible 206,550-row sample, seed=42), 31 behavioral features.
- **Labels**: Real ground-truth **cyber/traffic attack labels** (`Benign`, `DoS`, `DDoS`, `Probe`, `BruteForce`, `Web Attacks`) — **NOT** natural hardware faults or operator trouble tickets.
- **Leakage prevention**: Dropped `timestamp`, cumulative `dlBytes`/`ulBytes`, `ue_id`, `cellid`, `rnti`, `pmi`, `uid`, `src_ip`, `src_port`, `dst_ip`, `dst_port`, `history`.
- **Important caveat**: Each attack category in `Lower_Layer_Data.db` was captured on a separate day block (Probe Jun 25, BruteForce Jun 27, Web Jun 30, DDoS Jul 1). Stratified results can partly reflect per-day radio channel shift; **Leave-One-Attack-Out** and **MAC-only (no RSRP/SINR)** are the stricter tests.

## 1. Lower Layer (5G RF/MAC) — Summary
| Test | Features | n | Precision | Recall | F1 | ROC-AUC | PR-AUC |
|---|---|---|---|---|---|---|---|
| xgb_rf_all_14_stratified | 14 RF | 11,311 | 0.968 | 0.991 | 0.979 | 0.9897 | 0.9963 |
| rf_rf_all_14_stratified | 14 RF | 11,311 | 0.961 | 0.993 | 0.977 | 0.9885 | 0.9959 |
| xgb_mac_only_8_no_rsrp_sinr_stratified | 8 MAC | 11,311 | 0.910 | 0.974 | 0.941 | 0.9434 | 0.979 |
| rf_mac_only_8_no_rsrp_sinr_stratified | 8 MAC | 11,311 | 0.908 | 0.978 | 0.942 | 0.9429 | 0.9788 |
| iforest_label_free_rf_all_14 | 14 RF | 37,780 | 0.909 | 0.905 | 0.907 | 0.5345 | 0.9374 |
| iforest_label_free_mac_only_8 | 8 MAC | 37,780 | 0.922 | 0.866 | 0.893 | 0.6105 | 0.933 |

- Multi-class 6-category macro-F1 (stratified, 14 RF features — reflects day blocks!): **0.823**

### Leave-One-Attack-Category-Out (Benign split chronologically 70/30)
| Held-out attack | RF-14 F1 / ROC-AUC / PR-AUC | MAC-8 (no RSRP/SINR) F1 / ROC-AUC / PR-AUC |
|---|---|---|
| BruteForce | 0.681 / 0.514 / 0.483 | 0.679 / 0.478 / 0.435 |
| DDoS | 0.917 / 0.622 / 0.862 | 0.906 / 0.701 / 0.900 |
| DoS | 0.749 / 0.466 / 0.577 | 0.761 / 0.500 / 0.584 |
| Probe | 0.789 / 0.411 / 0.645 | 0.657 / 0.352 / 0.623 |
| Web Attacks | 0.702 / 0.512 / 0.474 | 0.702 / 0.631 / 0.533 |

## 2. Network Flows (`Network_Dataset.csv`, behavioral only — NO IPs/ports/UID)
| Test | n | Precision | Recall | F1 | ROC-AUC | PR-AUC |
|---|---|---|---|---|---|---|
| xgb_behavioral_stratified | 51,638 | 0.980 | 0.993 | 0.987 | 0.9945 | 0.9994 |
| iforest_label_free_behavioral | 192,136 | 0.998 | 0.304 | 0.466 | 0.8184 | 0.9919 |

### Network Flows — Leave-One-Attack-Category-Out
| Held-out attack | n | Precision | Recall | F1 | ROC-AUC | PR-AUC |
|---|---|---|---|---|---|---|
| bruteforce | 9,659 | 0.696 | 0.722 | 0.709 | 0.880 | 0.725 |
| ddos | 56,634 | 0.978 | 0.992 | 0.985 | 0.992 | 0.999 |
| dos | 81,856 | 0.987 | 0.988 | 0.988 | 0.989 | 0.999 |
| probe | 28,176 | 0.947 | 0.997 | 0.971 | 0.990 | 0.997 |
| web | 40,523 | 0.963 | 0.937 | 0.950 | 0.955 | 0.984 |
