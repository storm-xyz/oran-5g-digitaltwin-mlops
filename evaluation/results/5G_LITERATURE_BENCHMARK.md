# Literature Benchmark Context — `NetsLab-5GORAN-IDD` & O-RAN IDS

> **Important methodological caveat:** The comparisons below are **context only, NOT apples-to-apples rankings**. Published papers and demo notebooks often use different row subsets, feature sets (sometimes keeping IPs/ports/history), random splits (allowing duplicate flow patterns to cross train/test), and different decision thresholds or class prevalences.

## 1. Published Reference Benchmarks

| Work / Source | Venue / Repo | Data & Split Notes | Reported Performance |
|---|---|---|---|
| **F. A. Zadeh, A. Civciss, V. Ravihansa, C. Sandeepa, M. Liyanage**, *"Descriptor: 5G Open Radio Access Network Multi-Modal Intrusion Detection Dataset (NetsLab-5GORAN-IDD)"* | *IEEE Data Descriptions*, vol. 2, pp. 348–357, 2025 · DOI: [`10.1109/IEEEDATA.2025.3614167`](https://doi.org/10.1109/IEEEDATA.2025.3614167) | Original dataset descriptor (OAI + USRP SDR testbed at NetsLab, UCD; parallel CU Zeek flows + DU E2 PHY/MAC KPIs) | Defines the benchmark dataset (`DoS`, `DDoS`, `Probe`, `BruteForce`, `Web Attacks` + benign YouTube/download/iPerf3). |
| **NetsLab-Demo Official Baseline Notebook** (`5G-NL-IDD-higher_layer_network_data.ipynb`) | GitHub: `NetsLab-Demo/NetsLab-Demo-Netslab-5G-ORAN-IDD` | Higher-layer network data baseline notebook (standard split without pattern deduplication or base-rate adjustment) | Accuracy `1.0000`, Precision `1.0000` (`0.9999–1.0000`), Recall `1.0000`, Macro/Weighted F1 `1.0000`. |
| **S. Ben Khalifa, R. Taheri et al.**, *"Lightweight Intrusion Detection Baselines for Open RAN xApps"* | University of Portsmouth repository (`port.ac.uk`) | `NetsLab-5GORAN-IDD` xApp benchmarking (comparing Extra Trees, XGBoost, Decision Trees vs LSTM under Near-RT RIC latency limits) | Lightweight tree ensembles (`Extra Trees`, `XGBoost`) report **F1 > 99%**; notes LSTM inference exceeds **2,800 µs**, motivating lightweight tree models for Near-RT RIC (`<10 ms`). |
| **This Project — `oran_5g_flow_ids v3`** ([5G_MODEL_ARENA.md](5G_MODEL_ARENA.md), [5G_ACADEMIC_RIGOR.md](5G_ACADEMIC_RIGOR.md)) | Local reproducible evaluation (2026-12-30/31) | **Stricter protocol:** `uid`/IPs/ports/`history` dropped; **pattern-deduplicated split** (0 copies across train/test; `61,681` colliding rows in 250k sample!); threshold tuned on `val` for **`FPR <= 5%`** | Ensemble: `ROC-AUC 0.9922`, `Macro F1 0.9106`, `Recall 96.8%`, `FPR 6.5%`; **LOAO unseen-attack AUC: `0.9664` (`XGB 0.9717`)**; 6-class `LightGBM`: `0.8413` (`bruteforce 0.481`). **Prevalence-adjusted Precision:** `0.94` (@50%), `0.62` (@10%), `0.13` (@1%). |

## 2. Why Our Numbers Are Lower Than `0.99–1.00` — And Why That Matters

1. **Duplicate Flow Leakage:** In `Network_Dataset.csv`, identical 31-feature Zeek flows repeat heavily. An earlier naive row split in this project leaked **52.5%** of test rows into training (yielding inflated scores before `v3`). Enforcing pattern-disjoint splits removes that shortcut.
2. **Feature Hygiene (No Identifiers):** Dropping `uid`, `src_ip`, `dst_ip`, `src_port`, `dst_port`, and `history` prevents memorizing lab IP addresses or testbed ports.
3. **Irreducible Label Collisions:** Roughly a quarter of sampled rows share identical behavioral feature vectors across conflicting classes — establishing a hard ceiling (especially for `BruteForce`).
4. **Operating-Point Realism:** Tuning thresholds for `<=5%` (and evaluating `<=1%` / `<=0.5%`) FPR and reporting expected precision at `10%` and `1%` attack prevalence exposes alert fatigue hidden by `90%`-attack test sets.
5. **Alignment on Inference Latency:** Consistent with Ben Khalifa et al., our lightweight tree models (`XGBoost 0.77 ms/1k`, `CatBoost 0.35 ms/1k`, `LightGBM 2.59 ms/1k` — i.e. **`< 3 µs` per flow** batched!) comfortably fit Near-RT RIC latency budgets while our `SoftVoting_Ensemble` (`4.12 ms/1k` batched) remains fast for CPU deployment.

*Sources verified via web search on 2026-12-31. Exact metrics from this project's stricter 4-way split, multi-seed CIs, full `1.72M` learning curve, XAI faithfulness, and adversarial evasion tests are recorded in [5G_ACADEMIC_RIGOR.md](5G_ACADEMIC_RIGOR.md).*
