"""
Honest Feature Ablation on NetsLab-5GORAN-IDD (Network_Dataset.csv).

Tests whether REAL unused non-leaky Zeek behavioral columns (`service`, `history`)
and engineered flow ratios (`bytes_per_pkt`, `pkts_per_sec`, asymmetry ratios)
genuinely reduce the 29.5% label-collision ceiling and improve `bruteforce` F1
WITHOUT using ANY identifiers (`uid`, `src_ip`, `dst_ip`, `src_port`, `dst_port`).

Writes:
  - evaluation/results/5g_feature_ablation.json
  - evaluation/results/5G_FEATURE_ABLATION.md
"""

import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, classification_report, f1_score, roc_auc_score

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "evaluation"))
from train_5g_model import (  # noqa: E402
    CLASSES,
    CONN_STATES,
    FLOW_NUM_FEATURES,
    PROTO_VALUES,
    featurize,
    split_by_pattern,
)

OUT = ROOT / "evaluation" / "results"
OUT.mkdir(parents=True, exist_ok=True)


def add_service(X: pd.DataFrame, df: pd.DataFrame, top_services: list[str]) -> pd.DataFrame:
    out = X.copy()
    svc = df["service"].astype(str).str.lower().str.strip()
    for s in top_services:
        safe = "".join(ch if ch.isalnum() else "_" for ch in s).strip("_") or "dash"
        out[f"svc_{safe}"] = (svc == s).astype(np.float32)
    out["svc_other"] = (~svc.isin(top_services)).astype(np.float32)
    return out


def add_ratios(X: pd.DataFrame) -> pd.DataFrame:
    out = X.copy()
    eps = 1e-6
    dur = np.maximum(out["duration"].to_numpy(dtype=np.float64), eps)
    sb = out["src_bytes"].to_numpy(dtype=np.float64)
    db = out["dst_bytes"].to_numpy(dtype=np.float64)
    sp = out["src_pkts"].to_numpy(dtype=np.float64)
    dp = out["dst_pkts"].to_numpy(dtype=np.float64)
    sip = out["src_ip_bytes"].to_numpy(dtype=np.float64)
    dip = out["dst_ip_bytes"].to_numpy(dtype=np.float64)

    out["src_bpp"] = (sb / np.maximum(sp, 1.0)).astype(np.float32)
    out["dst_bpp"] = (db / np.maximum(dp, 1.0)).astype(np.float32)
    out["src_ip_overhead"] = (sip - sb).clip(min=0.0).astype(np.float32)
    out["dst_ip_overhead"] = (dip - db).clip(min=0.0).astype(np.float32)
    out["bytes_per_sec"] = ((sb + db) / dur).clip(max=1e10).astype(np.float32)
    out["pkts_per_sec"] = ((sp + dp) / dur).clip(max=1e8).astype(np.float32)
    out["byte_asym"] = ((sb - db) / np.maximum(sb + db, 1.0)).astype(np.float32)
    out["pkt_asym"] = ((sp - dp) / np.maximum(sp + dp, 1.0)).astype(np.float32)
    return out


def add_history(X: pd.DataFrame, df: pd.DataFrame, top_hist: list[str]) -> pd.DataFrame:
    out = X.copy()
    h = df["history"].astype(str).str.strip()
    out["hist_len"] = h.str.len().astype(np.float32)
    # Behavioral TCP flag counts (pure protocol state machine, zero IP/port/UID)
    for flag, col in (("S", "h_syn_o"), ("s", "h_syn_r"), ("A", "h_ack_o"), ("a", "h_ack_r"),
                      ("F", "h_fin_o"), ("f", "h_fin_r"), ("R", "h_rst_o"), ("r", "h_rst_r"),
                      ("D", "h_data_o"), ("d", "h_data_r")):
        out[col] = h.str.count(flag).astype(np.float32)
    for pat in top_hist:
        safe = "".join(ch if ch.isalnum() else "_" for ch in pat).strip("_") or "empty"
        out[f"hist_{safe}"] = (h == pat).astype(np.float32)
    return out


