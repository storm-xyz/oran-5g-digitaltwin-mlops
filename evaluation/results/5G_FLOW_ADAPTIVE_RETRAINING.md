# 5G Flow Attack Detection — Adaptive Retraining Under Evolving Attack Waves

Generated 2026-12-31T00:02:59.864419+00:00 in `26.1s` (strictly causal: predict next unseen attack phase BEFORE retraining; pattern-disjoint splits).
> Unlike 1s RF forecasting (where `mean5` trivially wins), `mean5` **cannot classify cyber attacks**. This tests adaptive retraining where it actually matters.

| Policy | Total Fits | Mean Macro F1 | Mean Recall | Mean FPR | Mean ROC-AUC |
|---|---|---|---|---|---|
| **static** | 1 | **0.6102** | 0.4560 | 0.0229 | 0.9076 |
| **periodic_2** | 3 | **0.7417** | 0.6415 | 0.0307 | 0.9429 |
| **periodic_1** | 6 | **0.8949** | 0.8622 | 0.0289 | 0.9764 |
| **ks_drift** | 4 | **0.7794** | 0.6965 | 0.0257 | 0.9546 |
| **error_trigger** | 4 | **0.8811** | 0.8400 | 0.0268 | 0.9706 |

## Phase-by-Phase Macro F1
| Phase | static | periodic_2 | periodic_1 | ks_drift | error_trigger |
|---|---|---|---|---|---|
| **P1_New_BruteForce** | 0.8486 | 0.8486 | 0.8486 | 0.8486 | 0.8486 |
| **P2_New_Web** | 0.3285 | 0.3285 | 0.9062 | 0.3285 | 0.9062 |
| **P3_New_DoS** | 0.5303 | 0.8926 | 0.8926 | 0.8926 | 0.8234 |
| **P4_New_DDoS** | 0.7457 | 0.7282 | 0.9165 | 0.9165 | 0.9165 |
| **P5_Mixed_All** | 0.5979 | 0.9108 | 0.9108 | 0.9108 | 0.9108 |
