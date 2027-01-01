# 5G-LENA v3.1 — Multi-UE Control-Plane Signaling Storm vs User-Plane DDoS

Generated 2026-12-31T21:13:30.709181+00:00 across **`5` stochastic seeds** (`Band n78 (3.5 GHz), 20 MHz BW, mu=1 (30 kHz SCS), UMi_StreetCanyon + Shadowing`).
> **Honest disclosure:** 15-UE small-packet (64 B) bursts approximate NR scheduler/control-plane contention pressure (PDCCH/PUCCH/SR/grants) inside 5G-LENA discrete-event simulation — NOT commercial operator MO/MT or Paging PM counters.

| Scenario | Description | Benign Thr (Mbps) | Loss (%) | Mean Delay (ms ± SD [95% CI]) | Attacker (Mbps) |
|---|---|---|---|---|---|
| `nr_ch_baseline_2ue` | 2 UEs nominal (2 Mbps each, 1000 B) | **3.142** ± 0.57 | **0.0%** ± 0.0% | **6.554 ± 0.069** `[6.47, 6.64]` | 0.0 |
| `nr_ch_sig_storm_unmitigated` | 16 UEs: 15 small-pkt (64 B) signaling-pressure storm | **1.762** ± 0.283 | **0.0%** ± 0.0% | **8.955 ± 0.339** `[8.53, 9.38]` | 14.908 |
| `nr_ch_sig_storm_mitigated_tbf` | 16 UEs: signaling storm + TbfQueueDisc 1.5 Mbps | **1.762** ± 0.283 | **0.0%** ± 0.0% | **6.64 ± 0.108** `[6.51, 6.77]` | 1.496 |
| `nr_ch_user_ddos_unmitigated` | 2 UEs: 50 Mbps user-plane flood (1200 B) | **3.114** ± 0.61 | **3.578%** ± 8.0% | **40.227 ± 70.07** `[-46.76, 127.22]` | 41.75 |
| `nr_ch_user_ddos_mitigated_tbf` | 2 UEs: user-plane flood + TbfQueueDisc 1.5 Mbps | **3.214** ± 0.468 | **0.0%** ± 0.0% | **6.603 ± 0.107** `[6.47, 6.74]` | 1.745 |
