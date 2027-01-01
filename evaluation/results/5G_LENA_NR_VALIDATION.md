# Independent `5G-LENA v3.1` (`ns-3.42` NR gNB) Validation Report

Generated 2026-12-31T01:48:45.492800+00:00 across **`10` stochastic seeds** (`Band n78 (3.5 GHz), 20 MHz BW, mu=1 (30 kHz SCS), UMi_StreetCanyon + ShadowingEnabled=true, 4x8 gNB / 2x4 UE MIMO, 2 UEs (±30 m jitter)`).
> **Honest disclosure:** Real 3GPP 5G NR protocol/PHY/MAC discrete-event simulation — **NOT** commercial operator RF tower hardware.

| Scenario | Dist (m) | gNB TxPower | Benign Thr (Mbps) | Loss (%) | Mean Delay (ms ± SD [95% CI]) | Attacker (Mbps) |
|---|---|---|---|---|---|---|
| `nr_healthy_200m` | 200 | 30 dBm | **3.381** ± 0.271 | **0.02%** ± 0.04% | **6.86 ± 0.54** `[6.47, 7.25]` | 0.000 |
| `nr_cell_edge_degraded` | 650 | 24 dBm | **2.838** ± 0.620 | **16.21%** ± 17.15% | **227.18 ± 274.40** `[30.9, 423.46]` | 0.000 |
| `nr_cell_edge_boosted` | 650 | 30 dBm | **3.112** ± 0.630 | **8.16%** ± 16.07% | **92.41 ± 96.58** `[23.32, 161.49]` | 0.000 |
| `nr_extreme_edge_boosted` | 1600 | 30 dBm | **1.813** ± 1.134 | **46.71%** ± 33.28% | **576.67 ± 492.64** `[224.28, 929.06]` | 0.000 |
| `nr_ddos_unmitigated` | 200 | 30 dBm | **3.231** ± 0.432 | **3.61%** ± 6.17% | **65.83 ± 83.21** `[6.31, 125.35]` | 43.782 |
| `nr_ddos_mitigated_tbf` | 200 | 30 dBm | **3.348** ± 0.345 | **0.01%** ± 0.03% | **6.72 ± 0.36** `[6.47, 6.97]` | 1.574 |
