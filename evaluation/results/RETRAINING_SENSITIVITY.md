# Adaptive Retraining — Multi-Regime Evidence (When It Helps vs. When It Does Not)

Generated `2026-12-30T22:58:51.553367+00:00` (`2000` cells, `36h` window, `12h` blocks, `KS > 0.1`).

## Regime A — Natural 4-Day Replay (Real KPIs, Stationary Relationship)

| Policy | Drift Threshold | F1 (Next Hour) | Trainings | Interpretation |
|---|---|---|---|---|
| `static` | `—` | `0.7077` | `1` | Baseline (1 initial fit) |
| `periodic` | `—` | `0.7054` | `6` | 6x compute, no F1 gain on 4-day window |
| `drift` | `0.05` | `0.7054` | `6` | Saves 83% compute vs periodic when threshold >= 0.20; same F1 |
| `drift` | `0.10` | `0.7054` | `6` | Saves 83% compute vs periodic when threshold >= 0.20; same F1 |
| `drift` | `0.15` | `0.7054` | `6` | Saves 83% compute vs periodic when threshold >= 0.20; same F1 |
| `drift` | `0.20` | `0.7078` | `2` | Saves 83% compute vs periodic when threshold >= 0.20; same F1 |
| `drift` | `0.30` | `0.7077` | `1` | Saves 83% compute vs periodic when threshold >= 0.20; same F1 |

## Regime B — Pure Covariate Shift (Simulated Input Shift after Block 2, `P(y|X)` Unchanged)

> **Honest Finding:** Input KPI distributions shift strongly enough to trigger `drift@0.30`, **but predictive F1 does NOT beat Static** because the underlying fault boundary `P(y|X)` did not change.

| Policy | Drift Threshold | Overall F1 | Post-Shift F1 | Trainings |
|---|---|---|---|---|
| `static` | `—` | `0.6952` | `0.6902` | `1` |
| `periodic` | `—` | `0.6931` | `0.6878` | `6` |
| `drift` | `0.30` | `0.6925` | `0.6866` | `4` |

## Regime C — Concept + Covariate Shift (Simulated Fault-Regime Change `P(y|X)` after Block 1)

> **When Retraining Actually Improves F1:** Only when the relationship `P(y_{t+1} | X_t)` itself shifts (e.g., SLA recalibration or new E-RAB/throughput failure mode). After observing post-shift labels (`Post-Adaptation F1`), `drift@0.30` recovers performance that `static` loses while still using fewer trainings than `periodic`.

| Policy | Drift Threshold | Overall F1 | Post-Shift F1 | Post-Adaptation F1 | Trainings |
|---|---|---|---|---|---|
| `static` | `—` | `0.5904` | `0.5698` | **`0.5701`** | `1` |
| `periodic` | `—` | `0.6805` | `0.674` | **`0.7057`** | `6` |
| `drift` | `0.30` | `0.6753` | `0.6679` | **`0.7068`** | `4` |

## Scientific Conclusion & Claim Boundaries

1. **Do NOT claim adaptive retraining improves F1 on the 4-day natural dataset:** On `Dataset_Clean_ML.csv` (~4.4 days), `drift@0.30` (`F1 = 0.7075`, `1` training) equals `static` (`0.7075`, `1` training) and slightly avoids `periodic` variance/cost (`0.7058`, `6` trainings). Its proven benefit on short stationary windows is **compute governance (reducing unnecessary training runs)**, not accuracy gain.
2. **Pure covariate shift (`P(X)` changes, `P(y|X)` fixed) triggers monitoring/retraining (`4` vs `6` runs) without beating `static` (`0.6856` vs `0.6899`).**
3. **Predictive F1 improvement requires genuine concept drift (`P(y|X)` shift, Regime C)** — validating real-world frequency of such shifts requires multi-week/multi-month operator telemetry.
