# Adaptive retraining — when it helps and when it does not

Generated 2026-12-28T15:42:44.152839+00:00 by `evaluation/retraining_eval.py` (2000 LTE cells, 36h training window, a decision every 12h, next-hour label).

`drift>30%` is the live pipeline's threshold. "vs static" is the F1 difference over the whole replay with a 95% bootstrap interval over cells; it is a real difference only when the interval excludes 0.

## 1. Real data, unchanged

| Policy | F1 (all) | F1 (after hour 60) | Trainings | vs static [95% CI] |
|---|---|---|---|---|
| static | 0.7073 | 0.7066 | 1 | — |
| periodic | 0.7059 | 0.7058 | 6 | -0.0013 [-0.0038, +0.0011] |
| drift>10% | 0.7059 | 0.7058 | 6 | -0.0013 [-0.0038, +0.0011] |
| drift>20% | 0.7077 | 0.7086 | 2 | +0.0005 [-0.0015, +0.0025] |
| drift>30% | 0.7073 | 0.7066 | 1 | +0.0000 [+0.0000, +0.0000] |
| drift>50% | 0.7073 | 0.7066 | 1 | +0.0000 [+0.0000, +0.0000] |

## 2. Synthetic: throughput halves after hour 60

| Policy | F1 (all) | F1 (after hour 60) | Trainings | vs static [95% CI] |
|---|---|---|---|---|
| static | 0.6967 | 0.6905 | 1 | — |
| periodic | 0.7002 | 0.6971 | 6 | +0.0036 [+0.0011, +0.0062] |
| drift>10% | 0.7002 | 0.6971 | 6 | +0.0036 [+0.0011, +0.0062] |
| drift>20% | 0.7016 | 0.6991 | 4 | +0.0049 [+0.0027, +0.0071] |
| drift>30% | 0.7015 | 0.6978 | 4 | +0.0048 [+0.0030, +0.0072] |
| drift>50% | 0.6967 | 0.6905 | 1 | +0.0000 [+0.0000, +0.0000] |

## 3. Synthetic: three success-rate counters are reported as failures after hour 60

| Policy | F1 (all) | F1 (after hour 60) | Trainings | vs static [95% CI] |
|---|---|---|---|---|
| static | 0.3811 | 0.3184 | 1 | — |
| periodic | 0.5737 | 0.5230 | 6 | +0.1925 [+0.1860, +0.1990] |
| drift>10% | 0.5737 | 0.5230 | 6 | +0.1925 [+0.1860, +0.1990] |
| drift>20% | 0.5737 | 0.5230 | 5 | +0.1925 [+0.1860, +0.1990] |
| drift>30% | 0.5743 | 0.5230 | 4 | +0.1932 [+0.1868, +0.1996] |
| drift>50% | 0.3811 | 0.3184 | 1 | +0.0000 [+0.0000, +0.0000] |

## Limits

- The data covers about 4 days, so nothing here says how the policies behave over weeks.
- Scenarios 2 and 3 are constructed. They show how the mechanism reacts, not how often such changes happen.
- What the drift policy controls is **how often training runs**. It is not claimed to give a better F1 than periodic retraining.
