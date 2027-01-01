# Retraining when the error rises (real 5G radio, +30 s)

Generated 2026-12-30T22:07:16.841813+00:00 by `evaluation/eval_5g_error_trigger.py`. 67 test blocks of 500 readings (June-July); the setting is chosen on 12 blocks of May. MAE, lower is better.

| Policy | sinr MAE (trainings) | rsrp MAE (trainings) | dlBler MAE (trainings) |
|---|---|---|---|
| static | 7.6871 (0) | 7.2786 (0) | 0.1814 (0) |
| periodic-1 | 2.1109 (67) | 1.8244 (67) | 0.0445 (67) |
| periodic-2 | 2.1849 (33) | 1.8815 (33) | 0.0500 (33) |
| periodic-4 | 2.2257 (16) | 2.0044 (16) | 0.0561 (16) |
| periodic-8 | 2.3708 (8) | 2.1450 (8) | 0.0603 (8) |
| periodic-16 | 2.7034 (4) | 2.2942 (4) | 0.0664 (4) |
| drift | 2.1507 (48) | 1.8798 (48) | 0.0477 (48) |
| error-1.1 | **2.2375 (17)** | 2.3700 (3) | **0.0579 (5)** |
| error-1.25 | 2.7162 (2) | **2.2225 (10)** | 0.0581 (4) |
| error-1.5 | 2.2748 (4) | 2.2888 (6) | 0.0601 (4) |
| error-2.0 | 2.8306 (0) | 4.7445 (0) | 0.1009 (3) |
| mean of last 5 s (no model) | 1.7668 (0) | 1.5590 (0) | 0.0396 (0) |

Bold: the error trigger chosen on May.

## The chosen error trigger against the others

| KPI | Trigger | Against | Difference in MAE [95% CI] | Verdict |
|---|---|---|---|---|
| sinr | error-1.1 | static | -5.4308 [-7.0597, -3.9984] | trigger better |
| sinr | error-1.1 | periodic-4 | +0.0135 [-0.1322, +0.1396] | no proven difference |
| sinr | error-1.1 | periodic-1 | +0.1321 [+0.0370, +0.2187] | trigger worse |
| sinr | error-1.1 | drift | +0.0927 [+0.0074, +0.1632] | trigger worse |
| rsrp | error-1.25 | static | -5.0392 [-5.7785, -4.3946] | trigger better |
| rsrp | error-1.25 | periodic-8 | +0.0782 [-0.0553, +0.2805] | no proven difference |
| rsrp | error-1.25 | periodic-1 | +0.3978 [+0.2466, +0.6069] | trigger worse |
| rsrp | error-1.25 | drift | +0.3429 [+0.2412, +0.4674] | trigger worse |
| dlBler | error-1.1 | static | -0.1246 [-0.1839, -0.0657] | trigger better |
| dlBler | error-1.1 | periodic-16 | -0.0089 [-0.0226, +0.0001] | no proven difference |
| dlBler | error-1.1 | periodic-1 | +0.0139 [+0.0032, +0.0259] | trigger worse |
| dlBler | error-1.1 | drift | +0.0108 [-0.0013, +0.0229] | no proven difference |

## What this shows

- Against a model that is never retrained, the error trigger is better on 3 of 3 KPIs: retraining matters on this data.
- Against periodic retraining with about the same number of trainings it is better on 0 of 3; against retraining at every block, on 0; against the drift trigger, on 0. No advantage of the trigger itself is proven.
- The mean of the last 5 seconds, with no model, has the lowest error on 3 of 3 KPIs.
- One laboratory network. This is an offline replay; the live service does not use this trigger.
