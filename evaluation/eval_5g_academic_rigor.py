"""
Academic Rigor Evaluation Suite for 5G O-RAN Flow IDS (NetsLab-5GORAN-IDD).

Addresses key peer-review / thesis-defense critiques rigorously & honestly:
  1. Strict 4-way deduplicated split (50% train / 15% val_thr / 15% promo_holdout / 20% final_test):
     - Identical 31-feature flow patterns NEVER cross any split boundary.
     - val_thr tunes thresholds ONLY; promo_holdout is decoupled for gate checks;
       final_test is evaluated ONCE at the end.
  2. Multi-seed stability (3 seeds: 42, 123, 2026) -> mean +/- SD for 6 families + SoftVoting_Ensemble.
  3. Formal paired significance tests on final_test (seed=42):
     - Fast exact DeLong test for paired ROC-AUC difference (Ensemble vs each single model).
     - Paired McNemar test (continuity-corrected chi2 / exact binomial) on binary predictions.
     - 1,000-resample stratified bootstrap 95% CIs on ROC-AUC, Macro F1, Benign F1, and delta.
  4. Realistic base-rate prevalence analysis (0.1% / 1% / 5% / 10% / 50% / 90% attack share)
     across strict operating points tuned on val_thr: FPR <= 5%, <= 1%, <= 0.5%.
  5. Full 1.72M scaling learning curve (reads ALL 1,723,817 rows of Network_Dataset.csv,
     reports exact global duplicate/collision stats, evaluates 50k -> 150k -> 250k -> 500k -> 1M -> FULL
     on a fixed pattern-disjoint held-out test set).
  6. XAI faithfulness (Deletion & Insertion AUC, lower deletion / higher insertion = better)
     comparing TreeSHAP (XGB, LGB, Cat), MLP Grad*Input, raw Ensemble mix, L1-normalized Ensemble mix,
     and Random baseline on 300 random final_test flows.
  7. Adversarial evasion robustness (bidirectional jitter +/-10/25/50% and realistic one-sided
     attack padding +10/+25/+50/+100% on flow duration/bytes/packet counts).

Outputs:
  - evaluation/results/5g_academic_rigor.json
  - evaluation/results/5G_ACADEMIC_RIGOR.md
Does NOT touch fastapi_app/oran5g_model/ or any live serving files.
"""

import json
import math
import os
import sys
import time
import warnings
from datetime import datetime, timezone
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import lightgbm as lgb
import numpy as np
import pandas as pd
import xgboost as xgb
from catboost import CatBoostClassifier, Pool
from scipy import stats as sp_stats
from sklearn.exceptions import ConvergenceWarning
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "evaluation"))
from train_5g_model import (  # noqa: E402
    CLASSES,
    CONN_STATES,
    ENSEMBLE_MEMBERS,
    FLOW_NUM_FEATURES,
    PROTO_VALUES,
    SKEWED_COLS,
    featurize,
    log_scale_copy,
    split_by_pattern,
)

OUT_DIR = ROOT / "evaluation" / "results"
OUT_DIR.mkdir(parents=True, exist_ok=True)
SEEDS = [42, 123, 2026]
PREVALENCES = [0.001, 0.01, 0.05, 0.10, 0.50, 0.90]
FPR_CAPS = [0.05, 0.01, 0.005]
EVASION_COLS = [
    "duration", "src_bytes", "dst_bytes",
    "src_pkts", "src_ip_bytes", "dst_pkts", "dst_ip_bytes",
]


def tune_thr_fpr(y_true: np.ndarray, y_prob: np.ndarray, max_fpr: float) -> float:
    """Lowest threshold (max recall) whose validation benign FPR <= max_fpr."""
    benign = y_prob[y_true == 0]
    for thr in np.linspace(0.01, 0.999, 990):
        if float((benign >= thr).mean()) <= max_fpr:
            return round(float(thr), 4)
    return 0.999


def bin_metrics(y_true: np.ndarray, y_prob: np.ndarray, thr: float) -> dict:
    pred = (y_prob >= thr).astype(np.int32)
    f1_pos = float(f1_score(y_true, pred, zero_division=0))
    f1_neg = float(f1_score(y_true, pred, pos_label=0, zero_division=0))
    fpr = float(pred[y_true == 0].mean()) if (y_true == 0).any() else 0.0
    rec = float(pred[y_true == 1].mean()) if (y_true == 1).any() else 0.0
    return {
        "n": int(len(y_true)),
        "threshold": round(float(thr), 4),
        "roc_auc": round(float(roc_auc_score(y_true, y_prob)), 5),
        "pr_auc": round(float(average_precision_score(y_true, y_prob)), 5),
        "macro_f1": round(0.5 * (f1_pos + f1_neg), 5),
        "attack_f1": round(f1_pos, 5),
        "benign_f1": round(f1_neg, 5),
        "precision": round(float(precision_score(y_true, pred, zero_division=0)), 5),
        "recall": round(rec, 5),
        "fpr": round(fpr, 5),
    }


def prevalence_table(rec: float, fpr: float) -> list[dict]:
    rows = []
    for p in PREVALENCES:
        tp = rec * p
        fp = fpr * (1.0 - p)
        fn = (1.0 - rec) * p
        prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        f1 = (2 * prec * rec) / (prec + rec) if (prec + rec) > 0 else 0.0
        rows.append({
            "attack_prevalence": p,
            "expected_precision": round(prec, 4),
            "expected_attack_f1": round(f1, 4),
            "false_alerts_per_1k_flows": round(fp * 1000.0, 2),
            "total_alerts_per_1k_flows": round((tp + fp) * 1000.0, 2),
            "missed_attacks_per_1k_flows": round(fn * 1000.0, 2),
        })
    return rows


