# 5G O-RAN Multi-Algorithm Benchmark (Network_Dataset.csv)

Generated 2026-12-31T00:28:23.662506+00:00 by `evaluation/train_5g_model.py` (149,684 train / 50,095 val / 49,972 test, 50 behavioral features, balanced Benign weighting).
- **MLP convergence:** `n_iter=39`, `ConvergenceWarning=0` (max_iter=200 + early_stopping).
- **Split:** identical flows never cross parts (128,745 distinct patterns in 249,751 rows).
- **Label ceiling:** 61,207 rows have the same features as a row of another class, so no model can separate them.
- **Ensemble threshold:** `0.325`, the lowest that flags at most 5% of benign validation flows.
- **Expected precision when attacks are 50% / 10% / 1% of traffic** (the test set is 90% attacks): 0.93 / 0.58 / 0.11.

## 1. Binary Anomaly Detection — Test Split (6 Families + Soft-Voting Ensemble)
| Algorithm | Thr (val) | ROC-AUC | PR-AUC | Macro F1 | Attack F1 | Benign F1 | Precision | Recall | False alarms | Train (s) | Infer ms/1k |
|---|---|---|---|---|---|---|---|---|---|---|---|
| **LogisticRegression** | 0.40 | 0.9884 | 0.9987 | **0.8890** | 0.9744 | **0.8037** | 0.9910 | 0.9583 | **7.8%** | 1.8 | 0.29 |
| **ExtraTrees** | 0.25 | 0.9919 | 0.9991 | **0.9121** | 0.9807 | **0.8435** | 0.9907 | 0.9709 | **8.1%** | 7.7 | 3.36 |
| **MLP_NeuralNet** | 0.65 | 0.9914 | 0.9990 | **0.9102** | 0.9801 | **0.8403** | 0.9915 | 0.9689 | **7.4%** | 14.1 | 0.74 |
| **XGBoost** | 0.22 | 0.9923 | 0.9991 | **0.9215** | 0.9831 | **0.8600** | 0.9912 | 0.9751 | **7.8%** | 4.0 | 1.04 |
| **LightGBM** | 0.25 | 0.9940 | 0.9993 | **0.9213** | 0.9830 | **0.8595** | 0.9910 | 0.9751 | **7.9%** | 2.0 | 4.16 |
| **CatBoost** | 0.20 | 0.9917 | 0.9990 | **0.9190** | 0.9824 | **0.8555** | 0.9911 | 0.9739 | **7.8%** | 6.2 | 0.21 |
| **SoftVoting_Ensemble** | 0.33 | 0.9933 | 0.9992 | **0.9222** | 0.9832 | **0.8611** | 0.9911 | 0.9755 | **7.8%** | 26.2 | 6.15 |

## 2. Full Uncapped Unseen-Attack Generalization (LOAO — All 6 Families + Ensemble)
| Algorithm | Mean ROC-AUC | Mean Macro F1 | Mean Benign F1 | BruteForce AUC | DDoS AUC | DoS AUC | Probe AUC | Web AUC |
|---|---|---|---|---|---|---|---|---|
| **LogisticRegression** | **0.9531** | 0.8099 | 0.7920 | 0.815 | 0.984 | 0.981 | 0.994 | 0.992 |
| **ExtraTrees** | **0.9684** | 0.8206 | 0.8217 | 0.897 | 0.990 | 0.993 | 0.991 | 0.971 |
| **MLP_NeuralNet** | **0.9543** | 0.8811 | 0.8281 | 0.917 | 0.991 | 0.990 | 0.984 | 0.890 |
| **XGBoost** | **0.9773** | 0.8250 | 0.7705 | 0.927 | 0.992 | 0.993 | 0.991 | 0.984 |
| **LightGBM** | **0.9773** | 0.8354 | 0.7954 | 0.933 | 0.993 | 0.992 | 0.993 | 0.975 |
| **CatBoost** | **0.9741** | 0.8096 | 0.7725 | 0.922 | 0.994 | 0.993 | 0.992 | 0.970 |
| **SoftVoting_Ensemble** | **0.9756** | 0.8216 | 0.7890 | 0.931 | 0.993 | 0.993 | 0.992 | 0.969 |

## 3. 6-Class Attack Classification (Balanced — Winner Picked on `val`, Scored on `test`)
| Algorithm | VAL Macro F1 | TEST Macro F1 | Weighted F1 | Accuracy | Benign | BruteForce | DDoS | DoS | Probe | Web | Train (s) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| **XGBoost** | 0.8521 | **0.8396** | 0.9072 | 0.9008 | 0.866 | 0.463 | 0.883 | 0.914 | 0.920 | 0.992 | 16.1 |
| **LightGBM** | 0.8593 | **0.8448** | 0.9094 | 0.9044 | 0.867 | 0.485 | 0.888 | 0.915 | 0.922 | 0.991 | 10.8 |
| **CatBoost** | 0.8375 | **0.8233** | 0.8973 | 0.8884 | 0.850 | 0.418 | 0.870 | 0.908 | 0.904 | 0.990 | 20.9 |

- **Selected binary LOAO leader (individual):** `LightGBM` (served in `SoftVoting_Ensemble` of `XGBoost, CatBoost, LightGBM, MLP_NeuralNet`)
- **Selected 6-class leader (on `val`):** `LightGBM`
- **Presets:** random test rows (`seed=42`).
