# True Mid-Simulation Closed-Loop `ns-3.41` Recovery Time-Series

Generated 2026-12-31T00:10:58.400224+00:00 across **`10` stochastic seeds**.
- `t = [0.5, 2.5) s`: Benign baseline · `t = [2.5, 5.0) s`: 24 Mbps bursty DDoS flood · **`t = 5.0 s`: attacker IP route steered from `50 Mbps` Path A to `1.5 Mbps` `TbfQueueDisc` scrubbing Path B mid-run!**

## Phase Summary
- Baseline `[1.0–2.5s]` benign delay: **`7.25 ms`**
- During attack `[3.0–5.0s]` benign delay: **`68.33 ms`** (attacker `8.62 Mbps`)
- **After mid-run mitigation `[5.5–8.0s]`:** **`7.42 ms`** (attacker `1.46 Mbps`)
- Unmitigated control `[5.5–8.0s]`: **`68.45 ms`** (attacker `8.58 Mbps`)

## Per-0.5s Time-Series (Mean ± SD across 10 seeds)
| Window (s) | Mitigated Delay (ms) | Unmitigated Delay (ms) | Mitigated Attacker (Mbps) | Unmitigated Attacker (Mbps) |
|---|---|---|---|---|
| `0.5–1.0` | **7.22 ± 0.04** | 7.22 ± 0.04 | 0.000 | 0.000 |
| `1.0–1.5` | **7.23 ± 0.03** | 7.23 ± 0.03 | 0.000 | 0.000 |
| `1.5–2.0` | **7.25 ± 0.04** | 7.25 ± 0.04 | 0.000 | 0.000 |
| `2.0–2.5` | **7.27 ± 0.05** | 7.27 ± 0.05 | 0.000 | 0.000 |
| `2.5–3.0` | **37.48 ± 13.84** | 37.48 ± 13.84 | 6.804 | 6.804 |
| `3.0–3.5` | **70.46 ± 8.90** | 70.46 ± 8.90 | 8.782 | 8.782 |
| `3.5–4.0` | **68.69 ± 9.79** | 68.69 ± 9.79 | 8.675 | 8.675 |
| `4.0–4.5` | **65.17 ± 15.70** | 65.17 ± 15.70 | 8.308 | 8.308 |
| `4.5–5.0` | **68.98 ± 10.99** | 68.98 ± 10.99 | 8.717 | 8.717 |
| `5.0–5.5` | **19.42 ± 3.79** | 68.37 ± 11.18 | 2.584 | 8.548 |
| `5.5–6.0` | **7.40 ± 0.08** | 69.99 ± 10.44 | 1.459 | 8.757 |
| `6.0–6.5` | **7.41 ± 0.06** | 67.02 ± 14.76 | 1.448 | 8.381 |
| `6.5–7.0` | **7.42 ± 0.06** | 69.66 ± 9.18 | 1.459 | 8.598 |
| `7.0–7.5` | **7.45 ± 0.06** | 69.55 ± 7.71 | 1.465 | 8.734 |
| `7.5–8.0` | **7.43 ± 0.07** | 66.01 ± 14.14 | 1.470 | 8.408 |
