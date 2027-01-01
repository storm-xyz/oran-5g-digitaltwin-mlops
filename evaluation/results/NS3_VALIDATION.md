# Independent `ns-3.41` Validation Results (Deterministic + Stochastic + Closed-Loop ML)

Generated 2026-12-30T23:07:37.697111+00:00 by `evaluation/ns3_validation/run_ns3_eval.py`.
- Simulator: **`ns-3.41 (Ubuntu 24.04 libns3-dev 3.41-1.1build1)`**.
- Scope note: Independent ns-3.41 discrete-event network simulation using official FlowMonitor, TrafficControlHelper (TbfQueueDisc), LteHelper, PointToPointEpcHelper, and LogDistancePropagationLossModel (+ 3GPP sigma=3.5 dB shadow fading, +/-35 m UE jitter, 2 competing UEs, and Exponential On/Off traffic in stochastic mode). Still simulation (LTE/EPC + TBF, NOT 5G NR gNB hardware or a commercial operator network).

## 1. Stochastic DDoS Mitigation (`10` seeds, Exponential On/Off Bursty Traffic + `TbfQueueDisc` 1.5 Mbps cap)
| Mode | Benign Throughput (Mbps) | Benign Loss (%) | Benign Delay (ms, mean ± SD [95% CI]) | Attacker Throughput (Mbps) |
|---|---|---|---|---|
| **benign_baseline** | 4.260 ± 0.500 | 0.00% ± 0.00% | **7.09 ± 0.02** `[7.08, 7.11]` | 0.000 ± 0.000 |
| **ddos_unmitigated** | 4.197 ± 0.479 | 1.43% ± 0.68% | **58.98 ± 1.53** `[57.88, 60.08]` | 6.646 ± 0.486 |
| **ddos_mitigated_tbf** | 4.260 ± 0.500 | 0.00% ± 0.00% | **7.24 ± 0.03** `[7.22, 7.25]` | 1.468 ± 0.059 |
| **false_positive_benign_tbf** | 3.279 ± 0.352 | 22.88% ± 3.53% | **38.15 ± 5.78** `[34.02, 42.28]` | 0.000 ± 0.000 |

> `false_positive_benign_tbf` quantifies the **real QoS harm** of wrongly rate-limiting a benign client (a true cost of `6.5%` FPR!).

## 2. Stochastic LTE/EPC Coverage (`10` seeds, 2 Competing UEs + ±35 m Jitter + 3.5 dB Shadow Fading)
| Mode | Mean Dist ± SD (m) | eNB Tx (dBm) | DL Throughput (Mbps) | DL Loss (%, mean ± SD [95% CI]) | DL Delay (ms) |
|---|---|---|---|---|---|
| **nominal_close_ue** | 149.7 ± 21.4 | 30 | 3.625 ± 0.931 | **8.97% ± 13.23%** `[-0.49, 18.44]` | 10.55 ± 6.77 |
| **degraded_cell_edge** | 449.7 ± 21.4 | 30 | 1.673 ± 1.148 | **57.52% ± 27.01%** `[38.20, 76.84]` | 76.28 ± 82.52 |
| **mitigated_power_boost** | 449.7 ± 21.4 | 36 | 2.986 ± 1.001 | **24.42% ± 21.30%** `[9.18, 39.65]` | 20.61 ± 11.22 |
| **extreme_edge_boosted** | 1399.7 ± 21.4 | 36 | 0.077 ± 0.243 | **98.25% ± 5.53%** `[94.30, 102.21]` | 11.40 ± 36.04 |

## 3. Closed-Loop ML-Driven Coupling (`oran_5g_flow_ids v3` → `ns-3.41` Action Outcome)
- Tested on **`100` held-out DDoS + `100` held-out Benign** flows (`thr = 0.405`).
- **Confusion Matrix:** `TP=91`, `FN=9`, `FP=7`, `TN=93`.
- **Expected Benign Delay (ML-driven closed loop):** **`10.58 ms`** (vs no defense: `58.98 ms`, oracle perfect classifier: `7.17 ms`).
- **Expected Benign Throughput (ML-driven closed loop):** **`4.223 Mbps`** (includes real throttling penalty on FP benign flows).

## 4. Deterministic CBR Baseline (`5` seeds, kept for continuity — `SD = 0.000`)
| Mode | Benign Delay (ms) | Attacker (Mbps) |
|---|---|---|
| **benign_baseline** | 7.43 | 0.000 |
| **ddos_unmitigated** | 53.88 | 6.968 |
| **ddos_mitigated_tbf** | 7.51 | 1.570 |

| Mode | Dist (m) / Tx (dBm) | DL Mbps | Loss (%) | Delay (ms) |
|---|---|---|---|---|
| **nominal_close_ue** | 150 m / 30 dBm | 4.107 | 0.00% | 5.58 |
| **degraded_cell_edge** | 450 m / 30 dBm | 3.371 | 17.93% | 27.95 |
| **mitigated_power_boost** | 450 m / 36 dBm | 4.107 | 0.00% | 6.58 |
| **extreme_edge_boosted** | 1400 m / 36 dBm | 0.000 | 100.00% | 0.00 |
