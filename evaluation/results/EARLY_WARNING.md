# Early warning (the models served by the API)

Generated 2026-12-28T16:36:20.020007+00:00 by `evaluation/early_warning_train.py`: 1500 cells, 300 of them never seen in training. Thresholds chosen on validation for precision ≥ 0.85 overall and ≥ 0.75 on cells that are healthy now.

| Horizon | Test cells | Faults | Precision | Recall | F1 | Rule F1 | F1 gain (95% CI) | Precision, healthy now | Recall, healthy now |
|---|---|---|---|---|---|---|---|---|---|
| +3 readings | known cells | 19.7% | 0.870 | 0.641 | 0.738 | 0.655 | +0.083 [+0.070, +0.097] | 0.696 | 0.152 |
| +3 readings | unseen cells | 18.6% | 0.870 | 0.633 | 0.733 | 0.641 | +0.092 [+0.062, +0.120] | 0.754 | 0.162 |
| +6 readings | known cells | 18.7% | 0.836 | 0.688 | 0.755 | 0.676 | +0.078 [+0.064, +0.092] | 0.566 | 0.176 |
| +6 readings | unseen cells | 17.7% | 0.844 | 0.707 | 0.770 | 0.639 | +0.131 [+0.096, +0.166] | 0.750 | 0.245 |

- **Healthy now** is the harder and more useful case: the cell has no fault yet when the warning is given.
- The rule says "a cell in fault now stays in fault", so it can never warn about a healthy cell.
- The label is the threshold rule, not confirmed trouble tickets.
