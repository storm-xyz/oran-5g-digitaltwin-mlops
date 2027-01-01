# 5G Radio +5/+10/+15 min Forecast v4 (Causal Online-Adaptive & Unbiased Static)

Generated 2026-12-31T00:23:19.304509+00:00. Strictly causal (`<= t - h` trailing 1h realized error window; zero test peeking). Test days: `2025-06-27, 2025-06-30, 2025-07-01`.
- **Static (all val days `<= 2025-06-25`):** **`14 / 15`** proven wins (95% block-bootstrap CI `< 0`).
- **Causal Online-Adaptive (1h trailing realized error):** **`11 / 15`** proven wins.
- **Combined serving rule:** **`14 / 15`** proven wins across **`9` UEs** (1 cell in DB).

| Horizon | KPI | Static Choice | Static MAE (`beats?`) | Online MAE (`beats?`) | Last MAE | Online Top Pick | Online Diff `[95% CI]` |
|---|---|---|---|---|---|---|---|
| +5m | **sinr** | `ewma_60s` | 2.3581 (Y) | **2.3890** (**YES**) | 2.8061 | `mean_300s` | `-0.4171 [-0.6085, -0.2261]` |
| +5m | **rsrp** | `ewma_300s` | 2.0696 (Y) | **2.0951** (**YES**) | 2.3327 | `mean_300s` | `-0.2376 [-0.4152, -0.0692]` |
| +5m | **dlBler** | `median_60s` | 0.0711 (Y) | **0.0792** (n) | 0.0797 | `median_300s` | `-0.0005 [-0.0110, +0.0157]` |
| +5m | **ulBler** | `median_60s` | 0.0752 (Y) | **0.0807** (n) | 0.0837 | `median_300s` | `-0.0030 [-0.0129, +0.0129]` |
| +5m | **dlMcs** | `median_60s` | 2.7610 (Y) | **2.8168** (**YES**) | 3.0515 | `mean_300s` | `-0.2347 [-0.4040, -0.0402]` |
| +10m | **sinr** | `ewma_300s` | 2.5203 (Y) | **2.5473** (**YES**) | 2.9677 | `median_60s` | `-0.4204 [-0.7102, -0.1765]` |
| +10m | **rsrp** | `ewma_300s` | 2.1042 (Y) | **2.1899** (**YES**) | 2.4856 | `ewma_300s` | `-0.2957 [-0.4818, -0.1026]` |
| +10m | **dlBler** | `median_60s` | 0.1073 (Y) | **0.1061** (**YES**) | 0.1151 | `median_60s` | `-0.0090 [-0.0136, -0.0021]` |
| +10m | **ulBler** | `median_60s` | 0.1101 (Y) | **0.1090** (**YES**) | 0.1194 | `median_60s` | `-0.0104 [-0.0172, -0.0019]` |
| +10m | **dlMcs** | `mean_60s` | 3.3233 (Y) | **3.4077** (**YES**) | 3.6388 | `median_60s` | `-0.2311 [-0.4173, -0.0284]` |
| +15m | **sinr** | `ewma_300s` | 2.5279 (Y) | **2.5378** (**YES**) | 3.0550 | `ewma_300s` | `-0.5172 [-0.7631, -0.2618]` |
| +15m | **rsrp** | `ewma_300s` | 2.1562 (Y) | **2.2426** (**YES**) | 2.5303 | `ewma_300s` | `-0.2877 [-0.4587, -0.1281]` |
| +15m | **dlBler** | `median_300s` | 0.0977 (Y) | **0.0992** (n) | 0.1063 | `mean_60s` | `-0.0071 [-0.0137, +0.0024]` |
| +15m | **ulBler** | `median_300s` | 0.0956 (n) | **0.0967** (n) | 0.1048 | `mean_60s` | `-0.0081 [-0.0171, +0.0046]` |
| +15m | **dlMcs** | `ewma_300s` | 2.8006 (Y) | **2.9429** (**YES**) | 3.3807 | `ewma_300s` | `-0.4378 [-0.6490, -0.2319]` |
