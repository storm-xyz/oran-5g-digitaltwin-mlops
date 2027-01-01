# 5G O-RAN Academic Rigor Evaluation Suite

Generated 2026-12-30T23:02:25.883242+00:00 in **229.9s** by `evaluation/eval_5g_academic_rigor.py`.
- **4-way pattern-disjoint split (0 overlap across all 6 pairs):** `train=124,875` / `val_thr=37,469` / `promo_holdout=37,356` / `final_test=50,051` (attack share: `90.1%`).
- **Global `Network_Dataset.csv` (`1,723,817` rows):** `625,608` distinct 31-feature patterns; **`508,952` (29.5%)** rows share identical features across conflicting classes.

## 1. Multi-Seed Stability (`final_test`, 3 Seeds: `[42, 123, 2026]`, `FPR <= 5%` tuned on `val_thr`)
| Model | ROC-AUC (mean ± SD) | PR-AUC | Macro F1 (mean ± SD) | Benign F1 | Recall | FPR | Thr (val) |
|---|---|---|---|---|---|---|---|
| **LogisticRegression** | 0.98326 ± 0.00000 | 0.99806 | 0.8657 ± 0.0000 | 0.7636 | 0.9451 | 0.0725 | 0.509 |
| **MLP_NeuralNet** | 0.98854 ± 0.00209 | 0.99857 | 0.8904 ± 0.0082 | 0.8056 | 0.9592 | 0.0743 | 0.737 |
| **XGBoost** | 0.99226 ± 0.00017 | 0.99913 | 0.8918 ± 0.0015 | 0.8081 | 0.9595 | 0.0713 | 0.245 |
| **LightGBM** | 0.99195 ± 0.00063 | 0.99909 | 0.9009 ± 0.0132 | 0.8239 | 0.9645 | 0.0731 | 0.275 |
| **CatBoost** | 0.99136 ± 0.00020 | 0.99901 | 0.9135 ± 0.0003 | 0.8457 | 0.9712 | 0.0747 | 0.200 |
| **SoftVoting_Ensemble** | 0.99220 ± 0.00021 | 0.99912 | 0.9142 ± 0.0036 | 0.8469 | 0.9712 | 0.0725 | 0.354 |

- **Seed=42 `SoftVoting_Ensemble` 1,000x Bootstrap 95% CI:** Macro F1 `[0.91018, 0.91767]`, Benign F1 `[0.83991, 0.85316]`, Recall `[0.96899, 0.97203]`, FPR `[0.06158, 0.07577]`.
- **Decoupled `promo_holdout` (seed=42, untouched by threshold tuning):** Ensemble Macro F1 `0.9239`, ROC-AUC `0.99415`, FPR `0.0588`.

## 2. Formal Paired Significance Tests (`SoftVoting_Ensemble` vs Single Models, `final_test`, seed=42)
| Comparison | ΔROC-AUC [95% CI] | DeLong `p` | Sig? | McNemar `b:c` | McNemar `p` | ΔMacro F1 95% CI | Sig? |
|---|---|---|---|---|---|---|---|
| Ens vs **CatBoost** | +0.00082 `[+0.00064, +0.00100]` | `4.61e-19` | yes | 168:167 | `1.00e+00` | `[-0.00124, 0.00214]` | no |
| Ens vs **XGBoost** | -0.00006 `[-0.00023, +0.00011]` | `4.91e-01` | no | 586:122 | `8.16e-68` | `[0.01815, 0.0227]` | yes |
| Ens vs **LightGBM** | +0.00036 `[+0.00016, +0.00055]` | `2.78e-04` | yes | 589:155 | `9.51e-57` | `[0.01662, 0.02137]` | yes |
| Ens vs **MLP_NeuralNet** | +0.00320 `[+0.00269, +0.00372]` | `3.61e-34` | yes | 775:61 | `2.90e-134` | `[0.02784, 0.03254]` | yes |
| Ens vs **LogisticRegression** | +0.00911 `[+0.00811, +0.01011]` | `2.90e-71` | yes | 1346:180 | `1.98e-195` | `[0.04513, 0.05133]` | yes |

## 3. Realistic Base-Rate Prevalence & Strict FPR Operating Points (`SoftVoting_Ensemble`)
### Operating Point: `val FPR <= 5.0%` (`thr=0.3470` → Test `Rec=0.9705`, `FPR=0.0683`, `Macro F1=0.9139`)
| Attack Prevalence | Expected Precision | Expected Attack F1 | False Alerts / 1k Flows | Total Alerts / 1k Flows | Missed Attacks / 1k Flows |
|---|---|---|---|---|---|
| 0.1% | **0.0140** | 0.0277 | 68.20 | 69.17 | 0.03 |
| 1.0% | **0.1256** | 0.2224 | 67.59 | 77.29 | 0.29 |
| 5.0% | **0.4280** | 0.5940 | 64.86 | 113.38 | 1.47 |
| 10.0% | **0.6123** | 0.7509 | 61.44 | 158.49 | 2.95 |
| 50.0% | **0.9343** | 0.9520 | 34.13 | 519.38 | 14.75 |
| 90.0% | **0.9922** | 0.9813 | 6.83 | 880.28 | 26.55 |