def tune_thr(y_val, p_val, max_fpr=0.05):
    ben = p_val[y_val == 0]
    for thr in np.linspace(0.05, 0.95, 181):
        if float((ben >= thr).mean()) <= max_fpr:
            return float(thr)
    return 0.95


def eval_variant(name: str, X: pd.DataFrame, y_bin: np.ndarray, y_mul: np.ndarray, seed: int = 42) -> dict:
    groups = pd.util.hash_pandas_object(X, index=False).to_numpy()
    n_distinct = int(len(np.unique(groups)))
    ls = pd.DataFrame({"g": groups, "y": y_mul}).groupby("g")["y"].transform("nunique").to_numpy()
    n_coll = int((ls > 1).sum())

    # Deduplicated 60/20/20 split using THIS feature set's patterns (zero overlap!)
    idx_tr, idx_va, idx_te = split_by_pattern(groups, y_mul, (0.6, 0.2, 0.2), seed=seed)
    assert not np.isin(groups[idx_te], groups[idx_tr]).any()

    t0 = time.perf_counter()
    bin_clf = lgb.LGBMClassifier(
        n_estimators=240, num_leaves=48, learning_rate=0.07, subsample=0.8,
        colsample_bytree=0.8, class_weight="balanced", random_state=seed, verbose=-1, n_jobs=-1,
    )
    bin_clf.fit(X.iloc[idx_tr], y_bin[idx_tr])
    vp = bin_clf.predict_proba(X.iloc[idx_va])[:, 1]
    tp = bin_clf.predict_proba(X.iloc[idx_te])[:, 1]
    thr = tune_thr(y_bin[idx_va], vp, 0.05)
    pred = (tp >= thr).astype(int)
    f1p = float(f1_score(y_bin[idx_te], pred, zero_division=0))
    f1n = float(f1_score(y_bin[idx_te], pred, pos_label=0, zero_division=0))
    fpr = float(pred[y_bin[idx_te] == 0].mean())
    rec = float(pred[y_bin[idx_te] == 1].mean())
    auc = float(roc_auc_score(y_bin[idx_te], tp))
    prauc = float(average_precision_score(y_bin[idx_te], tp))

    mul_clf = lgb.LGBMClassifier(
        n_estimators=220, num_leaves=48, learning_rate=0.07, subsample=0.8,
        colsample_bytree=0.8, class_weight="balanced", random_state=seed, verbose=-1, n_jobs=-1,
    )
    mul_clf.fit(X.iloc[idx_tr], y_mul[idx_tr])
    rep = classification_report(y_mul[idx_te], mul_clf.predict(X.iloc[idx_te]), target_names=CLASSES, output_dict=True, zero_division=0)
    dt = time.perf_counter() - t0

    res = {
        "variant": name,
        "n_features": int(X.shape[1]),
        "distinct_patterns": n_distinct,
        "collision_rows": n_coll,
        "collision_pct": round(100.0 * n_coll / len(X), 2),
        "bin_roc_auc": round(auc, 5),
        "bin_pr_auc": round(prauc, 5),
        "bin_macro_f1": round(0.5 * (f1p + f1n), 4),
        "bin_benign_f1": round(f1n, 4),
        "bin_recall": round(rec, 4),
        "bin_fpr": round(fpr, 4),
        "bin_thr_val": round(thr, 3),
        "mul_macro_f1": round(float(rep["macro avg"]["f1-score"]), 4),
        "mul_weighted_f1": round(float(rep["weighted avg"]["f1-score"]), 4),
        "mul_bruteforce_f1": round(float(rep["bruteforce"]["f1-score"]), 4),
        "mul_benign_f1": round(float(rep["benign"]["f1-score"]), 4),
        "mul_ddos_f1": round(float(rep["ddos"]["f1-score"]), 4),
        "mul_dos_f1": round(float(rep["dos"]["f1-score"]), 4),
        "mul_probe_f1": round(float(rep["probe"]["f1-score"]), 4),
        "mul_web_f1": round(float(rep["web"]["f1-score"]), 4),
        "elapsed_sec": round(dt, 1),
    }
    print(
        f"  [{name:26}] feats={res['n_features']:2d} coll={res['collision_pct']:5.2f}% | "
        f"AUC={auc:.5f} BinMF1={res['bin_macro_f1']:.4f} Rec={rec:.4f} FPR={fpr:.4f} | "
        f"6ClsMF1={res['mul_macro_f1']:.4f} BF={res['mul_bruteforce_f1']:.4f} ({dt:.1f}s)"
    )
    return res


