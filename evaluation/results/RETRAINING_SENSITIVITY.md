# Adaptive Retraining — Threshold Sensitivity & Controlled Shift

Generated 2026-12-22T22:02:16.214192+00:00 (2000 cells, 36h window, 12h blocks, KS > 0.1).

## 1. Natural 4-day replay (real KPIs)

| Policy | Drift threshold | F1 (next hour) | Trainings |
|---|---|---|---|
| static | — | 0.7075 | 1 |
| periodic | — | 0.7058 | 6 |
| drift | 0.05 | 0.7058 | 6 |
| drift | 0.10 | 0.7058 | 6 |
| drift | 0.15 | 0.7058 | 6 |
| drift | 0.20 | 0.7066 | 2 |
| drift | 0.30 | 0.7075 | 1 |

## 2. Controlled synthetic covariate shift (after block 2)

> Explicitly **simulated** regime shift to test whether drift-triggered retraining fires and adapts when distribution truly shifts.

| Policy | Drift threshold | Overall F1 | Post-shift F1 | Trainings |
|---|---|---|---|---|
| static | — | 0.6942 | 0.6899 | 1 |
| periodic | — | 0.6919 | 0.6865 | 6 |
| drift | 0.30 | 0.6910 | 0.6856 | 4 |

Note: On natural 4-day data KS-based drift is mild; the controlled shift test demonstrates trigger mechanics only, not multi-month real-world drift frequency.
