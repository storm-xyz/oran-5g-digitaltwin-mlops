# 3GPP Channel & Connection-State Analysis (Control vs Traffic)

Generated 2026-12-31T21:04:30.896890+00:00. Zero fabricated metrics — computed directly from real project datasets & captured `srsRAN` logs.

## 1. Control Channel (`PUCCH`) vs Traffic Channel (`PUSCH`) — `Lower_Layer_Data.db`

| Class | Rows | Days | PUCCH SNR Mean (dB) | PUSCH SNR Mean (dB) | Δ (PUCCH−PUSCH) | DL BLER | UL BLER | In-Sync (%) |
|---|---:|---|---:|---:|---:|---:|---:|---:|
| **Benign** | 10,664 | 5 | 18.88 | 20.14 | -1.26 | 0.0616 | 0.0768 | 100.0% |
| **BruteForce** | 3,057 | 1 | 19.64 | 20.11 | -0.47 | 0.0583 | 0.0643 | 100.0% |
| **DDoS** | 15,084 | 1 | 13.44 | 12.86 | +0.58 | 0.3536 | 0.4263 | 100.0% |
| **DoS** | 4,721 | 2 | 17.55 | 17.1 | +0.44 | 0.157 | 0.2024 | 100.0% |
| **Probe** | 8,445 | 1 | 19.69 | 20.24 | -0.55 | 0.0283 | 0.0497 | 100.0% |
| **Web Attacks** | 3,273 | 1 | 19.46 | 19.45 | +0.01 | 0.0766 | 0.0856 | 100.0% |

### Controlled Same-Day Comparison (`2025-07-01` — No 53-Day Drift Confounding)

| Class | Rows | PUCCH SNR (dB) | PUSCH SNR (dB) | Δ | DL BLER | UL BLER | In-Sync (%) |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Benign** | 2,357 | 15.95 | 16.42 | -0.47 | 0.2246 | 0.2737 | 100.0% |
| **DDoS** | 15,084 | 13.44 | 12.86 | +0.58 | 0.3536 | 0.4263 | 100.0% |
| **DoS** | 1,633 | 13.59 | 12.6 | +0.98 | 0.3233 | 0.4047 | 100.0% |

## 2. L4 Blocked / Unanswered / Aborted Connection States — Full `Network_Dataset.csv` (1,723,817 flows)

| Class | Flows | Clean (`SF`) | Unanswered (`S0`) | Blocked (`REJ`) | Reset/Abort (`RST*`) | Half-Open |
|---|---:|---:|---:|---:|---:|---:|
| **benign** | 170,865 | 89.04% | 4.94% | **0.01%** | 1.74% | 3.39% |
| **bruteforce** | 28,566 | 82.55% | 8.49% | **3.62%** | 1.35% | 2.07% |
| **ddos** | 420,282 | 4.16% | 11.79% | **9.32%** | 50.77% | 22.81% |
| **dos** | 632,507 | 2.87% | 24.87% | **50.65%** | 14.95% | 5.57% |
| **probe** | 183,293 | 2.38% | 23.71% | **72.47%** | 1.1% | 0.17% |
| **web** | 288,304 | 99.57% | 0.25% | **0.0%** | 0.03% | 0.06% |

## 3. Real `srsRAN` 5G NR Channel Event Counts (`gnb.log` / `ue.log`)

| Group | Channel | gNB Hits | UE Hits |
|---|---|---:|---:|
| Broadcast & Paging | `PBCH` | 1 | 0 |
| Broadcast & Paging | `SIB1` | 2 | 4 |
| Broadcast & Paging | `Paging` | 2 | 0 |
| Random Access (Contention) | `PRACH` | 6 | 7 |
| Random Access (Contention) | `RACH` | 2 | 7 |
| Random Access (Contention) | `RAR` | 1 | 3 |
| Control Channels (Signaling) | `PDCCH` | 6,530 | 1,011,470 |
| Control Channels (Signaling) | `PUCCH` | 5,172 | 8,816 |
| Control Channels (Signaling) | `SRB0` | 5 | 4 |
| Control Channels (Signaling) | `SRB1` | 95 | 1,586 |
| Control Channels (Signaling) | `rrcSetup` | 2 | 3 |
| Traffic Channels (User Data) | `PDSCH` | 10,714 | 15,149 |
| Traffic Channels (User Data) | `PUSCH` | 7,145 | 2,962 |
| Traffic Channels (User Data) | `DRB` | 67,607 | 81,289 |

## 4. Honest Boundaries

- MO (Call Originated) vs MT (Call Terminated) are NOT separated in Dataset_Clean_ML.csv (both aggregated into KPI_RRC_SR).
- MIB/SIB broadcast drop, Paging failure rate, PRACH preamble collision rate, and PDCCH CCE blocking require commercial OSS PM counters not present in public datasets.
- srsRAN channel counts come from real software 5G NR SA logs over ZeroMQ virtual RF (not a commercial RF tower).