def main():
    use_cols = FLOW_NUM_FEATURES + ["proto", "conn_state", "service", "history", "attack_category", "traffic_type"]
    rng = np.random.default_rng(42)
    chunks = []
    for ch in pd.read_csv(ROOT / "Network_Dataset.csv", usecols=use_cols, chunksize=150000, low_memory=False):
        keep = rng.random(len(ch)) < 0.145
        if keep.any():
            chunks.append(ch.loc[keep].copy())
    df = pd.concat(chunks, ignore_index=True)
    df["attack_category"] = df["attack_category"].astype(str).str.lower().str.strip()
    df = df[df["attack_category"].isin(CLASSES)].reset_index(drop=True)
    y_bin = df["traffic_type"].astype(int).to_numpy()
    y_mul = df["attack_category"].map({c: i for i, c in enumerate(CLASSES)}).to_numpy()

    X_base = featurize(df)
    top_svcs = df["service"].astype(str).str.lower().str.strip().value_counts().head(10).index.tolist()
    top_hist = df["history"].astype(str).str.strip().value_counts().head(18).index.tolist()

    X_svc = add_service(X_base, df, top_svcs)
    X_svc_rat = add_ratios(X_svc)
    X_full = add_history(X_svc_rat, df, top_hist)

    print(f"Testing 4 real non-leaky feature sets on {len(df):,} rows (top_svcs={top_svcs})...")
    rows = [
        eval_variant("1_v3_baseline_31", X_base, y_bin, y_mul),
        eval_variant("2_plus_service", X_svc, y_bin, y_mul),
        eval_variant("3_plus_service_ratios", X_svc_rat, y_bin, y_mul),
        eval_variant("4_plus_svc_ratios_history", X_full, y_bin, y_mul),
    ]

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "sample_rows": int(len(df)),
        "top_services": top_svcs,
        "top_history_patterns": top_hist,
        "leakage_free": True,
        "dropped_columns": ["uid", "src_ip", "src_port", "dst_ip", "dst_port"],
        "results": rows,
    }
    (OUT / "5g_feature_ablation.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    L = [
        "# 5G O-RAN Feature Ablation (`service`, Flow Ratios, TCP `history`)",
        "",
        f"Generated {report['generated_at']} on `{len(df):,}` sampled rows (`seed=42`, pattern-disjoint 60/20/20 split per variant, ZERO IPs/ports/UIDs).",
        "",
        "| Feature Set | #Feats | Collisions (%) | Bin ROC-AUC | Bin Macro F1 | Recall | FPR | 6-Class Macro F1 | BruteForce F1 | Benign F1 |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        L.append(
            f"| **{r['variant']}** | {r['n_features']} | **{r['collision_pct']:.2f}%** | {r['bin_roc_auc']:.5f} | "
            f"{r['bin_macro_f1']:.4f} | {r['bin_recall']:.4f} | {r['bin_fpr']:.4f} | **{r['mul_macro_f1']:.4f}** | "
            f"**{r['mul_bruteforce_f1']:.4f}** | {r['mul_benign_f1']:.4f} |"
        )
    L += [
        "",
        f"- **Note:** `history` is Zeek's pure TCP/protocol state-machine string (e.g., `Sh`, `Sr`, `ADt`); no IP, port, or `uid` is used.",
        f"- **Top services captured:** `{', '.join(top_svcs)}`.",
    ]
    md = "\n".join(L) + "\n"
    (OUT / "5G_FEATURE_ABLATION.md").write_text(md, encoding="utf-8")
    print("\n" + md)


if __name__ == "__main__":
    main()
