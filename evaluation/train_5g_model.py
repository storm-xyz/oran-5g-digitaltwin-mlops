"""
Multi-algorithm 5G O-RAN flow anomaly & attack-classification benchmark + export.

Algorithms trained on reproducible behavioral sample (~250k / 1.72M rows, seed=42):
  1. LogisticRegression (linear baseline with log1p + StandardScaler)
  2. ExtraTreesClassifier (randomized bagging trees)
  3. MLPClassifier (neural network with log1p + StandardScaler, max_iter=200 + early stopping)
  4. XGBoost (depth-wise GBDT)
  5. LightGBM (leaf-wise histogram GBDT)
  6. CatBoost (oblivious symmetric trees, allow_writing_files=False)
  7. Soft-Voting Ensemble (XGBoost + CatBoost + LightGBM + MLP_NeuralNet)

Methodological fixes from self-audit:
  - 3-way split by flow pattern: 60% train / 20% validation / 20% test. Zeek flows repeat a
    lot, so rows with identical features always stay in the same part; a random row split
    put copies of 52.5% of the test rows in training.
    * Binary decision threshold & multiclass winner selected strictly on validation (val)
    * Test split evaluated ONCE for final reporting
  - Complete proto & conn_state coverage (no silent zeroing of real categories)
  - Balanced minority Benign weighting across all families
  - Full apples-to-apples LOAO across ALL 6 algorithms + SoftVoting_Ensemble
    (with proper feature scaling for LogisticRegression & MLP, NO unequal 100k cap!)
  - Captures warnings to prove zero MLP ConvergenceWarning
  - Writes a CANDIDATE bundle (oran5g_candidate/). It is served only after
    `oran5g_mlops.py promote` passes it through the champion/challenger gate
  - Saves compact reference_stats for live PSI/KS drift checks in MLOps lifecycle
  - Selects held-out demo presets RANDOMLY (seed=42), zero cherry-picking
  - Zero unused imports (no joblib) and zero stray catboost_info/ artifacts
"""

import argparse
import json
import os
import sys
import time
import warnings
from datetime import datetime, timezone
from pathlib import Path

# Must be set before numpy loads. The MLP batches are small: 12 BLAS threads ran 7x slower than one.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import lightgbm as lgb
import numpy as np
import pandas as pd
import xgboost as xgb
from catboost import CatBoostClassifier
from sklearn.ensemble import ExtraTreesClassifier
from sklearn.exceptions import ConvergenceWarning
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    classification_report,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.utils.class_weight import compute_sample_weight

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "fastapi_app"))
from services.oran5g_mlops_service import build_reference_stats  # noqa: E402

SERVED_DIR = ROOT / "fastapi_app" / "oran5g_model"
CANDIDATE_DIR = ROOT / "oran5g_candidate"
REPLAY_FILE = ROOT / "digital_twin" / "oran5g_flows.json"
MAX_FALSE_ALARM = 0.05  # accepted share of benign flows flagged as attacks, on validation
SPLIT_PROTOCOL = "grouped_by_flow_pattern"
OUT_DIR = ROOT / "evaluation" / "results"
OUT_DIR.mkdir(parents=True, exist_ok=True)

FLOW_NUM_FEATURES = [
    "duration", "src_bytes", "dst_bytes", "missed_bytes",
    "src_pkts", "src_ip_bytes", "dst_pkts", "dst_ip_bytes",
    "ip_proto", "http_trans_depth", "files_total_bytes",
    "is_GET_mthd", "http_status_error", "is_file_transfered",
]
PROTO_VALUES = ["tcp", "udp", "icmp", "unknown_transport"]
CONN_STATES = ["SF", "REJ", "S0", "RSTRH", "S1", "RSTR", "RSTO", "OTH", "RSTOS0", "SHR", "SH", "S3", "S2"]
SERVICE_VALUES = ["-", "http", "dns", "ssl", "ftp", "ssh", "ntp", "dhcp", "quic,ssl", "gtpv1"]
RATIO_FEATURES = [
    "src_bpp", "dst_bpp", "src_ip_overhead", "dst_ip_overhead",
    "bytes_per_sec", "pkts_per_sec", "byte_asym", "pkt_asym",
]
CLASSES = ["benign", "bruteforce", "ddos", "dos", "probe", "web"]
SKEWED_COLS = [
    "duration", "src_bytes", "dst_bytes", "missed_bytes",
    "src_pkts", "src_ip_bytes", "dst_pkts", "dst_ip_bytes", "files_total_bytes",
    "src_bpp", "dst_bpp", "src_ip_overhead", "dst_ip_overhead", "bytes_per_sec", "pkts_per_sec",
]
ENSEMBLE_MEMBERS = ["XGBoost", "CatBoost", "LightGBM", "MLP_NeuralNet"]


def safe_svc_col(s: str) -> str:
    safe = "".join(ch if ch.isalnum() else "_" for ch in str(s).lower().strip()).strip("_") or "dash"
    return f"svc_{safe}"