### Operating Point: `val FPR <= 1.0%` (`thr=0.7350` → Test `Rec=0.9312`, `FPR=0.0332`, `Macro F1=0.8538`)
| Attack Prevalence | Expected Precision | Expected Attack F1 | False Alerts / 1k Flows | Total Alerts / 1k Flows | Missed Attacks / 1k Flows |
|---|---|---|---|---|---|
| 0.1% | **0.0273** | 0.0530 | 33.20 | 34.13 | 0.07 |
| 1.0% | **0.2206** | 0.3567 | 32.90 | 42.21 | 0.69 |
| 5.0% | **0.5959** | 0.7268 | 31.57 | 78.13 | 3.44 |
| 10.0% | **0.7569** | 0.8351 | 29.91 | 123.03 | 6.88 |
| 50.0% | **0.9655** | 0.9481 | 16.62 | 482.23 | 34.39 |
| 90.0% | **0.9961** | 0.9625 | 3.32 | 841.42 | 61.90 |

### Operating Point: `val FPR <= 0.5%` (`thr=0.7930` → Test `Rec=0.9156`, `FPR=0.0251`, `Macro F1=0.8323`)
| Attack Prevalence | Expected Precision | Expected Attack F1 | False Alerts / 1k Flows | Total Alerts / 1k Flows | Missed Attacks / 1k Flows |
|---|---|---|---|---|---|
| 0.1% | **0.0352** | 0.0678 | 25.09 | 26.01 | 0.08 |
| 1.0% | **0.2691** | 0.4160 | 24.87 | 34.03 | 0.84 |
| 5.0% | **0.6574** | 0.7653 | 23.86 | 69.65 | 4.22 |
| 10.0% | **0.8020** | 0.8551 | 22.61 | 114.17 | 8.44 |
| 50.0% | **0.9733** | 0.9436 | 12.56 | 470.38 | 42.18 |
| 90.0% | **0.9970** | 0.9546 | 2.51 | 826.59 | 75.92 |

## 4. Full `1.72M` Scaling Learning Curve (Fixed Pattern-Disjoint Test Set)
| Train Rows | XGB ROC-AUC | XGB Macro F1 | XGB Time (s) | LGB ROC-AUC | LGB Macro F1 | LGB Time (s) |
|---|---|---|---|---|---|---|
| 50,000 | 0.99429 | 0.9181 | 0.9 | 0.99436 | 0.9188 | 1.3 |
| 150,000 | 0.99492 | 0.9193 | 2.6 | 0.99532 | 0.9236 | 2.3 |
| 250,000 | 0.99507 | 0.9216 | 4.0 | 0.99584 | 0.9278 | 3.1 |
| 500,000 | 0.99526 | 0.9227 | 8.6 | 0.99606 | 0.9288 | 6.5 |
| 1,000,000 | 0.99528 | 0.9215 | 17.1 | 0.99626 | 0.9304 | 11.1 |
| 1,171,866 | 0.99534 | 0.9223 | 20.5 | 0.99622 | 0.9302 | 13.3 |

## 5. XAI Faithfulness — Deletion & Insertion AUC (`n=300`, Training Median Baseline)
> Lower **Deletion AUC** = removing top-attributed features drops confidence faster (more faithful). Higher **Insertion AUC** = adding them restores confidence faster.
| Attribution Method | Deletion AUC ↓ | Insertion AUC ↑ |
|---|---|---|
| **TreeSHAP_XGB** | 0.8254 | 0.9593 |
| **TreeSHAP_LGB** | 0.8518 | 0.9539 |
| **TreeSHAP_Cat** | 0.8528 | 0.9565 |
| **MLP_GradXInput** | 0.8570 | 0.9487 |
| **Ensemble_Raw_Mean** | 0.8418 | 0.9567 |
| **Ensemble_L1Norm_Mean** | 0.8333 | 0.9575 |
| **Random_Baseline** | 0.8951 | 0.8913 |

## 6. Adversarial Evasion Robustness (`SoftVoting_Ensemble`, Attack Flows Perturbed)
> Perturbed features: `duration, src_bytes, dst_bytes, src_pkts, src_ip_bytes, dst_pkts, dst_ip_bytes`.
| Perturbation | Recall | ΔRecall | Attack F1 | ROC-AUC |
|---|---|---|---|---|
| clean (none) | 0.9705 | +0.0000 | 0.9813 | 0.9924 |
| jitter +/-10% | 0.9655 | -0.0050 | 0.9787 | 0.9910 |
| jitter +/-25% | 0.9655 | -0.0050 | 0.9787 | 0.9905 |
| jitter +/-50% | 0.9639 | -0.0066 | 0.9779 | 0.9900 |
| one-sided padding +10% | 0.9587 | -0.0118 | 0.9752 | 0.9899 |
| one-sided padding +25% | 0.9581 | -0.0124 | 0.9749 | 0.9896 |
| one-sided padding +50% | 0.9571 | -0.0134 | 0.9744 | 0.9885 |
| one-sided padding +100% | 0.9682 | -0.0023 | 0.9801 | 0.9903 |