# Fast exact DeLong test (Sun & Xu, 2014, IEEE Signal Processing Letters)
def _compute_midrank(x: np.ndarray) -> np.ndarray:
    J = np.argsort(x)
    Z = x[J]
    N = len(x)
    T = np.zeros(N, dtype=np.float64)
    i = 0
    while i < N:
        j = i
        while j < N and Z[j] == Z[i]:
            j += 1
        T[i:j] = 0.5 * (i + j - 1) + 1
        i = j
    T2 = np.empty(N, dtype=np.float64)
    T2[J] = T
    return T2


def _fast_delong(preds_sorted: np.ndarray, label_1_count: int):
    m = label_1_count
    n = preds_sorted.shape[1] - m
    pos = preds_sorted[:, :m]
    neg = preds_sorted[:, m:]
    k = preds_sorted.shape[0]
    tx = np.empty([k, m], dtype=np.float64)
    ty = np.empty([k, n], dtype=np.float64)
    tz = np.empty([k, m + n], dtype=np.float64)
    for r in range(k):
        tx[r, :] = _compute_midrank(pos[r, :])
        ty[r, :] = _compute_midrank(neg[r, :])
        tz[r, :] = _compute_midrank(preds_sorted[r, :])
    aucs = tz[:, :m].sum(axis=1) / (m * n) - (m + 1.0) / (2.0 * n)
    v01 = (tz[:, :m] - tx) / n
    v10 = 1.0 - (tz[:, m:] - ty) / m
    sx = np.cov(v01)
    sy = np.cov(v10)
    return aucs, sx / m + sy / n


def delong_paired_test(y_true: np.ndarray, p_a: np.ndarray, p_b: np.ndarray) -> dict:
    order = np.argsort(-y_true)  # positives (1) first
    m = int((y_true == 1).sum())
    stacked = np.vstack([p_a[order], p_b[order]])
    aucs, cov = _fast_delong(stacked, m)
    diff = float(aucs[0] - aucs[1])
    var = float(cov[0, 0] + cov[1, 1] - 2.0 * cov[0, 1])
    if var <= 0:
        return {"auc_a": round(float(aucs[0]), 5), "auc_b": round(float(aucs[1]), 5), "diff": round(diff, 5), "se": 0.0, "z": 0.0, "p_value": 1.0}
    se = math.sqrt(var)
    z = diff / se
    p_val = float(2.0 * sp_stats.norm.sf(abs(z)))
    return {
        "auc_a": round(float(aucs[0]), 5),
        "auc_b": round(float(aucs[1]), 5),
        "diff": round(diff, 5),
        "ci95": [round(diff - 1.96 * se, 5), round(diff + 1.96 * se, 5)],
        "se": round(se, 5),
        "z": round(z, 3),
        "p_value": float(f"{p_val:.3e}"),
        "significant_0_05": bool(p_val < 0.05),
    }


def mcnemar_test(y_true: np.ndarray, pred_a: np.ndarray, pred_b: np.ndarray) -> dict:
    ok_a = (pred_a == y_true)
    ok_b = (pred_b == y_true)
    b = int((ok_a & ~ok_b).sum())  # A right, B wrong
    c = int((~ok_a & ok_b).sum())  # A wrong, B right
    n_disc = b + c
    if n_disc == 0:
        return {"a_only_right": 0, "b_only_right": 0, "p_value": 1.0, "method": "none", "significant_0_05": False}
    if n_disc < 25:
        p_val = float(sp_stats.binomtest(b, n_disc, 0.5).pvalue)
        method = "exact_binomial"
        stat = None
    else:
        stat = (abs(b - c) - 1.0) ** 2 / n_disc
        p_val = float(sp_stats.chi2.sf(stat, 1))
        method = "chi2_yates"
    return {
        "a_only_right": b,
        "b_only_right": c,
        "chi2": round(float(stat), 3) if stat is not None else None,
        "p_value": float(f"{p_val:.3e}"),
        "method": method,
        "significant_0_05": bool(p_val < 0.05),
    }


def bootstrap_ci(y_true: np.ndarray, p_a: np.ndarray, thr_a: float, p_b: np.ndarray = None, thr_b: float = None, n_boot: int = 1000, seed: int = 42) -> dict:
    rng = np.random.default_rng(seed)
    pos_idx = np.where(y_true == 1)[0]
    neg_idx = np.where(y_true == 0)[0]
    pred_a = (p_a >= thr_a).astype(np.int32)
    pred_b = (p_b >= thr_b).astype(np.int32) if (p_b is not None and thr_b is not None) else None

    mf1_a, bf1_a, rec_a, fpr_a, d_mf1 = [], [], [], [], []
    for _ in range(n_boot):
        idx = np.concatenate([
            rng.choice(pos_idx, size=len(pos_idx), replace=True),
            rng.choice(neg_idx, size=len(neg_idx), replace=True),
        ])
        yt = y_true[idx]
        pa = pred_a[idx]
        tp = float(((yt == 1) & (pa == 1)).sum())
        fp = float(((yt == 0) & (pa == 1)).sum())
        fn = float(((yt == 1) & (pa == 0)).sum())
        tn = float(((yt == 0) & (pa == 0)).sum())
        f1p = (2 * tp) / (2 * tp + fp + fn) if (2 * tp + fp + fn) else 0.0
        f1n = (2 * tn) / (2 * tn + fp + fn) if (2 * tn + fp + fn) else 0.0
        mf = 0.5 * (f1p + f1n)
        mf1_a.append(mf)
        bf1_a.append(f1n)
        rec_a.append(tp / (tp + fn) if (tp + fn) else 0.0)
        fpr_a.append(fp / (fp + tn) if (fp + tn) else 0.0)
        if pred_b is not None:
            pb = pred_b[idx]
            tpb = float(((yt == 1) & (pb == 1)).sum())
            fpb = float(((yt == 0) & (pb == 1)).sum())
            fnb = float(((yt == 1) & (pb == 0)).sum())
            tnb = float(((yt == 0) & (pb == 0)).sum())
            f1pb = (2 * tpb) / (2 * tpb + fpb + fnb) if (2 * tpb + fpb + fnb) else 0.0
            f1nb = (2 * tnb) / (2 * tnb + fpb + fnb) if (2 * tnb + fpb + fnb) else 0.0
            d_mf1.append(mf - 0.5 * (f1pb + f1nb))

    def _q(arr):
        return [round(float(np.percentile(arr, 2.5)), 5), round(float(np.percentile(arr, 97.5)), 5)]

    out = {"macro_f1_ci95": _q(mf1_a), "benign_f1_ci95": _q(bf1_a), "recall_ci95": _q(rec_a), "fpr_ci95": _q(fpr_a)}
    if d_mf1:
        out["delta_macro_f1_ci95"] = _q(d_mf1)
        out["delta_significant_0_05"] = bool(_q(d_mf1)[0] > 0 or _q(d_mf1)[1] < 0)
    return out