def featurize(df: pd.DataFrame) -> pd.DataFrame:
    out = pd.DataFrame(index=df.index)
    for col in FLOW_NUM_FEATURES:
        out[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0).clip(lower=0.0).astype(np.float32)
    proto = df["proto"].astype(str).str.lower().str.strip()
    for p in PROTO_VALUES:
        out[f"proto_{p}"] = (proto == p).astype(np.float32)
    cs = df["conn_state"].astype(str).str.upper().str.strip()
    for s in CONN_STATES:
        out[f"cs_{s}"] = (cs == s).astype(np.float32)

    # v4 non-leaky protocol service & behavioral flow ratios (ZERO IPs/ports/UIDs/history)
    if "service" in df.columns:
        svc = df["service"].fillna("-").astype(str).str.lower().str.strip()
    else:
        svc = pd.Series("-", index=df.index)
    for sv in SERVICE_VALUES:
        out[safe_svc_col(sv)] = (svc == sv).astype(np.float32)
    out["svc_other"] = (~svc.isin(SERVICE_VALUES)).astype(np.float32)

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


def log_scale_copy(X: pd.DataFrame) -> np.ndarray:
    Xc = X.copy()
    for c in SKEWED_COLS:
        if c in Xc.columns:
            Xc[c] = np.log1p(np.maximum(0.0, Xc[c].to_numpy(dtype=np.float64)))
    return Xc.to_numpy(dtype=np.float32)


def bin_eval(y_true, y_prob, thr: float = 0.5) -> dict:
    pred = (y_prob >= thr).astype(int)
    f1_pos = float(f1_score(y_true, pred, zero_division=0))
    f1_neg = float(f1_score(y_true, pred, pos_label=0, zero_division=0))
    return {
        "n": int(len(y_true)),
        "threshold": round(float(thr), 3),
        "precision": round(float(precision_score(y_true, pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, pred, zero_division=0)), 4),
        "f1": round(f1_pos, 4),
        "benign_f1": round(f1_neg, 4),
        "macro_f1": round(0.5 * (f1_pos + f1_neg), 4),
        "roc_auc": round(float(roc_auc_score(y_true, y_prob)), 4),
        "pr_auc": round(float(average_precision_score(y_true, y_prob)), 4),
        "false_alarm_rate": round(float(pred[y_true == 0].mean()), 4),
        "balanced_accuracy": round(0.5 * float(pred[y_true == 1].mean() + 1 - pred[y_true == 0].mean()), 4),
    }


def precision_at(metrics: dict, attack_share: float) -> float:
    """Precision expected when only `attack_share` of the traffic is attacks (the test set has ~90%)."""
    hit = metrics["recall"] * attack_share
    false = metrics["false_alarm_rate"] * (1 - attack_share)
    return round(hit / (hit + false), 4) if hit + false else 0.0


def split_by_pattern(groups: np.ndarray, labels: np.ndarray, shares, seed: int = 42) -> list[np.ndarray]:
    """Splits rows into parts of about `shares`, per class, never separating identical rows."""
    d = pd.DataFrame({"g": groups, "y": labels})
    counts = d.groupby(["g", "y"]).size().reset_index(name="n")
    size = counts.groupby("g")["n"].sum()
    main = counts.sort_values("n").groupby("g")["y"].last()  # the class most of the copies have
    part = pd.Series(0, index=size.index)
    rng = np.random.default_rng(seed)
    edges = np.cumsum(shares)[:-1]
    for y in np.unique(labels):
        ids = rng.permutation(main.index[main == y].to_numpy())
        n = size.loc[ids].to_numpy()
        part.loc[ids] = np.searchsorted(edges, (np.cumsum(n) - n / 2) / n.sum(), side="right")
    row_part = part.loc[groups].to_numpy()
    return [np.where(row_part == i)[0] for i in range(len(shares))]


def score_bundle(folder: Path, X: pd.DataFrame, Xs: np.ndarray) -> np.ndarray:
    """Attack probability of a saved bundle, computed as the API does."""
    booster = xgb.Booster()
    booster.load_model(str(folder / "binary_xgb.json"))
    votes = [booster.predict(xgb.DMatrix(X.to_numpy(), feature_names=list(X.columns))),
             lgb.Booster(model_file=str(folder / "binary_lgb.txt")).predict(X.to_numpy())]
    cat = CatBoostClassifier()
    cat.load_model(str(folder / "binary_cat.cbm"))
    votes.append(cat.predict_proba(X.to_numpy())[:, 1])
    with np.load(folder / "binary_mlp_weights.npz") as w:
        h = (Xs.astype(np.float64) - w["scaler_mean"]) / np.where(w["scaler_scale"] == 0, 1.0, w["scaler_scale"])
        n = int(w["n_layers"][0])
        for i in range(n):
            h = h @ w[f"W{i}"] + w[f"b{i}"]
            h = np.maximum(0.0, h) if i < n - 1 else h
    votes.append(1 / (1 + np.exp(-np.clip(h[:, 0], -40, 40))))
    return np.mean(votes, axis=0)


