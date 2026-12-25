# Adaptive retraining — offline replay on real KPIs

Generated 2026-12-21T20:29:37.840606+00:00 by `evaluation/retraining_eval.py` (2000 cells, 36h training window, 12h blocks).

| Policy | F1 (next hour) | Trainings (incl. initial) |
|---|---|---|
| static | 0.7073 | 1 |
| periodic | 0.7059 | 6 |
| drift | 0.7073 | 1 |

The dataset covers only ~4 days, so this shows short-term behaviour, not long-term drift.