def make_models(seed: int, spw: float):
    return {
        "LogisticRegression": ("scaled", Pipeline([
            ("scaler", StandardScaler()),
            ("clf", LogisticRegression(max_iter=500, class_weight="balanced", C=1.0, random_state=seed)),
        ])),
        "MLP_NeuralNet": ("scaled", Pipeline([
            ("scaler", StandardScaler()),
            ("clf", MLPClassifier(
                hidden_layer_sizes=(64, 32), activation="relu",
                max_iter=200, early_stopping=True, n_iter_no_change=12,
                learning_rate_init=1e-3, alpha=1e-4, batch_size=512, random_state=seed,
            )),
        ])),
        "XGBoost": ("raw", xgb.XGBClassifier(
            n_estimators=220, max_depth=6, learning_rate=0.07, subsample=0.8,
            colsample_bytree=0.8, scale_pos_weight=spw, eval_metric="logloss",
            tree_method="hist", random_state=seed, n_jobs=-1,
        )),
        "LightGBM": ("raw", lgb.LGBMClassifier(
            n_estimators=240, num_leaves=48, learning_rate=0.07, subsample=0.8,
            colsample_bytree=0.8, class_weight="balanced", random_state=seed, verbose=-1, n_jobs=-1,
        )),
        "CatBoost": ("raw", CatBoostClassifier(
            iterations=260, depth=6, learning_rate=0.08, auto_class_weights="Balanced",
            random_seed=seed, verbose=0, thread_count=-1, allow_writing_files=False,
        )),
    }


