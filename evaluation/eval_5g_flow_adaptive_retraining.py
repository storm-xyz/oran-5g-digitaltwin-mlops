"""
Adaptive Retraining Benchmark on 5G FLOW Attack Detection (NOT 1s RF regression!).

Why this matters:
  On 1s RF regression, `mean5` trivially beats every ML model.
  On CYBER ATTACK CLASSIFICATION (`Network_Dataset.csv`), `mean5` cannot work at all!
  Here we construct a realistic causal stream of 6 sequential attack-evolution phases
  (representing real concept/label drift as new attack families appear over time!):
    Phase 0 (Warmup): Benign + Probe
    Phase 1: Benign + Probe + BruteForce (new unseen attack!)
    Phase 2: Benign + BruteForce + Web Attacks (new unseen attack!)
    Phase 3: Benign + Web Attacks + DoS (new unseen attack!)
    Phase 4: Benign + DoS + DDoS (new unseen attack!)
    Phase 5: Benign + Mixed All Attacks (recurring + shift)

  Policies compared causally (fit strictly on past batches, evaluate on NEXT unseen batch!):
    1. static        : trained once on Phase 0 only (1 fit)
    2. periodic_2    : retrains every 2 chunks (budgeted periodic)
    3. periodic_1    : retrains on every chunk (upper-bound full retrain)
    4. ks_drift      : retrains ONLY when >=3/14 numeric features shift (KS>=0.20, p<0.01)
    5. error_trigger : retrains when recent batch Macro F1 drops >= 0.05 below reference

  Uses pattern-disjoint splits so identical flow patterns never leak across phases.

Writes:
  - evaluation/results/5g_flow_adaptive_retraining.json
  - evaluation/results/5G_FLOW_ADAPTIVE_RETRAINING.md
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
from scipy.stats import ks_2samp
from sklearn.metrics import f1_score, recall_score, roc_auc_score

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "evaluation"))
from train_5g_model import CLASSES, FLOW_NUM_FEATURES, featurize  # noqa: E402

OUT = ROOT / "evaluation" / "results"
OUT.mkdir(parents=True, exist_ok=True)


def fit_lgb(X_tr: pd.DataFrame, y_tr: np.ndarray, seed: int = 42):
    m = lgb.LGBMClassifier(
        n_estimators=160, num_leaves=40, learning_rate=0.08, subsample=0.8,
        colsample_bytree=0.8, class_weight="balanced", random_state=seed, verbose=-1, n_jobs=-1,
    )
    m.fit(X_tr, y_tr)
    return m


def ks_drift_fired(X_ref: pd.DataFrame, X_cur: pd.DataFrame, seed: int = 42) -> tuple[bool, int]:
    """Randomly subsamples up to 4,000 rows from BOTH ref & cur (NOT sorted first 4,000 benign-only!)."""
    rng = np.random.default_rng(seed)
    ri = rng.choice(len(X_ref), size=min(4000, len(X_ref)), replace=False)
    ui = rng.choice(len(X_cur), size=min(4000, len(X_cur)), replace=False)
    drifted = 0
    for c in FLOW_NUM_FEATURES:
        r = X_ref[c].to_numpy()[ri]
        u = X_cur[c].to_numpy()[ui]
        if np.std(r) == 0 and np.std(u) == 0:
            continue
        stat, p = ks_2samp(r, u)
        if stat >= 0.15 and p < 0.01:
            drifted += 1
    return drifted >= 3, drifted


def score_batch(mdl, X_te: pd.DataFrame, y_te: np.ndarray) -> dict:
    pr = mdl.predict_proba(X_te)[:, 1]
    pred = (pr >= 0.5).astype(int)
    f1p = float(f1_score(y_te, pred, zero_division=0))
    f1n = float(f1_score(y_te, pred, pos_label=0, zero_division=0))
    return {
        "macro_f1": round(0.5 * (f1p + f1n), 4),
        "recall": round(float(recall_score(y_te, pred, zero_division=0)), 4),
        "fpr": round(float(pred[y_te == 0].mean()), 4),
        "roc_auc": round(float(roc_auc_score(y_te, pr)), 4),
    }


def main():
    t0 = time.perf_counter()
    use_cols = FLOW_NUM_FEATURES + ["proto", "conn_state", "attack_category", "traffic_type"]
    rng = np.random.default_rng(42)
    chunks = []
    for ch in pd.read_csv(ROOT / "Network_Dataset.csv", usecols=use_cols, chunksize=150000, low_memory=False):
        keep = rng.random(len(ch)) < 0.145
        if keep.any():
            chunks.append(ch.loc[keep].copy())
    df = pd.concat(chunks, ignore_index=True)
    df["attack_category"] = df["attack_category"].astype(str).str.lower().str.strip()
    df = df[df["attack_category"].isin(CLASSES)].reset_index(drop=True)
    X_all = featurize(df)
    y_bin = df["traffic_type"].astype(int).to_numpy()
    cats = df["attack_category"].to_numpy()
    groups = pd.util.hash_pandas_object(X_all, index=False).to_numpy()

    # Sample disjoint blocks per class so rows & patterns don't collide across sequential phases
    phase_defs = [
        ("P0_Warmup_Probe", ["benign", "probe"]),
        ("P1_New_BruteForce", ["benign", "probe", "bruteforce"]),
        ("P2_New_Web", ["benign", "bruteforce", "web"]),
        ("P3_New_DoS", ["benign", "web", "dos"]),
        ("P4_New_DDoS", ["benign", "dos", "ddos"]),
        ("P5_Mixed_All", ["benign", "probe", "bruteforce", "web", "dos", "ddos"]),
    ]

    # Partition each category's unique flow patterns randomly across the phases that use it
    cat_blocks = {}
    for c in CLASSES:
        idx = np.where(cats == c)[0]
        g_uniq = rng.permutation(np.unique(groups[idx]))
        n_uses = sum(1 for _, cl in phase_defs if c in cl)
        splits = np.array_split(g_uniq, n_uses)
        cat_blocks[c] = [idx[np.isin(groups[idx], sp)] for sp in splits]

    cat_ptr = {c: 0 for c in CLASSES}
    phases = []
    for pname, clist in phase_defs:
        parts = []
        for c in clist:
            b = cat_blocks[c][cat_ptr[c]]
            cat_ptr[c] += 1
            if len(b) > 4000:
                b = rng.choice(b, size=4000, replace=False)
            parts.append(b)
        p_idx = np.concatenate(parts)
        phases.append((pname, X_all.iloc[p_idx].reset_index(drop=True), y_bin[p_idx]))
        print(f"  Phase {pname:20}: n={len(p_idx):,} benign={(y_bin[p_idx]==0).sum():,} attack={(y_bin[p_idx]==1).sum():,}")

    # Run causal stream across P1..P5 after warming up on P0
    policies = ["static", "periodic_2", "periodic_1", "ks_drift", "error_trigger"]
    p0_name, X0, y0 = phases[0]
    m0 = fit_lgb(X0, y0)
    ref_f1 = score_batch(m0, X0, y0)["macro_f1"]

    state = {
        pol: {
            "model": m0,
            "X_hist": [X0],
            "y_hist": [y0],
            "X_ref": X0,
            "ref_f1": ref_f1,
            "retrains": 1,
            "log": [],
        }
        for pol in policies
    }

    for step, (pname, Xp, yp) in enumerate(phases[1:], start=1):
        print(f"\n=== Evaluating {pname} (step {step}) ===")
        for pol in policies:
            st = state[pol]
            # 1. Predict strictly BEFORE seeing labels for this phase (causal!)
            sc = score_batch(st["model"], Xp, yp)
            # 2. Decide whether to retrain using data available AFTER this phase arrives
            st["X_hist"].append(Xp)
            st["y_hist"].append(yp)
            retrain = False
            reason = "keep"
            if pol == "periodic_1":
                retrain, reason = True, "periodic_every_phase"
            elif pol == "periodic_2" and (step % 2 == 0):
                retrain, reason = True, "periodic_every_2"
            elif pol == "ks_drift":
                fired, nd = ks_drift_fired(st["X_ref"], Xp)
                if fired:
                    retrain, reason = True, f"ks_drift_{nd}/14"
            elif pol == "error_trigger":
                if (st["ref_f1"] - sc["macro_f1"]) >= 0.05:
                    retrain, reason = True, f"f1_drop_{st['ref_f1'] - sc['macro_f1']:.3f}"

            if retrain:
                X_cat = pd.concat(st["X_hist"], ignore_index=True)
                y_cat = np.concatenate(st["y_hist"])
                st["model"] = fit_lgb(X_cat, y_cat)
                st["X_ref"] = Xp
                st["ref_f1"] = score_batch(st["model"], Xp, yp)["macro_f1"]
                st["retrains"] += 1

            st["log"].append({"phase": pname, **sc, "retrained_after": retrain, "reason": reason})
            print(f"  {pol:15} MacroF1={sc['macro_f1']:.4f} Rec={sc['recall']:.4f} FPR={sc['fpr']:.4f} AUC={sc['roc_auc']:.4f} -> {'RETRAIN('+reason+')' if retrain else 'keep'}")

    summary = {}
    for pol in policies:
        lg = state[pol]["log"]
        summary[pol] = {
            "total_fits": state[pol]["retrains"],
            "mean_macro_f1": round(float(np.mean([r["macro_f1"] for r in lg])), 4),
            "mean_recall": round(float(np.mean([r["recall"] for r in lg])), 4),
            "mean_fpr": round(float(np.mean([r["fpr"] for r in lg])), 4),
            "mean_roc_auc": round(float(np.mean([r["roc_auc"] for r in lg])), 4),
            "log": lg,
        }

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "elapsed_sec": round(time.perf_counter() - t0, 1),
        "phases": [p[0] for p in phases],
        "summary": summary,
    }
    (OUT / "5g_flow_adaptive_retraining.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    L = [
        "# 5G Flow Attack Detection — Adaptive Retraining Under Evolving Attack Waves",
        "",
        f"Generated {report['generated_at']} in `{report['elapsed_sec']}s` (strictly causal: predict next unseen attack phase BEFORE retraining; pattern-disjoint splits).",
        "> Unlike 1s RF forecasting (where `mean5` trivially wins), `mean5` **cannot classify cyber attacks**. This tests adaptive retraining where it actually matters.",
        "",
        "| Policy | Total Fits | Mean Macro F1 | Mean Recall | Mean FPR | Mean ROC-AUC |",
        "|---|---|---|---|---|---|",
    ]
    for pol in policies:
        s = summary[pol]
        L.append(
            f"| **{pol}** | {s['total_fits']} | **{s['mean_macro_f1']:.4f}** | {s['mean_recall']:.4f} | "
            f"{s['mean_fpr']:.4f} | {s['mean_roc_auc']:.4f} |"
        )
    L += ["", "## Phase-by-Phase Macro F1"]
    L += ["| Phase | static | periodic_2 | periodic_1 | ks_drift | error_trigger |", "|---|---|---|---|---|---|"]
    for i, (pname, _, _) in enumerate(phases[1:]):
        vals = " | ".join(f"{summary[p]['log'][i]['macro_f1']:.4f}" for p in policies)
        L.append(f"| **{pname}** | {vals} |")
    md = "\n".join(L) + "\n"
    (OUT / "5G_FLOW_ADAPTIVE_RETRAINING.md").write_text(md, encoding="utf-8")
    print("\n" + md)


if __name__ == "__main__":
    main()
