# Promotion holdout and final test are separate

Generated 2026-12-28T15:43:43.149795+00:00 by `evaluation/split_eval.py` (1000 LTE cells, next-hour label).

| Slice | Used for | Period | Rows |
|---|---|---|---|
| train | fitting | 2025-06-01 00:00:00 → 2025-06-03 07:00:00 | 42,163 |
| val | choosing the model | 2025-06-03 08:00:00 → 2025-06-04 00:00:00 | 11,852 |
| promotion | champion/challenger gate | 2025-06-04 01:00:00 → 2025-06-04 14:00:00 | 11,844 |
| test | reporting only | 2025-06-04 15:00:00 → 2025-06-05 08:00:00 | 12,176 |
| unseen_cells | reporting only (cells absent from every other slice) | same as test | 2,150 |

## F1 by split strategy

| Strategy | Used when the file has | F1 promotion holdout | F1 final test | F1 unseen cells | Rule on final test | Cells in both train and test | Test is later than training |
|---|---|---|---|---|---|---|---|
| temporal | timestamps | 0.7421 | 0.7468 | 0.7300 | 0.7322 | 845 | yes |
| group | cells only | 0.7359 | 0.7524 | — | 0.7420 | 0 | no |
| stratified_random | neither (old behaviour for every file) | 0.7375 | 0.7358 | — | 0.7270 | 998 | no |

No row is in two slices (asserted on every run and in `tests/test_data_splits.py`). The gate receives the promotion holdout only; the final test is computed for the report and plays no part in the decision.

The strategies are tested on different rows, so their F1 values are not a ranking of models.