def tune_threshold(y_true, y_prob, max_false_alarm: float = MAX_FALSE_ALARM) -> float:
    """Lowest threshold (so the most attacks caught) that flags at most `max_false_alarm` of the
    benign validation flows. macro-F1 on data that is 90% attacks accepted 15.8% false alarms."""
    benign = y_prob[y_true == 0]
    for thr in np.linspace(0.05, 0.95, 181):
        if float((benign >= thr).mean()) <= max_false_alarm:
            return round(float(thr), 3)
    return 0.95


def make_binary_models(seed=42, scale_pos_weight=1.0):
    return {
        "LogisticRegression": ("scaled", Pipeline([
            ("scaler", StandardScaler()),
            ("clf", LogisticRegression(max_iter=500, class_weight="balanced", C=1.0, random_state=seed)),
        ])),
        "ExtraTrees": ("raw", ExtraTreesClassifier(
            n_estimators=180, max_depth=18, min_samples_leaf=4, class_weight="balanced",
            random_state=seed, n_jobs=-1,
        )),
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
            colsample_bytree=0.8, scale_pos_weight=scale_pos_weight,
            eval_metric="logloss", random_state=seed, n_jobs=-1,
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


def make_multiclass_models(seed=42):
    return {
        "XGBoost": xgb.XGBClassifier(
            n_estimators=220, max_depth=6, learning_rate=0.07, subsample=0.8, colsample_bytree=0.8,
            objective="multi:softprob", num_class=len(CLASSES), eval_metric="mlogloss",
            random_state=seed, n_jobs=-1,
        ),
        "LightGBM": lgb.LGBMClassifier(
            n_estimators=220, num_leaves=48, learning_rate=0.07, subsample=0.8, colsample_bytree=0.8,
            class_weight="balanced", random_state=seed, verbose=-1, n_jobs=-1,
        ),
        "CatBoost": CatBoostClassifier(
            iterations=260, depth=6, learning_rate=0.08, auto_class_weights="Balanced",
            random_seed=seed, verbose=0, thread_count=-1, allow_writing_files=False,
        ),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    parser.add_argument("--out", type=Path, default=CANDIDATE_DIR, help="folder for the candidate bundle")
    MODEL_DIR = parser.parse_args().out
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    csv_path = ROOT / "Network_Dataset.csv"
    use_cols = FLOW_NUM_FEATURES + ["proto", "conn_state", "service", "attack_category", "attack_type", "traffic_type"]
    rng = np.random.default_rng(42)

    print("Sampling Network_Dataset.csv (~250k flows, seed=42)...")
    samples = []
    total_rows = 0
    for chunk in pd.read_csv(csv_path, usecols=use_cols, chunksize=150000, low_memory=False):
        total_rows += len(chunk)
        keep = rng.random(len(chunk)) < 0.145
        if keep.any():
            samples.append(chunk.loc[keep].copy())

    df = pd.concat(samples, ignore_index=True)
    df["attack_category"] = df["attack_category"].astype(str).str.lower().str.strip()
    df = df[df["attack_category"].isin(CLASSES)].reset_index(drop=True)
    print(f"Sampled {len(df):,} / {total_rows:,} rows")

    X = featurize(df)
    feature_names = list(X.columns)
    X_scaled = log_scale_copy(X)
    y_bin = df["traffic_type"].astype(int).to_numpy()
    cats = df["attack_category"].to_numpy()
    cat_to_idx = {c: i for i, c in enumerate(CLASSES)}
    y_mul = df["attack_category"].map(cat_to_idx).to_numpy()

    groups = pd.util.hash_pandas_object(X, index=False).to_numpy()
    idx_tr, idx_va, idx_te = split_by_pattern(groups, y_mul, (0.6, 0.2, 0.2))
    assert not np.isin(groups[idx_te], groups[idx_tr]).any() and not np.isin(groups[idx_va], groups[idx_tr]).any()
    label_sets = pd.DataFrame({"g": groups, "y": y_mul}).groupby("g")["y"].transform("nunique").to_numpy()
    duplicates = {
        "distinct_patterns": int(len(np.unique(groups))),
        "rows_whose_pattern_has_several_classes": int((label_sets > 1).sum()),
        "test_rows_with_a_copy_in_training": 0,
    }
    print(f"3-way split: train={len(idx_tr):,} (60%) | val={len(idx_va):,} (20%) | test={len(idx_te):,} (20%)")

    X_tr, X_va, X_te = X.iloc[idx_tr], X.iloc[idx_va], X.iloc[idx_te]
    Xs_tr, Xs_va, Xs_te = X_scaled[idx_tr], X_scaled[idx_va], X_scaled[idx_te]
    yb_tr, yb_va, yb_te = y_bin[idx_tr], y_bin[idx_va], y_bin[idx_te]
    ym_tr, ym_va, ym_te = y_mul[idx_tr], y_mul[idx_va], y_mul[idx_te]

    pos = max(1, int(yb_tr.sum()))
    neg = max(1, int(len(yb_tr) - pos))
    spw = neg / pos
    print(f"Class balance (train): Benign={neg:,} ({neg/len(yb_tr):.1%}), Attack={pos:,} ({pos/len(yb_tr):.1%}), scale_pos_weight={spw:.4f}")

    # 1. Binary benchmark across all 6 algorithms (train -> val tuning -> final untouched test)
    bin_models = make_binary_models(seed=42, scale_pos_weight=spw)
    bin_val_results = {}
    bin_test_results = {}
    bin_test_default_thr = {}
    fitted_bin = {}
    val_probs_bin = {}
    test_probs_bin = {}
    mlp_conv_warnings = 0
    mlp_n_iter = None

    for name, (mode, model) in bin_models.items():
        t0 = time.perf_counter()
        Xtr_m, Xva_m, Xte_m = (Xs_tr, Xs_va, Xs_te) if mode == "scaled" else (X_tr, X_va, X_te)
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", ConvergenceWarning)
            model.fit(Xtr_m, yb_tr)
            if name == "MLP_NeuralNet":
                mlp_conv_warnings = sum(1 for w in caught if issubclass(w.category, ConvergenceWarning))
                mlp_n_iter = int(model.named_steps["clf"].n_iter_)
        train_s = time.perf_counter() - t0

        vp = model.predict_proba(Xva_m)[:, 1]
        t1 = time.perf_counter()
        tp = model.predict_proba(Xte_m)[:, 1]
        infer_ms_1k = (time.perf_counter() - t1) * 1000.0 / (len(Xte_m) / 1000.0)

        m_thr = tune_threshold(yb_va, vp)
        vr = bin_eval(yb_va, vp, thr=m_thr)
        tr = bin_eval(yb_te, tp, thr=m_thr)
        tr_def = bin_eval(yb_te, tp, thr=0.5)
        tr["train_sec"] = round(train_s, 2)
        tr["infer_ms_per_1k"] = round(infer_ms_1k, 2)
        vr["train_sec"] = round(train_s, 2)
        bin_val_results[name] = vr
        bin_test_results[name] = tr
        bin_test_default_thr[name] = tr_def
        fitted_bin[name] = (mode, model)
        val_probs_bin[name] = vp
        test_probs_bin[name] = tp
        extra = f" n_iter={mlp_n_iter} conv_warn={mlp_conv_warnings}" if name == "MLP_NeuralNet" else ""
        print(
            f"  [BIN] {name:20} thr={m_thr:.2f} | TEST AUC={tr['roc_auc']:.4f} "
            f"MacroF1={tr['macro_f1']:.4f} BenignF1={tr['benign_f1']:.4f} (def@0.5={tr_def['macro_f1']:.4f}) "
            f"({train_s:.1f}s){extra}"
        )

    # 2. Soft-Voting Ensemble (threshold tuned strictly on val!)
    ens_val_probs = np.mean([val_probs_bin[m] for m in ENSEMBLE_MEMBERS], axis=0)
    ens_test_probs = np.mean([test_probs_bin[m] for m in ENSEMBLE_MEMBERS], axis=0)
    ens_thr = tune_threshold(yb_va, ens_val_probs)
    ens_val_res = bin_eval(yb_va, ens_val_probs, thr=ens_thr)
    ens_test_res = bin_eval(yb_te, ens_test_probs, thr=ens_thr)
    ens_def_res = bin_eval(yb_te, ens_test_probs, thr=0.5)
    ens_test_res["members"] = ENSEMBLE_MEMBERS
    ens_test_res["train_sec"] = round(sum(bin_test_results[m]["train_sec"] for m in ENSEMBLE_MEMBERS), 2)
    ens_test_res["infer_ms_per_1k"] = round(sum(bin_test_results[m]["infer_ms_per_1k"] for m in ENSEMBLE_MEMBERS), 2)
    bin_val_results["SoftVoting_Ensemble"] = ens_val_res
    bin_test_results["SoftVoting_Ensemble"] = ens_test_res
    bin_test_default_thr["SoftVoting_Ensemble"] = ens_def_res
    print(
        f"  [BIN] {'SoftVoting_Ensemble':20} thr={ens_thr:.2f} | VAL MacroF1={ens_val_res['macro_f1']:.4f} | "
        f"TEST AUC={ens_test_res['roc_auc']:.4f} MacroF1={ens_test_res['macro_f1']:.4f} "
        f"BenignF1={ens_test_res['benign_f1']:.4f} (def@0.5={ens_def_res['macro_f1']:.4f})"
    )

    # The served champion on the same validation rows, for the promotion gate. It was trained on
    # some of them, so the comparison favours the champion, never the candidate.
    champion_same_val = None
    if (SERVED_DIR / "meta.json").exists() and (SERVED_DIR / "binary_mlp_weights.npz").exists():
        served = json.loads((SERVED_DIR / "meta.json").read_text(encoding="utf-8"))
        req_cols = served["feature_names"]
        if all(c in X_va.columns for c in req_cols):
            X_va_s = X_va[req_cols]
            Xs_va_s = log_scale_copy(X_va_s)
            champion_same_val = {
                "generated_at": served["generated_at"],
                "metrics": bin_eval(yb_va, score_bundle(SERVED_DIR, X_va_s, Xs_va_s), thr=float(served["binary_threshold"])),
            }
            print(f"  Champion ({len(req_cols)} feats) on the same validation rows: {champion_same_val['metrics']}")

    # 3. COMPLETE apples-to-apples LOAO across ALL 6 algorithms + SoftVoting_Ensemble
    #    ZERO cap discrepancy: every model fits on the exact same full fold train indices,
    #    and scaled models receive log1p+StandardScaler features cleanly!
    loao_models = list(bin_models.keys())
    loao_probs_cache = {m: {} for m in loao_models}
    loao_y_cache = {}
    ben_idx = np.where(cats == "benign")[0]
    b_tr, b_te = (ben_idx[p] for p in split_by_pattern(groups[ben_idx], y_mul[ben_idx], (0.7, 0.3)))
    attack_cats = sorted(c for c in CLASSES if c != "benign")

    print(f"\nRunning FULL LOAO across ALL {len(loao_models)} algorithms + SoftVoting_Ensemble (NO train-size cap)...")
    loao_summary = {}
    for mname in loao_models:
        t_m0 = time.perf_counter()
        per_cat = {}
        for hold_cat in attack_cats:
            tr_i = np.concatenate([b_tr, np.where((cats != "benign") & (cats != hold_cat))[0]])
            te_i = np.concatenate([b_te, np.where(cats == hold_cat)[0]])
            tr_i = tr_i[~np.isin(groups[tr_i], groups[te_i])]  # really unseen: no copy in training
            loao_y_cache[hold_cat] = y_bin[te_i]
            p_neg = max(1, int((y_bin[tr_i] == 0).sum()))
            p_pos = max(1, int((y_bin[tr_i] == 1).sum()))
            mode, mdl = make_binary_models(seed=42, scale_pos_weight=p_neg / p_pos)[mname]
            Xtr_f = X_scaled[tr_i] if mode == "scaled" else X.iloc[tr_i]
            Xte_f = X_scaled[te_i] if mode == "scaled" else X.iloc[te_i]
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", ConvergenceWarning)
                mdl.fit(Xtr_f, y_bin[tr_i])
            pr = mdl.predict_proba(Xte_f)[:, 1]
            loao_probs_cache[mname][hold_cat] = pr
            per_cat[hold_cat] = bin_eval(y_bin[te_i], pr, thr=0.5)
        mean_auc = round(float(np.mean([v["roc_auc"] for v in per_cat.values()])), 4)
        mean_bf1 = round(float(np.mean([v["benign_f1"] for v in per_cat.values()])), 4)
        mean_mf1 = round(float(np.mean([v["macro_f1"] for v in per_cat.values()])), 4)
        loao_summary[mname] = {
            "mean_roc_auc": mean_auc,
            "mean_benign_f1": mean_bf1,
            "mean_macro_f1": mean_mf1,
            "train_rows_per_fold_approx": int(len(df) * 0.78),
            "elapsed_sec": round(time.perf_counter() - t_m0, 1),
            "by_attack": per_cat,
        }
        print(f"  [LOAO] {mname:20} mean_AUC={mean_auc:.4f} mean_MacroF1={mean_mf1:.4f} mean_BenignF1={mean_bf1:.4f} ({loao_summary[mname]['elapsed_sec']:.1f}s)")

    # LOAO for SoftVoting_Ensemble using exact same held-out probabilities
    ens_per_cat = {}
    for hold_cat in attack_cats:
        pr_e = np.mean([loao_probs_cache[m][hold_cat] for m in ENSEMBLE_MEMBERS], axis=0)
        ens_per_cat[hold_cat] = bin_eval(loao_y_cache[hold_cat], pr_e, thr=0.5)
    loao_summary["SoftVoting_Ensemble"] = {
        "mean_roc_auc": round(float(np.mean([v["roc_auc"] for v in ens_per_cat.values()])), 4),
        "mean_benign_f1": round(float(np.mean([v["benign_f1"] for v in ens_per_cat.values()])), 4),
        "mean_macro_f1": round(float(np.mean([v["macro_f1"] for v in ens_per_cat.values()])), 4),
        "train_rows_per_fold_approx": int(len(df) * 0.78),
        "by_attack": ens_per_cat,
    }
    print(
        f"  [LOAO] {'SoftVoting_Ensemble':20} mean_AUC={loao_summary['SoftVoting_Ensemble']['mean_roc_auc']:.4f} "
        f"mean_MacroF1={loao_summary['SoftVoting_Ensemble']['mean_macro_f1']:.4f} "
        f"mean_BenignF1={loao_summary['SoftVoting_Ensemble']['mean_benign_f1']:.4f}"
    )

    # 4. 6-Class Attack Classifier benchmark (winner selected STRICTLY on VAL macro_f1!)
    w_mul = compute_sample_weight("balanced", ym_tr)
    mul_models = make_multiclass_models(seed=42)
    mul_val_results = {}
    mul_test_results = {}
    fitted_mul = {}
    print("\nTraining 6-class attack classifiers (winner picked on VAL, scored on untouched TEST)...")
    for name, mdl in mul_models.items():
        t0 = time.perf_counter()
        if name == "XGBoost":
            mdl.fit(X_tr, ym_tr, sample_weight=w_mul)
        else:
            mdl.fit(X_tr, ym_tr)
        train_s = time.perf_counter() - t0
        rep_val = classification_report(ym_va, mdl.predict(X_va), target_names=CLASSES, output_dict=True, zero_division=0)
        rep_te = classification_report(ym_te, mdl.predict(X_te), target_names=CLASSES, output_dict=True, zero_division=0)
        mul_val_results[name] = {
            "macro_f1": round(float(rep_val["macro avg"]["f1-score"]), 4),
            "weighted_f1": round(float(rep_val["weighted avg"]["f1-score"]), 4),
            "accuracy": round(float(rep_val["accuracy"]), 4),
            "per_class_f1": {c: round(float(rep_val[c]["f1-score"]), 4) for c in CLASSES},
            "train_sec": round(train_s, 2),
        }
        mul_test_results[name] = {
            "macro_f1": round(float(rep_te["macro avg"]["f1-score"]), 4),
            "weighted_f1": round(float(rep_te["weighted avg"]["f1-score"]), 4),
            "accuracy": round(float(rep_te["accuracy"]), 4),
            "per_class_f1": {c: round(float(rep_te[c]["f1-score"]), 4) for c in CLASSES},
            "train_sec": round(train_s, 2),
        }
        fitted_mul[name] = mdl
        print(
            f"  [MUL] {name:12} VAL macro={mul_val_results[name]['macro_f1']:.4f} | "
            f"TEST macro={mul_test_results[name]['macro_f1']:.4f} weighted={mul_test_results[name]['weighted_f1']:.4f} "
            f"bruteforce={mul_test_results[name]['per_class_f1']['bruteforce']:.4f} ({train_s:.1f}s)"
        )

    best_mul_name = max(mul_val_results, key=lambda k: mul_val_results[k]["macro_f1"])
    best_bin_loao_name = max(
        (k for k in loao_summary if k != "SoftVoting_Ensemble"),
        key=lambda k: (loao_summary[k]["mean_roc_auc"], bin_val_results[k]["roc_auc"]),
    )
    print(f"\nCHAMPIONS (picked on VAL/LOAO, NOT test): binary_loao={best_bin_loao_name} | multiclass_val={best_mul_name} | ens_thr={ens_thr:.3f}")

    # Save full binary + multiclass model suite
    fitted_bin["XGBoost"][1].get_booster().save_model(str(MODEL_DIR / "binary_xgb.json"))
    fitted_bin["LightGBM"][1].booster_.save_model(str(MODEL_DIR / "binary_lgb.txt"))
    fitted_bin["CatBoost"][1].save_model(str(MODEL_DIR / "binary_cat.cbm"))
    mlp_pipe = fitted_bin["MLP_NeuralNet"][1]
    scaler, mlp_clf = mlp_pipe.named_steps["scaler"], mlp_pipe.named_steps["clf"]
    mlp_arrays = {
        "scaler_mean": scaler.mean_.astype(np.float64),
        "scaler_scale": scaler.scale_.astype(np.float64),
        "n_layers": np.array([len(mlp_clf.coefs_)], dtype=np.int64),
    }
    for i, (w, b) in enumerate(zip(mlp_clf.coefs_, mlp_clf.intercepts_)):
        mlp_arrays[f"W{i}"] = w.astype(np.float64)
        mlp_arrays[f"b{i}"] = b.astype(np.float64)
    np.savez(str(MODEL_DIR / "binary_mlp_weights.npz"), **mlp_arrays)

    fitted_mul["XGBoost"].get_booster().save_model(str(MODEL_DIR / "multiclass_xgb.json"))
    fitted_mul["LightGBM"].booster_.save_model(str(MODEL_DIR / "multiclass_lgb.txt"))
    fitted_mul["CatBoost"].save_model(str(MODEL_DIR / "multiclass_cat.cbm"))

    # Build compact training reference distribution for live MLOps PSI/KS drift checks
    df_tr = df.iloc[idx_tr]
    ref_stats = build_reference_stats(
        num_matrix={col: X_tr[col].to_numpy() for col in FLOW_NUM_FEATURES},
        protos=df_tr["proto"].astype(str).tolist(),
        conn_states=df_tr["conn_state"].astype(str).tolist(),
        proto_values=PROTO_VALUES,
        conn_state_values=CONN_STATES,
    )

    # Random un-cherry-picked held-out test presets (seed=42)
    preset_rng = np.random.default_rng(42)
    df_te = df.iloc[idx_te].reset_index(drop=True)
    presets = []
    for c in CLASSES:
        sub = df_te[df_te["attack_category"] == c]
        if len(sub) == 0:
            continue
        chosen = int(preset_rng.integers(0, len(sub)))
        row = sub.iloc[chosen]
        payload = {col: float(pd.to_numeric(row[col], errors="coerce") or 0.0) for col in FLOW_NUM_FEATURES}
        payload["proto"] = str(row["proto"]).lower().strip()
        payload["conn_state"] = str(row["conn_state"]).upper().strip()
        payload["service"] = str(row.get("service", "-") if pd.notna(row.get("service", "-")) else "-").lower().strip()
        presets.append({
            "id": f"5g_{c}",
            "label": f"{c.upper()} ({row['attack_type']})",
            "true_category": c,
            "true_subcategory": str(row["attack_type"]),
            "source_split": "random held-out test row (seed=42, un-cherry-picked)",
            "features": payload,
        })

    meta = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset": "NetsLab-5GORAN-IDD / Network_Dataset.csv (Zeek 5G O-RAN flows)",
        "note": (
            "v4 behavioral features (+Zeek service one-hot + 8 flow ratios; ZERO uid/IPs/ports/history). "
            "60/20/20 train/val/test split in which identical flows never cross parts; binary threshold "
            "and multiclass winner selected on val. Full uncapped LOAO across all 6 families + SoftVoting_Ensemble."
        ),
        "total_rows_in_file": int(total_rows),
        "train_rows": int(len(idx_tr)),
        "val_rows": int(len(idx_va)),
        "test_rows": int(len(idx_te)),
        "num_features": FLOW_NUM_FEATURES,
        "skewed_cols": SKEWED_COLS,
        "proto_values": PROTO_VALUES,
        "conn_states": CONN_STATES,
        "service_values": SERVICE_VALUES,
        "ratio_features": RATIO_FEATURES,
        "feature_schema_version": "v4_service_ratios",
        "feature_names": feature_names,
        "classes": CLASSES,
        "best_binary_loao": best_bin_loao_name,
        "best_multiclass": best_mul_name,
        "ensemble_members": ENSEMBLE_MEMBERS,
        "binary_threshold": ens_thr,
        "split_protocol": SPLIT_PROTOCOL,
        "max_false_alarm": MAX_FALSE_ALARM,
        "duplicates": duplicates,
        "champion_same_val": champion_same_val,
        "expected_precision": {str(s): precision_at(ens_test_res, s) for s in (0.5, 0.1, 0.01)},
        "mlp_n_iter": mlp_n_iter,
        "mlp_convergence_warnings": int(mlp_conv_warnings),
        "val_binary_metrics": bin_val_results["SoftVoting_Ensemble"],
        "val_binary_comparison": bin_val_results,
        "val_multiclass_metrics": mul_val_results[best_mul_name],
        "val_multiclass_comparison": mul_val_results,
        "binary_metrics": bin_test_results["SoftVoting_Ensemble"],
        "binary_comparison": bin_test_results,
        "binary_comparison_at_0_5": bin_test_default_thr,
        "loao_comparison": loao_summary,
        "multiclass_metrics": mul_test_results[best_mul_name],
        "multiclass_comparison": mul_test_results,
        "reference_stats": ref_stats,
        "presets": presets,
    }
    (MODEL_DIR / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")

    # Flows for the live replay: random test rows, so the stream shows what the test measured.
    flows = []
    for c in CLASSES:
        sub = df_te[df_te["attack_category"] == c]
        sub = sub.iloc[preset_rng.permutation(len(sub))[:100]]
        for _, row in sub.iterrows():
            feats = {col: float(pd.to_numeric(row[col], errors="coerce") or 0.0) for col in FLOW_NUM_FEATURES}
            feats["proto"] = str(row["proto"]).lower().strip()
            feats["conn_state"] = str(row["conn_state"]).upper().strip()
            feats["service"] = str(row.get("service", "-") if pd.notna(row.get("service", "-")) else "-").lower().strip()
            flows.append({"features": feats, "ground_truth_category": c, "attack_type": str(row["attack_type"]).strip()})
    REPLAY_FILE.write_text(json.dumps(flows, separators=(",", ":")), encoding="utf-8")

    # Markdown arena report
    L = [
        "# 5G O-RAN Multi-Algorithm Benchmark (Network_Dataset.csv)",
        "",
        f"Generated {meta['generated_at']} by `evaluation/train_5g_model.py` ({len(idx_tr):,} train / {len(idx_va):,} val / {len(idx_te):,} test, {len(feature_names)} behavioral features, balanced Benign weighting).",
        f"- **MLP convergence:** `n_iter={mlp_n_iter}`, `ConvergenceWarning={mlp_conv_warnings}` (max_iter=200 + early_stopping).",
        f"- **Split:** identical flows never cross parts ({duplicates['distinct_patterns']:,} distinct patterns in {len(df):,} rows).",
        f"- **Label ceiling:** {duplicates['rows_whose_pattern_has_several_classes']:,} rows have the same features as a row of another class, so no model can separate them.",
        f"- **Ensemble threshold:** `{ens_thr:.3f}`, the lowest that flags at most {MAX_FALSE_ALARM:.0%} of benign validation flows.",
        f"- **Expected precision when attacks are 50% / 10% / 1% of traffic** (the test set is {yb_te.mean():.0%} attacks): "
        + " / ".join(f"{precision_at(ens_test_res, s):.2f}" for s in (0.5, 0.1, 0.01)) + ".",
        "",
        "## 1. Binary Anomaly Detection — Test Split (6 Families + Soft-Voting Ensemble)",
        "| Algorithm | Thr (val) | ROC-AUC | PR-AUC | Macro F1 | Attack F1 | Benign F1 | Precision | Recall | False alarms | Train (s) | Infer ms/1k |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for name, m in bin_test_results.items():
        L.append(
            f"| **{name}** | {m['threshold']:.2f} | {m['roc_auc']:.4f} | {m['pr_auc']:.4f} | **{m['macro_f1']:.4f}** | "
            f"{m['f1']:.4f} | **{m['benign_f1']:.4f}** | {m['precision']:.4f} | {m['recall']:.4f} | **{m['false_alarm_rate']:.1%}** | {m['train_sec']:.1f} | {m['infer_ms_per_1k']:.2f} |"
        )
    L += [
        "",
        "## 2. Full Uncapped Unseen-Attack Generalization (LOAO — All 6 Families + Ensemble)",
        "| Algorithm | Mean ROC-AUC | Mean Macro F1 | Mean Benign F1 | BruteForce AUC | DDoS AUC | DoS AUC | Probe AUC | Web AUC |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for mname, d in loao_summary.items():
        ba = d["by_attack"]
        L.append(
            f"| **{mname}** | **{d['mean_roc_auc']:.4f}** | {d['mean_macro_f1']:.4f} | {d['mean_benign_f1']:.4f} | "
            f"{ba['bruteforce']['roc_auc']:.3f} | {ba['ddos']['roc_auc']:.3f} | {ba['dos']['roc_auc']:.3f} | "
            f"{ba['probe']['roc_auc']:.3f} | {ba['web']['roc_auc']:.3f} |"
        )
    L += [
        "",
        "## 3. 6-Class Attack Classification (Balanced — Winner Picked on `val`, Scored on `test`)",
        "| Algorithm | VAL Macro F1 | TEST Macro F1 | Weighted F1 | Accuracy | Benign | BruteForce | DDoS | DoS | Probe | Web | Train (s) |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for name, m in mul_test_results.items():
        pc = m["per_class_f1"]
        vm = mul_val_results[name]["macro_f1"]
        L.append(
            f"| **{name}** | {vm:.4f} | **{m['macro_f1']:.4f}** | {m['weighted_f1']:.4f} | {m['accuracy']:.4f} | "
            f"{pc['benign']:.3f} | {pc['bruteforce']:.3f} | {pc['ddos']:.3f} | {pc['dos']:.3f} | {pc['probe']:.3f} | {pc['web']:.3f} | {m['train_sec']:.1f} |"
        )
    L += [
        "",
        f"- **Selected binary LOAO leader (individual):** `{best_bin_loao_name}` (served in `SoftVoting_Ensemble` of `{', '.join(ENSEMBLE_MEMBERS)}`)",
        f"- **Selected 6-class leader (on `val`):** `{best_mul_name}`",
        "- **Presets:** random test rows (`seed=42`).",
    ]
    md = "\n".join(L) + "\n"
    (OUT_DIR / "5G_MODEL_ARENA.md").write_text(md, encoding="utf-8")
    (OUT_DIR / "5g_model_arena.json").write_text(json.dumps({
        "generated_at": meta["generated_at"],
        "split": {"train": len(idx_tr), "val": len(idx_va), "test": len(idx_te), "protocol": SPLIT_PROTOCOL},
        "duplicates": duplicates,
        "expected_precision": meta["expected_precision"],
        "champion_same_val": champion_same_val,
        "binary_threshold_val": ens_thr,
        "mlp_n_iter": mlp_n_iter,
        "mlp_convergence_warnings": int(mlp_conv_warnings),
        "val_binary_comparison": bin_val_results,
        "binary_comparison": bin_test_results,
        "binary_comparison_at_0_5": bin_test_default_thr,
        "loao_comparison": loao_summary,
        "val_multiclass_comparison": mul_val_results,
        "multiclass_comparison": mul_test_results,
        "best_binary_loao": best_bin_loao_name,
        "best_multiclass": best_mul_name,
    }, indent=1), encoding="utf-8")
    print("\n" + md)


if __name__ == "__main__":
    main()
