"""
Leakage-free scientific evaluation of the real 5G O-RAN dataset (NetsLab-5GORAN-IDD):
  - Lower_Layer_Data.db  (45,244 rows, real 5G OAI + USRP SDR RF/MAC metrics, 1s step)
  - Network_Dataset.csv  (1,723,817 rows, Zeek flow metrics, ground-truth attack labels)

Strictly excludes identifiers and cumulative counters that leak recording sessions:
  - Lower layer: excludes timestamp, dlBytes, ulBytes, ue_id, cellid, rnti, pmi
  - Network flows: excludes uid, src_ip, src_port, dst_ip, dst_port, history

Because each attack category in Lower_Layer_Data.db was captured in a separate day block
(Probe Jun 25, BruteForce Jun 27, Web Jun 30, DDoS Jul 1), the script reports BOTH:
  1. Stratified holdout (upper bound — can still reflect per-day channel shift!)
  2. Leave-One-Attack-Category-Out (unseen attack day/type generalization)
  3. Unsupervised Isolation Forest (zero attack labels, trained on Benign only)
"""

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.ensemble import IsolationForest, RandomForestClassifier
from sklearn.metrics import (
    average_precision_score,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import train_test_split

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "evaluation" / "results"
OUT_DIR.mkdir(parents=True, exist_ok=True)

RF_FEATURES = [
    "dlMcs", "dlBler", "ulMcs", "ulBler", "ri", "phr", "pcmax",
    "rsrq", "sinr", "rsrp", "rssi", "cqi", "pucchSnr", "puschSnr",
]
MAC_NO_CHANNEL_FEATURES = ["dlMcs", "dlBler", "ulMcs", "ulBler", "ri", "phr", "pcmax", "cqi"]

FLOW_NUM_FEATURES = [
    "duration", "src_bytes", "dst_bytes", "missed_bytes",
    "src_pkts", "src_ip_bytes", "dst_pkts", "dst_ip_bytes",
    "ip_proto", "http_trans_depth", "files_total_bytes",
    "is_GET_mthd", "http_status_error", "is_file_transfered",
]


def bin_metrics(y_true, y_pred, y_score=None) -> dict:
    res = {
        "n": int(len(y_true)),
        "pos_rate": round(float(np.mean(y_true)), 4),
        "precision": round(float(precision_score(y_true, y_pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, y_pred, zero_division=0)), 4),
        "f1": round(float(f1_score(y_true, y_pred, zero_division=0)), 4),
    }
    if y_score is not None and len(np.unique(y_true)) == 2:
        res["roc_auc"] = round(float(roc_auc_score(y_true, y_score)), 4)
        res["pr_auc"] = round(float(average_precision_score(y_true, y_score)), 4)
    return res


def fit_xgb(X, y, seed=42):
    pos = max(1, int(np.sum(y == 1)))
    neg = max(1, int(np.sum(y == 0)))
    m = xgb.XGBClassifier(
        n_estimators=200,
        max_depth=5,
        learning_rate=0.07,
        subsample=0.8,
        colsample_bytree=0.8,
        scale_pos_weight=neg / pos if pos < neg else 1.0,
        eval_metric="logloss",
        random_state=seed,
        n_jobs=-1,
    )
    m.fit(X, y)
    return m


def eval_lower_layer() -> dict:
    con = sqlite3.connect(str(ROOT / "Lower_Layer_Data.db"))
    df = pd.read_sql_query("SELECT * FROM lower_layer_data", con)
    con.close()

    df["dt"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True, errors="coerce")
    df["y"] = df["traffic_type"].astype(int)

    # Check channel drift across attack days: benign spanning May 9..Jul 1
    out = {
        "rows": int(len(df)),
        "duplicates": int(df.duplicated().sum()),
        "date_min": str(df["dt"].min()),
        "date_max": str(df["dt"].max()),
        "unique_cells": int(df["cellid"].nunique()),
        "unique_ues": int(df["ue_id"].nunique()),
        "categories": {k: int(v) for k, v in df["attack_category"].value_counts().items()},
        "subcategories": {k: int(v) for k, v in df["attack_subcategory"].value_counts().items()},
        "rf_features": RF_FEATURES,
        "mac_only_features": MAC_NO_CHANNEL_FEATURES,
        "models": {},
        "leave_one_attack_out": {},
        "multiclass_macro_f1": {},
    }

    # 1. Stratified holdout (RF_FEATURES vs MAC_NO_CHANNEL_FEATURES)
    for tag, cols in [("rf_all_14", RF_FEATURES), ("mac_only_8_no_rsrp_sinr", MAC_NO_CHANNEL_FEATURES)]:
        X_tr, X_te, y_tr, y_te = train_test_split(
            df[cols], df["y"].to_numpy(), test_size=0.25, stratify=df["attack_category"], random_state=42
        )
        m_xgb = fit_xgb(X_tr, y_tr)
        p_xgb = m_xgb.predict_proba(X_te)[:, 1]
        out["models"][f"xgb_{tag}_stratified"] = bin_metrics(y_te, (p_xgb >= 0.5).astype(int), p_xgb)

        m_rf = RandomForestClassifier(n_estimators=150, max_depth=12, random_state=42, n_jobs=-1)
        m_rf.fit(X_tr, y_tr)
        p_rf = m_rf.predict_proba(X_te)[:, 1]
        out["models"][f"rf_{tag}_stratified"] = bin_metrics(y_te, (p_rf >= 0.5).astype(int), p_rf)

    # 2. Honest Leave-One-Attack-Category-Out (Benign split by timestamp 70/30!)
    benign = df[df["attack_category"] == "Benign"].sort_values("timestamp")
    b_cut = int(len(benign) * 0.7)
    b_tr, b_te = benign.iloc[:b_cut], benign.iloc[b_cut:]
    attack_cats = sorted(c for c in df["attack_category"].unique() if c != "Benign")

    for tag, cols in [("rf_all_14", RF_FEATURES), ("mac_only_8", MAC_NO_CHANNEL_FEATURES)]:
        loao = {}
        for hold_cat in attack_cats:
            tr_df = pd.concat([b_tr, df[(df["attack_category"] != "Benign") & (df["attack_category"] != hold_cat)]])
            te_df = pd.concat([b_te, df[df["attack_category"] == hold_cat]])
            m = fit_xgb(tr_df[cols], tr_df["y"].to_numpy())
            p = m.predict_proba(te_df[cols])[:, 1]
            loao[hold_cat] = bin_metrics(te_df["y"].to_numpy(), (p >= 0.5).astype(int), p)
        out["leave_one_attack_out"][tag] = loao

    # 3. Unsupervised Isolation Forest (ZERO labels — trained on early 70% of Benign ONLY)
    for tag, cols in [("rf_all_14", RF_FEATURES), ("mac_only_8", MAC_NO_CHANNEL_FEATURES)]:
        iso = IsolationForest(n_estimators=200, contamination="auto", random_state=42, n_jobs=-1)
        iso.fit(b_tr[cols])
        te_all = pd.concat([b_te, df[df["attack_category"] != "Benign"]])
        scores = -iso.decision_function(te_all[cols])  # higher = more anomalous
        preds = (iso.predict(te_all[cols]) == -1).astype(int)
        out["models"][f"iforest_label_free_{tag}"] = bin_metrics(te_all["y"].to_numpy(), preds, scores)

    # 4. Multi-class (6 categories) — note: reflects day-block separation honestly!
    cats_sorted = sorted(df["attack_category"].unique())
    cat_to_idx = {c: i for i, c in enumerate(cats_sorted)}
    ym = df["attack_category"].map(cat_to_idx).to_numpy()
    X_tr, X_te, y_tr, y_te = train_test_split(df[RF_FEATURES], ym, test_size=0.25, stratify=ym, random_state=42)
    mm = xgb.XGBClassifier(n_estimators=200, max_depth=5, learning_rate=0.07, random_state=42, n_jobs=-1, eval_metric="mlogloss")
    mm.fit(X_tr, y_tr)
    out["multiclass_macro_f1"]["rf_all_14_stratified"] = round(float(f1_score(y_te, mm.predict(X_te), average="macro")), 4)

    # Check UE-disjoint split (train UEs != test UEs where possible)
    # Note: show UE overlap / distribution per category
    out["ue_counts_by_category"] = {
        cat: {str(int(u)): int(n) for u, n in g["ue_id"].value_counts().items()}
        for cat, g in df.groupby("attack_category")
    }
    return out


def eval_network_flows() -> dict:
    csv_path = ROOT / "Network_Dataset.csv"
    # Reproducible 200k stratified-like stream sample (seed=42) keeping full counts
    rng = np.random.default_rng(42)
    total = 0
    cat_counts = {}
    samples = []
    use_cols = FLOW_NUM_FEATURES + ["proto", "conn_state", "attack_category", "traffic_type"]

    for chunk in pd.read_csv(csv_path, usecols=use_cols, chunksize=150000, low_memory=False):
        total += len(chunk)
        for k, v in chunk["attack_category"].value_counts(dropna=False).items():
            sk = str(k)
            cat_counts[sk] = cat_counts.get(sk, 0) + int(v)
        # Keep ~12% randomly so final sample ~207k rows across the full file
        keep = rng.random(len(chunk)) < 0.12
        if keep.any():
            samples.append(chunk.loc[keep].copy())

    df = pd.concat(samples, ignore_index=True)
    for col in FLOW_NUM_FEATURES:
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)
    # One-hot low-cardinality protocol & connection state (behavioral only, NO IPs/ports/UID!)
    df_feat = pd.get_dummies(df[FLOW_NUM_FEATURES + ["proto", "conn_state"]], columns=["proto", "conn_state"], dtype=np.float32)
    y = df["traffic_type"].astype(int).to_numpy()
    cats = df["attack_category"].astype(str).to_numpy()

    out = {
        "total_rows_in_file": int(total),
        "sample_rows": int(len(df)),
        "categories_full_file": cat_counts,
        "feature_count": int(df_feat.shape[1]),
        "excluded_leaky_columns": ["uid", "src_ip", "src_port", "dst_ip", "dst_port", "history"],
        "models": {},
        "leave_one_attack_out": {},
    }

    X_tr, X_te, y_tr, y_te = train_test_split(df_feat, y, test_size=0.25, stratify=cats, random_state=42)
    m = fit_xgb(X_tr, y_tr)
    p = m.predict_proba(X_te)[:, 1]
    out["models"]["xgb_behavioral_stratified"] = bin_metrics(y_te, (p >= 0.5).astype(int), p)

    # Leave-one-attack-category-out (benign split 70/30)
    ben_idx = np.where(cats == "benign")[0]
    rng.shuffle(ben_idx)
    b_cut = int(len(ben_idx) * 0.7)
    b_tr, b_te = ben_idx[:b_cut], ben_idx[b_cut:]
    for hold_cat in sorted(c for c in np.unique(cats) if c != "benign"):
        tr_idx = np.concatenate([b_tr, np.where((cats != "benign") & (cats != hold_cat))[0]])
        te_idx = np.concatenate([b_te, np.where(cats == hold_cat)[0]])
        mh = fit_xgb(df_feat.iloc[tr_idx], y[tr_idx])
        ph = mh.predict_proba(df_feat.iloc[te_idx])[:, 1]
        out["leave_one_attack_out"][hold_cat] = bin_metrics(y[te_idx], (ph >= 0.5).astype(int), ph)

    # Unsupervised Isolation Forest (ZERO labels, trained on Benign flows only)
    iso = IsolationForest(n_estimators=150, max_samples=10000, contamination="auto", random_state=42, n_jobs=-1)
    iso.fit(df_feat.iloc[b_tr])
    te_idx = np.concatenate([b_te, np.where(cats != "benign")[0]])
    scores = -iso.decision_function(df_feat.iloc[te_idx])
    preds = (iso.predict(df_feat.iloc[te_idx]) == -1).astype(int)
    out["models"]["iforest_label_free_behavioral"] = bin_metrics(y[te_idx], preds, scores)
    return out