def _mlp_prob_and_grad_x_input(mlp_pipe: Pipeline, Xs: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    scaler = mlp_pipe.named_steps["scaler"]
    clf = mlp_pipe.named_steps["clf"]
    scale = np.where(scaler.scale_ == 0, 1.0, scaler.scale_)
    x0 = (Xs.astype(np.float64) - scaler.mean_) / scale
    acts = [x0]
    pre_acts = []
    h = x0
    n_layers = len(clf.coefs_)
    for i, (W, b) in enumerate(zip(clf.coefs_, clf.intercepts_)):
        z = h @ W + b
        pre_acts.append(z)
        h = np.maximum(0.0, z) if i < n_layers - 1 else z
        acts.append(h)
    prob = 1.0 / (1.0 + np.exp(-np.clip(h[:, 0], -40.0, 40.0)))
    # Backprop logit wrt standardized input x0
    g = np.ones((len(Xs), 1), dtype=np.float64)
    for i in range(n_layers - 1, -1, -1):
        W = clf.coefs_[i]
        g = g @ W.T
        if i > 0:
            g = g * (pre_acts[i - 1] > 0.0)
    return prob, g * x0


def _l1_norm(mat: np.ndarray) -> np.ndarray:
    denom = np.sum(np.abs(mat), axis=1, keepdims=True)
    return mat / np.where(denom == 0, 1.0, denom)


def _ens_prob(fitted: dict, X_df: pd.DataFrame, Xs: np.ndarray) -> np.ndarray:
    votes = []
    for m in ENSEMBLE_MEMBERS:
        mode, mdl = fitted[m]
        votes.append(mdl.predict_proba(Xs if mode == "scaled" else X_df)[:, 1])
    return np.mean(votes, axis=0)


def eval_xai_faithfulness(fitted: dict, X_tr: pd.DataFrame, X_sub: pd.DataFrame, Xs_sub: np.ndarray, seed: int = 42) -> dict:
    """Deletion & Insertion AUC on 300 random final_test flows using training medians as baseline."""
    fnames = list(X_tr.columns)
    n_feat = len(fnames)
    baseline_raw = X_tr.median(axis=0).to_numpy(dtype=np.float32)
    baseline_df = pd.DataFrame(np.tile(baseline_raw, (len(X_sub), 1)), columns=fnames)
    baseline_scaled = log_scale_copy(baseline_df)

    # Exact attributions per model
    xgb_booster = fitted["XGBoost"][1].get_booster()
    sh_xgb = xgb_booster.predict(xgb.DMatrix(X_sub.to_numpy(), feature_names=fnames), pred_contribs=True)[:, :-1]
    sh_lgb = fitted["LightGBM"][1].booster_.predict(X_sub.to_numpy(), pred_contrib=True)[:, :-1]
    sh_cat = fitted["CatBoost"][1].get_feature_importance(Pool(X_sub.to_numpy()), type="ShapValues")[:, :-1]
    _, sh_mlp = _mlp_prob_and_grad_x_input(fitted["MLP_NeuralNet"][1], Xs_sub)

    raw_ens = (sh_xgb + sh_lgb + sh_cat + sh_mlp) / 4.0
    znorm_ens = (_l1_norm(sh_xgb) + _l1_norm(sh_lgb) + _l1_norm(sh_cat) + _l1_norm(sh_mlp)) / 4.0
    rng = np.random.default_rng(seed)
    rand_attr = rng.standard_normal(sh_xgb.shape)

    methods = {
        "TreeSHAP_XGB": np.abs(sh_xgb),
        "TreeSHAP_LGB": np.abs(sh_lgb),
        "TreeSHAP_Cat": np.abs(sh_cat),
        "MLP_GradXInput": np.abs(sh_mlp),
        "Ensemble_Raw_Mean": np.abs(raw_ens),
        "Ensemble_L1Norm_Mean": np.abs(znorm_ens),
        "Random_Baseline": np.abs(rand_attr),
    }

    ks = [0, 1, 2, 3, 5, 8, 12, 16, 20, 25, n_feat]
    ks_norm = np.array(ks, dtype=np.float64) / n_feat
    p_orig = _ens_prob(fitted, X_sub, Xs_sub)
    p_base = _ens_prob(fitted, baseline_df, baseline_scaled)
    # Track confidence in the originally predicted class (1 if p>=0.5 else 0)
    pred_cls = (p_orig >= 0.5).astype(np.float64)

    def _conf(probs):
        return np.where(pred_cls == 1.0, probs, 1.0 - probs)

    X_raw_np = X_sub.to_numpy(dtype=np.float32)
    results = {}
    for mname, imp in methods.items():
        order = np.argsort(-imp, axis=1)  # most important first
        del_curve, ins_curve = [], []
        for k in ks:
            # Deletion: replace top-k important features with median baseline
            Xd = X_raw_np.copy()
            Xsd = Xs_sub.copy()
            # Insertion: start from median baseline, insert top-k important features
            Xi = baseline_raw[None, :].repeat(len(X_sub), axis=0).copy()
            Xsi = baseline_scaled.copy()
            if k > 0:
                rows_idx = np.arange(len(X_sub))[:, None]
                cols_k = order[:, :k]
                Xd[rows_idx, cols_k] = baseline_raw[cols_k]
                Xsd[rows_idx, cols_k] = baseline_scaled[rows_idx, cols_k]
                Xi[rows_idx, cols_k] = X_raw_np[rows_idx, cols_k]
                Xsi[rows_idx, cols_k] = Xs_sub[rows_idx, cols_k]
            del_curve.append(float(_conf(_ens_prob(fitted, pd.DataFrame(Xd, columns=fnames), Xsd)).mean()))
            ins_curve.append(float(_conf(_ens_prob(fitted, pd.DataFrame(Xi, columns=fnames), Xsi)).mean()))
        del_auc = float(np.trapezoid(del_curve, ks_norm)) if hasattr(np, "trapezoid") else float(np.trapz(del_curve, ks_norm))
        ins_auc = float(np.trapezoid(ins_curve, ks_norm)) if hasattr(np, "trapezoid") else float(np.trapz(ins_curve, ks_norm))
        results[mname] = {
            "deletion_auc": round(del_auc, 4),
            "insertion_auc": round(ins_auc, 4),
            "ks": ks,
            "deletion_curve": [round(v, 4) for v in del_curve],
            "insertion_curve": [round(v, 4) for v in ins_curve],
        }
        print(f"  [XAI] {mname:22} del_AUC={del_auc:.4f} (lower better) | ins_AUC={ins_auc:.4f} (higher better)")
    return {
        "n_samples": int(len(X_sub)),
        "baseline": "training_median",
        "mean_orig_conf": round(float(_conf(p_orig).mean()), 4),
        "mean_base_conf": round(float(_conf(p_base).mean()), 4),
        "methods": results,
    }


def eval_evasion(fitted: dict, X_te: pd.DataFrame, y_te: np.ndarray, thr: float, seed: int = 42) -> dict:
    rng = np.random.default_rng(seed)
    base_prob = _ens_prob(fitted, X_te, log_scale_copy(X_te))
    base = bin_metrics(y_te, base_prob, thr)
    atk_mask = (y_te == 1)

    rows = [{"attack_perturbation": "clean (none)", "recall": base["recall"], "attack_f1": base["attack_f1"], "roc_auc": base["roc_auc"], "recall_drop": 0.0}]
    for eps in (0.10, 0.25, 0.50):
        Xp = X_te.copy()
        for c in EVASION_COLS:
            mult = rng.uniform(1.0 - eps, 1.0 + eps, size=int(atk_mask.sum()))
            Xp.loc[atk_mask, c] = Xp.loc[atk_mask, c].to_numpy() * mult
        pr = _ens_prob(fitted, Xp, log_scale_copy(Xp))
        m = bin_metrics(y_te, pr, thr)
        rows.append({
            "attack_perturbation": f"jitter +/-{int(eps*100)}%",
            "recall": m["recall"], "attack_f1": m["attack_f1"], "roc_auc": m["roc_auc"],
            "recall_drop": round(m["recall"] - base["recall"], 4),
        })
    for pad in (0.10, 0.25, 0.50, 1.00):
        Xp = X_te.copy()
        for c in EVASION_COLS:
            Xp.loc[atk_mask, c] = Xp.loc[atk_mask, c].to_numpy() * (1.0 + pad)
        pr = _ens_prob(fitted, Xp, log_scale_copy(Xp))
        m = bin_metrics(y_te, pr, thr)
        rows.append({
            "attack_perturbation": f"one-sided padding +{int(pad*100)}%",
            "recall": m["recall"], "attack_f1": m["attack_f1"], "roc_auc": m["roc_auc"],
            "recall_drop": round(m["recall"] - base["recall"], 4),
        })
    for r in rows:
        print(f"  [EVASION] {r['attack_perturbation']:26} rec={r['recall']:.4f} (d={r['recall_drop']:+.4f}) auc={r['roc_auc']:.4f}")
    return {"threshold": thr, "features_perturbed": EVASION_COLS, "results": rows}


def run_full_learning_curve(csv_path: Path) -> dict:
    """Loads ALL 1,723,817 rows of Network_Dataset.csv and runs a pattern-disjoint scaling curve."""
    print("\n[LEARNING CURVE] Loading FULL Network_Dataset.csv (1.72M rows)...")
    t0 = time.perf_counter()
    use_cols = FLOW_NUM_FEATURES + ["proto", "conn_state", "attack_category", "traffic_type"]
    chunks = []
    for chunk in pd.read_csv(csv_path, usecols=use_cols, chunksize=250000, low_memory=False):
        chunk["attack_category"] = chunk["attack_category"].astype(str).str.lower().str.strip()
        chunk = chunk[chunk["attack_category"].isin(CLASSES)]
        chunks.append(chunk)
    df_all = pd.concat(chunks, ignore_index=True)
    cat_to_idx = {c: i for i, c in enumerate(CLASSES)}
    X_all = featurize(df_all)
    y_bin = df_all["traffic_type"].astype(np.int8).to_numpy()
    y_mul = df_all["attack_category"].map(cat_to_idx).astype(np.int8).to_numpy()
    groups = pd.util.hash_pandas_object(X_all, index=False).to_numpy()
    del df_all, chunks

    n_total = len(X_all)
    n_distinct = int(len(np.unique(groups)))
    label_sets = pd.DataFrame({"g": groups, "y": y_mul}).groupby("g")["y"].transform("nunique").to_numpy()
    n_collisions = int((label_sets > 1).sum())
    print(f"  Loaded {n_total:,} rows in {time.perf_counter()-t0:.1f}s | distinct={n_distinct:,} | collisions={n_collisions:,} ({n_collisions/n_total:.1%})")

    # Global 68% train_pool / 12% val_thr / 20% fixed_test pattern-disjoint split
    idx_pool, idx_val, idx_te = split_by_pattern(groups, y_mul, (0.68, 0.12, 0.20), seed=42)
    assert not np.isin(groups[idx_te], groups[idx_pool]).any()
    print(f"  Global split: pool={len(idx_pool):,} | val={len(idx_val):,} | fixed_test={len(idx_te):,}")

    X_va, y_va = X_all.iloc[idx_val], y_bin[idx_val]
    X_te, y_te = X_all.iloc[idx_te], y_bin[idx_te]

    rng = np.random.default_rng(42)
    pool_perm = rng.permutation(idx_pool)
    sizes = [50000, 150000, 250000, 500000, 1000000, len(idx_pool)]
    sizes = [s for s in sizes if s <= len(idx_pool)]
    curve = []
    for sz in sizes:
        sub = pool_perm[:sz]
        X_tr, y_tr = X_all.iloc[sub], y_bin[sub]
        spw = float((y_tr == 0).sum() / max(1, (y_tr == 1).sum()))
        entry = {"train_rows": int(sz)}
        for name in ("XGBoost", "LightGBM"):
            t1 = time.perf_counter()
            if name == "XGBoost":
                mdl = xgb.XGBClassifier(
                    n_estimators=220, max_depth=6, learning_rate=0.07, subsample=0.8,
                    colsample_bytree=0.8, scale_pos_weight=spw, eval_metric="logloss",
                    tree_method="hist", random_state=42, n_jobs=-1,
                )
            else:
                mdl = lgb.LGBMClassifier(
                    n_estimators=240, num_leaves=48, learning_rate=0.07, subsample=0.8,
                    colsample_bytree=0.8, class_weight="balanced", random_state=42, verbose=-1, n_jobs=-1,
                )
            mdl.fit(X_tr, y_tr)
            dt = time.perf_counter() - t1
            vp = mdl.predict_proba(X_va)[:, 1]
            thr = tune_thr_fpr(y_va, vp, 0.05)
            tp = mdl.predict_proba(X_te)[:, 1]
            m = bin_metrics(y_te, tp, thr)
            m["train_sec"] = round(dt, 2)
            entry[name] = m
            print(f"  [CURVE n={sz:>9,}] {name:8} AUC={m['roc_auc']:.5f} PR-AUC={m['pr_auc']:.5f} MacroF1={m['macro_f1']:.4f} Rec={m['recall']:.4f} FPR={m['fpr']:.4f} ({dt:.1f}s)")
        curve.append(entry)

    return {
        "total_rows": n_total,
        "distinct_patterns": n_distinct,
        "collision_rows": n_collisions,
        "collision_share": round(n_collisions / n_total, 4),
        "val_rows": int(len(idx_val)),
        "fixed_test_rows": int(len(idx_te)),
        "test_attack_share": round(float(y_te.mean()), 4),
        "curve": curve,
    }


def main():
    t_start = time.perf_counter()
    csv_path = ROOT / "Network_Dataset.csv"
    use_cols = FLOW_NUM_FEATURES + ["proto", "conn_state", "attack_category", "traffic_type"]

    # 1. Standard ~250k sample (seed=42) with STRICT 4-way split (train / val_thr / promo_holdout / final_test)
    print("Loading reproducible ~250k sample (seed=42) for 4-way split + multi-seed + XAI + evasion...")
    rng = np.random.default_rng(42)
    chunks = []
    for ch in pd.read_csv(csv_path, usecols=use_cols, chunksize=150000, low_memory=False):
        keep = rng.random(len(ch)) < 0.145
        if keep.any():
            chunks.append(ch.loc[keep].copy())
    df = pd.concat(chunks, ignore_index=True)
    df["attack_category"] = df["attack_category"].astype(str).str.lower().str.strip()
    df = df[df["attack_category"].isin(CLASSES)].reset_index(drop=True)

    X = featurize(df)
    Xs = log_scale_copy(X)
    y_bin = df["traffic_type"].astype(int).to_numpy()
    y_mul = df["attack_category"].map({c: i for i, c in enumerate(CLASSES)}).to_numpy()
    groups = pd.util.hash_pandas_object(X, index=False).to_numpy()

    idx_tr, idx_va, idx_pr, idx_te = split_by_pattern(groups, y_mul, (0.50, 0.15, 0.15, 0.20), seed=42)
    splits = [idx_tr, idx_va, idx_pr, idx_te]
    for i in range(4):
        for j in range(i + 1, 4):
            assert not np.isin(groups[splits[i]], groups[splits[j]]).any(), f"Leak between split {i} and {j}"

    print(f"4-way disjoint split: train={len(idx_tr):,} | val_thr={len(idx_va):,} | promo_holdout={len(idx_pr):,} | final_test={len(idx_te):,}")
    X_tr, X_va, X_pr, X_te = X.iloc[idx_tr], X.iloc[idx_va], X.iloc[idx_pr], X.iloc[idx_te]
    Xs_tr, Xs_va, Xs_pr, Xs_te = Xs[idx_tr], Xs[idx_va], Xs[idx_pr], Xs[idx_te]
    yb_tr, yb_va, yb_pr, yb_te = y_bin[idx_tr], y_bin[idx_va], y_bin[idx_pr], y_bin[idx_te]
    spw = float((yb_tr == 0).sum() / max(1, (yb_tr == 1).sum()))

    # 2. Multi-seed stability (3 seeds) + keep seed=42 fitted models & probs for paired tests/XAI/evasion
    all_names = list(make_models(42, spw).keys()) + ["SoftVoting_Ensemble"]
    per_seed = {n: [] for n in all_names}
    promo_seed42 = {}
    fitted_42 = {}
    val_p42, te_p42, thr42_5pct = {}, {}, {}

    for sd in SEEDS:
        print(f"\n--- Seed {sd} ---")
        mdls = make_models(sd, spw)
        vp_s, prp_s, tp_s = {}, {}, {}
        for mname, (mode, mdl) in mdls.items():
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", ConvergenceWarning)
                mdl.fit(Xs_tr if mode == "scaled" else X_tr, yb_tr)
            vp = mdl.predict_proba(Xs_va if mode == "scaled" else X_va)[:, 1]
            pp = mdl.predict_proba(Xs_pr if mode == "scaled" else X_pr)[:, 1]
            tp = mdl.predict_proba(Xs_te if mode == "scaled" else X_te)[:, 1]
            thr = tune_thr_fpr(yb_va, vp, 0.05)
            tm = bin_metrics(yb_te, tp, thr)
            per_seed[mname].append(tm)
            vp_s[mname], prp_s[mname], tp_s[mname] = vp, pp, tp
            if sd == 42:
                fitted_42[mname] = (mode, mdl)
                val_p42[mname], te_p42[mname], thr42_5pct[mname] = vp, tp, thr
                promo_seed42[mname] = bin_metrics(yb_pr, pp, thr)
            print(f"  {mname:20} AUC={tm['roc_auc']:.5f} MacroF1={tm['macro_f1']:.4f} Rec={tm['recall']:.4f} FPR={tm['fpr']:.4f}")
        ev = np.mean([vp_s[m] for m in ENSEMBLE_MEMBERS], axis=0)
        ep = np.mean([prp_s[m] for m in ENSEMBLE_MEMBERS], axis=0)
        et = np.mean([tp_s[m] for m in ENSEMBLE_MEMBERS], axis=0)
        ethr = tune_thr_fpr(yb_va, ev, 0.05)
        etm = bin_metrics(yb_te, et, ethr)
        per_seed["SoftVoting_Ensemble"].append(etm)
        if sd == 42:
            val_p42["SoftVoting_Ensemble"] = ev
            te_p42["SoftVoting_Ensemble"] = et
            thr42_5pct["SoftVoting_Ensemble"] = ethr
            promo_seed42["SoftVoting_Ensemble"] = bin_metrics(yb_pr, ep, ethr)
        print(f"  {'SoftVoting_Ensemble':20} AUC={etm['roc_auc']:.5f} MacroF1={etm['macro_f1']:.4f} Rec={etm['recall']:.4f} FPR={etm['fpr']:.4f}")

    multiseed_summary = {}
    for n in all_names:
        rows = per_seed[n]
        multiseed_summary[n] = {
            k: {"mean": round(float(np.mean([r[k] for r in rows])), 5), "sd": round(float(np.std([r[k] for r in rows], ddof=1)), 5)}
            for k in ("roc_auc", "pr_auc", "macro_f1", "benign_f1", "recall", "fpr", "threshold")
        }

    # 3. Formal significance tests (seed=42, final_test): Ensemble vs each individual
    print("\n[STAT TESTS] Paired DeLong (ROC-AUC) + McNemar + 1,000x Bootstrap 95% CI on final_test:")
    p_ens = te_p42["SoftVoting_Ensemble"]
    thr_ens = thr42_5pct["SoftVoting_Ensemble"]
    pred_ens = (p_ens >= thr_ens).astype(np.int32)
    paired_tests = {}
    for mname in ("CatBoost", "XGBoost", "LightGBM", "MLP_NeuralNet", "LogisticRegression"):
        dl = delong_paired_test(yb_te, p_ens, te_p42[mname])
        mc = mcnemar_test(yb_te, pred_ens, (te_p42[mname] >= thr42_5pct[mname]).astype(np.int32))
        bt = bootstrap_ci(yb_te, p_ens, thr_ens, te_p42[mname], thr42_5pct[mname], n_boot=1000, seed=42)
        paired_tests[mname] = {"delong_roc_auc": dl, "mcnemar_binary": mc, "bootstrap_delta_macro_f1": {"ci95": bt["delta_macro_f1_ci95"], "significant_0_05": bt["delta_significant_0_05"]}}
        print(f"  Ens vs {mname:18}: dAUC={dl['diff']:+.5f} (p={dl['p_value']:.2e}) | McNemar p={mc['p_value']:.2e} ({mc['a_only_right']}:{mc['b_only_right']}) | dMF1 CI={bt['delta_macro_f1_ci95']}")
    ens_boot_ci = bootstrap_ci(yb_te, p_ens, thr_ens, n_boot=1000, seed=42)

    # 4. Strict operating points (FPR <= 5%, 1%, 0.5%) + prevalence table
    print("\n[PREVALENCE] Ensemble operating points (val_thr -> final_test):")
    op_points = []
    for cap in FPR_CAPS:
        t_cap = tune_thr_fpr(yb_va, val_p42["SoftVoting_Ensemble"], cap)
        m_cap = bin_metrics(yb_te, p_ens, t_cap)
        ptab = prevalence_table(m_cap["recall"], m_cap["fpr"])
        op_points.append({"val_fpr_cap": cap, "threshold": t_cap, "test_metrics": m_cap, "prevalence_table": ptab})
        p10 = [x for x in ptab if x["attack_prevalence"] == 0.10][0]
        p01 = [x for x in ptab if x["attack_prevalence"] == 0.01][0]
        print(f"  FPR<={cap*100:.1f}% (thr={t_cap:.3f}) -> TEST Rec={m_cap['recall']:.4f} FPR={m_cap['fpr']:.4f} | P@10%={p10['expected_precision']:.3f} P@1%={p01['expected_precision']:.3f} FA/1k@10%={p10['false_alerts_per_1k_flows']:.1f}")

    # 5. XAI faithfulness on 300 random final_test flows
    print("\n[XAI FAITHFULNESS] Deletion & Insertion AUC (300 random final_test rows):")
    sub_rng = np.random.default_rng(42)
    sub_pos = sub_rng.choice(len(X_te), size=min(300, len(X_te)), replace=False)
    xai_res = eval_xai_faithfulness(fitted_42, X_tr, X_te.iloc[sub_pos].reset_index(drop=True), Xs_te[sub_pos], seed=42)

    # 6. Adversarial evasion robustness
    print("\n[EVASION] Robustness of SoftVoting_Ensemble against jitter & padding:")
    evasion_res = eval_evasion(fitted_42, X_te.reset_index(drop=True), yb_te, thr_ens, seed=42)

    # 7. Full 1.72M scaling learning curve
    curve_res = run_full_learning_curve(csv_path)

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "elapsed_sec": round(time.perf_counter() - t_start, 1),
        "split_4way": {
            "protocol": "4-way grouped_by_flow_pattern (0 overlap across ALL 6 pairs)",
            "train": int(len(idx_tr)), "val_thr": int(len(idx_va)),
            "promo_holdout": int(len(idx_pr)), "final_test": int(len(idx_te)),
            "test_attack_share": round(float(yb_te.mean()), 4),
        },
        "seeds": SEEDS,
        "multiseed_test_summary": multiseed_summary,
        "promo_holdout_seed42": promo_seed42,
        "ensemble_bootstrap_ci95": ens_boot_ci,
        "paired_significance_vs_ensemble": paired_tests,
        "operating_points_and_prevalence": op_points,
        "xai_faithfulness": xai_res,
        "adversarial_evasion": evasion_res,
        "full_1_72m_learning_curve": curve_res,
    }
    (OUT_DIR / "5g_academic_rigor.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    # Markdown report
    L = [
        "# 5G O-RAN Academic Rigor Evaluation Suite",
        "",
        f"Generated {report['generated_at']} in **{report['elapsed_sec']}s** by `evaluation/eval_5g_academic_rigor.py`.",
        f"- **4-way pattern-disjoint split (0 overlap across all 6 pairs):** `train={len(idx_tr):,}` / `val_thr={len(idx_va):,}` / `promo_holdout={len(idx_pr):,}` / `final_test={len(idx_te):,}` (attack share: `{yb_te.mean():.1%}`).",
        f"- **Global `Network_Dataset.csv` (`{curve_res['total_rows']:,}` rows):** `{curve_res['distinct_patterns']:,}` distinct 31-feature patterns; **`{curve_res['collision_rows']:,}` ({curve_res['collision_share']:.1%})** rows share identical features across conflicting classes.",
        "",
        "## 1. Multi-Seed Stability (`final_test`, 3 Seeds: `[42, 123, 2026]`, `FPR <= 5%` tuned on `val_thr`)",
        "| Model | ROC-AUC (mean ± SD) | PR-AUC | Macro F1 (mean ± SD) | Benign F1 | Recall | FPR | Thr (val) |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for n in all_names:
        s = multiseed_summary[n]
        L.append(
            f"| **{n}** | {s['roc_auc']['mean']:.5f} ± {s['roc_auc']['sd']:.5f} | {s['pr_auc']['mean']:.5f} | "
            f"{s['macro_f1']['mean']:.4f} ± {s['macro_f1']['sd']:.4f} | {s['benign_f1']['mean']:.4f} | "
            f"{s['recall']['mean']:.4f} | {s['fpr']['mean']:.4f} | {s['threshold']['mean']:.3f} |"
        )
    L += [
        "",
        f"- **Seed=42 `SoftVoting_Ensemble` 1,000x Bootstrap 95% CI:** Macro F1 `{ens_boot_ci['macro_f1_ci95']}`, Benign F1 `{ens_boot_ci['benign_f1_ci95']}`, Recall `{ens_boot_ci['recall_ci95']}`, FPR `{ens_boot_ci['fpr_ci95']}`.",
        f"- **Decoupled `promo_holdout` (seed=42, untouched by threshold tuning):** Ensemble Macro F1 `{promo_seed42['SoftVoting_Ensemble']['macro_f1']:.4f}`, ROC-AUC `{promo_seed42['SoftVoting_Ensemble']['roc_auc']:.5f}`, FPR `{promo_seed42['SoftVoting_Ensemble']['fpr']:.4f}`.",
        "",
        "## 2. Formal Paired Significance Tests (`SoftVoting_Ensemble` vs Single Models, `final_test`, seed=42)",
        "| Comparison | ΔROC-AUC [95% CI] | DeLong `p` | Sig? | McNemar `b:c` | McNemar `p` | ΔMacro F1 95% CI | Sig? |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for mname, d in paired_tests.items():
        dl, mc, bt = d["delong_roc_auc"], d["mcnemar_binary"], d["bootstrap_delta_macro_f1"]
        ci_s = f"[{dl.get('ci95',[0,0])[0]:+.5f}, {dl.get('ci95',[0,0])[1]:+.5f}]"
        L.append(
            f"| Ens vs **{mname}** | {dl['diff']:+.5f} `{ci_s}` | `{dl['p_value']:.2e}` | {'yes' if dl['significant_0_05'] else 'no'} | "
            f"{mc['a_only_right']}:{mc['b_only_right']} | `{mc['p_value']:.2e}` | `{bt['ci95']}` | {'yes' if bt['significant_0_05'] else 'no'} |"
        )
    L += [
        "",
        "## 3. Realistic Base-Rate Prevalence & Strict FPR Operating Points (`SoftVoting_Ensemble`)",
    ]
    for op in op_points:
        tm = op["test_metrics"]
        L += [
            f"### Operating Point: `val FPR <= {op['val_fpr_cap']*100:.1f}%` (`thr={op['threshold']:.4f}` → Test `Rec={tm['recall']:.4f}`, `FPR={tm['fpr']:.4f}`, `Macro F1={tm['macro_f1']:.4f}`)",
            "| Attack Prevalence | Expected Precision | Expected Attack F1 | False Alerts / 1k Flows | Total Alerts / 1k Flows | Missed Attacks / 1k Flows |",
            "|---|---|---|---|---|---|",
        ]
        for r in op["prevalence_table"]:
            L.append(
                f"| {r['attack_prevalence']*100:.1f}% | **{r['expected_precision']:.4f}** | {r['expected_attack_f1']:.4f} | "
                f"{r['false_alerts_per_1k_flows']:.2f} | {r['total_alerts_per_1k_flows']:.2f} | {r['missed_attacks_per_1k_flows']:.2f} |"
            )
        L.append("")
    L += [
        "## 4. Full `1.72M` Scaling Learning Curve (Fixed Pattern-Disjoint Test Set)",
        "| Train Rows | XGB ROC-AUC | XGB Macro F1 | XGB Time (s) | LGB ROC-AUC | LGB Macro F1 | LGB Time (s) |",
        "|---|---|---|---|---|---|---|",
    ]
    for c in curve_res["curve"]:
        x, l = c["XGBoost"], c["LightGBM"]
        L.append(
            f"| {c['train_rows']:,} | {x['roc_auc']:.5f} | {x['macro_f1']:.4f} | {x['train_sec']:.1f} | "
            f"{l['roc_auc']:.5f} | {l['macro_f1']:.4f} | {l['train_sec']:.1f} |"
        )
    L += [
        "",
        f"## 5. XAI Faithfulness — Deletion & Insertion AUC (`n={xai_res['n_samples']}`, Training Median Baseline)",
        "> Lower **Deletion AUC** = removing top-attributed features drops confidence faster (more faithful). Higher **Insertion AUC** = adding them restores confidence faster.",
        "| Attribution Method | Deletion AUC ↓ | Insertion AUC ↑ |",
        "|---|---|---|",
    ]
    for mname, d in xai_res["methods"].items():
        L.append(f"| **{mname}** | {d['deletion_auc']:.4f} | {d['insertion_auc']:.4f} |")
    L += [
        "",
        "## 6. Adversarial Evasion Robustness (`SoftVoting_Ensemble`, Attack Flows Perturbed)",
        f"> Perturbed features: `{', '.join(EVASION_COLS)}`.",
        "| Perturbation | Recall | ΔRecall | Attack F1 | ROC-AUC |",
        "|---|---|---|---|---|",
    ]
    for r in evasion_res["results"]:
        L.append(f"| {r['attack_perturbation']} | {r['recall']:.4f} | {r['recall_drop']:+.4f} | {r['attack_f1']:.4f} | {r['roc_auc']:.4f} |")
    md = "\n".join(L) + "\n"
    (OUT_DIR / "5G_ACADEMIC_RIGOR.md").write_text(md, encoding="utf-8")
    print("\nWrote evaluation/results/5G_ACADEMIC_RIGOR.md & 5g_academic_rigor.json")


if __name__ == "__main__":
    main()
