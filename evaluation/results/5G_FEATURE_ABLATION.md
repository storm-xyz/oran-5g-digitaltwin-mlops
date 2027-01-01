# 5G O-RAN Feature Ablation (`service`, Flow Ratios, TCP `history`)

Generated 2026-12-31T00:04:13.712183+00:00 on `249,751` sampled rows (`seed=42`, pattern-disjoint 60/20/20 split per variant, ZERO IPs/ports/UIDs).

| Feature Set | #Feats | Collisions (%) | Bin ROC-AUC | Bin Macro F1 | Recall | FPR | 6-Class Macro F1 | BruteForce F1 | Benign F1 |
|---|---|---|---|---|---|---|---|---|---|
| **1_v3_baseline_31** | 31 | **24.70%** | 0.99212 | 0.8927 | 0.9597 | 0.0693 | **0.8413** | **0.4814** | 0.8663 |
| **2_plus_service** | 42 | **24.51%** | 0.99537 | 0.9219 | 0.9740 | 0.0598 | **0.8524** | **0.4884** | 0.8734 |
| **3_plus_service_ratios** | 50 | **24.51%** | 0.99489 | 0.9223 | 0.9708 | 0.0445 | **0.8518** | **0.4917** | 0.8843 |
| **4_plus_svc_ratios_history** | 79 | **24.44%** | 0.99486 | 0.9186 | 0.9708 | 0.0505 | **0.8339** | **0.4949** | 0.8288 |

- **Note:** `history` is Zeek's pure TCP/protocol state-machine string (e.g., `Sh`, `Sr`, `ADt`); no IP, port, or `uid` is used.
- **Top services captured:** `-, http, dns, ssl, ftp, ssh, quic,ssl, ntp, dhcp, gtpv1`.