def main():
    print("Evaluating Lower_Layer_Data.db (5G OAI + USRP SDR RF/MAC)...")
    ll = eval_lower_layer()
    print("Evaluating Network_Dataset.csv (5G O-RAN Zeek flows)...")
    nf = eval_network_flows()

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset_name": "NetsLab-5GORAN-IDD (OpenAirInterface 5G + USRP SDRs)",
        "note": "Real measured 5G RF/MAC & flow data with ground-truth cyber/traffic attack labels (NOT natural tower hardware faults).",
        "lower_layer": ll,
        "network_flows": nf,
    }
    (OUT_DIR / "5g_oran_metrics.json").write_text(json.dumps(report, indent=1), encoding="utf-8")

    # Write clean markdown report
    L = [
        "# Real 5G O-RAN Evaluation (NetsLab-5GORAN-IDD)",
        "",
        f"Generated {report['generated_at']} by `evaluation/evaluate_5g_oran.py`.",
        "",
        "> Earlier baseline: one XGBoost per layer on a random split, where identical flows can fall in both training and test. It is not the served model. For `oran_5g_flow_ids v3` see [5G_MODEL_ARENA.md](5G_MODEL_ARENA.md).",
        "",
        "## Dataset Provenance",
        f"- **Lower Layer (`Lower_Layer_Data.db`)**: {ll['rows']:,} rows, {ll['duplicates']} duplicates, {ll['date_min']} -> {ll['date_max']}, 1s step (sub-second during DDoS), {ll['unique_cells']} gNB cell, {ll['unique_ues']} UEs.",
        f"- **Real measured RF/MAC KPIs (ZERO synthesis)**: `{', '.join(ll['rf_features'])}`.",
        f"- **Network Flows (`Network_Dataset.csv`)**: {nf['total_rows_in_file']:,} rows (evaluated on reproducible {nf['sample_rows']:,}-row sample, seed=42), {nf['feature_count']} behavioral features.",
        "- **Labels**: Real ground-truth **cyber/traffic attack labels** (`Benign`, `DoS`, `DDoS`, `Probe`, `BruteForce`, `Web Attacks`) — **NOT** natural hardware faults or operator trouble tickets.",
        "- **Leakage prevention**: Dropped `timestamp`, cumulative `dlBytes`/`ulBytes`, `ue_id`, `cellid`, `rnti`, `pmi`, `uid`, `src_ip`, `src_port`, `dst_ip`, `dst_port`, `history`.",
        "- **Important caveat**: Each attack category in `Lower_Layer_Data.db` was captured on a separate day block (Probe Jun 25, BruteForce Jun 27, Web Jun 30, DDoS Jul 1). Stratified results can partly reflect per-day radio channel shift; **Leave-One-Attack-Out** and **MAC-only (no RSRP/SINR)** are the stricter tests.",
        "",
        "## 1. Lower Layer (5G RF/MAC) — Summary",
        "| Test | Features | n | Precision | Recall | F1 | ROC-AUC | PR-AUC |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for k, m in ll["models"].items():
        feat_lbl = "8 MAC" if "mac_only_8" in k else "14 RF"
        L.append(f"| {k} | {feat_lbl} | {m['n']:,} | {m['precision']:.3f} | {m['recall']:.3f} | {m['f1']:.3f} | {m.get('roc_auc','-')} | {m.get('pr_auc','-')} |")

    L += ["", f"- Multi-class 6-category macro-F1 (stratified, 14 RF features — reflects day blocks!): **{ll['multiclass_macro_f1']['rf_all_14_stratified']:.3f}**", "",
          "### Leave-One-Attack-Category-Out (Benign split chronologically 70/30)",
          "| Held-out attack | RF-14 F1 / ROC-AUC / PR-AUC | MAC-8 (no RSRP/SINR) F1 / ROC-AUC / PR-AUC |",
          "|---|---|---|"]
    for cat in sorted(ll["leave_one_attack_out"]["rf_all_14"]):
        a = ll["leave_one_attack_out"]["rf_all_14"][cat]
        b = ll["leave_one_attack_out"]["mac_only_8"][cat]
        L.append(f"| {cat} | {a['f1']:.3f} / {a['roc_auc']:.3f} / {a['pr_auc']:.3f} | {b['f1']:.3f} / {b['roc_auc']:.3f} / {b['pr_auc']:.3f} |")

    L += ["", "## 2. Network Flows (`Network_Dataset.csv`, behavioral only — NO IPs/ports/UID)",
          "| Test | n | Precision | Recall | F1 | ROC-AUC | PR-AUC |",
          "|---|---|---|---|---|---|---|"]
    for k, m in nf["models"].items():
        L.append(f"| {k} | {m['n']:,} | {m['precision']:.3f} | {m['recall']:.3f} | {m['f1']:.3f} | {m.get('roc_auc','-')} | {m.get('pr_auc','-')} |")

    L += ["", "### Network Flows — Leave-One-Attack-Category-Out",
          "| Held-out attack | n | Precision | Recall | F1 | ROC-AUC | PR-AUC |",
          "|---|---|---|---|---|---|---|"]
    for cat, m in nf["leave_one_attack_out"].items():
        L.append(f"| {cat} | {m['n']:,} | {m['precision']:.3f} | {m['recall']:.3f} | {m['f1']:.3f} | {m['roc_auc']:.3f} | {m['pr_auc']:.3f} |")

    md = "\n".join(L) + "\n"
    (OUT_DIR / "5G_ORAN_REPORT.md").write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
