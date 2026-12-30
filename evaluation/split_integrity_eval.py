"""
Zero-Test-Reuse 4-Way Split Scientific & Operational Evaluation (`SPLIT_INTEGRITY.md`).

Demonstrates strict separation across 4 non-overlapping chronological periods on
real measured KPIs of `Dataset_Clean_ML.csv` (2,000 cells):
  1. Train (0%..60% time)             -> Fits candidate models (XGBoost, LightGBM, RF/HistGB)
  2. Validation (60%..75% time)       -> Selects winning candidate architecture
  3. Promotion Holdout (75%..90% time)-> Decides Champion vs Challenger operational gate
  4. Final Scientific Test (90%..100%)-> Untouched audit slice (NEVER read by fit,
                                         candidate selection, or promotion gate)

Every future-label horizon (`+1h`, `+3h`, `+6h`) purges boundary rows whose target
timestamp reaches or crosses the next slice's cutoff so zero future labels leak.
"""

import argparse
import json
from datetime import datetime, timezone

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from xgboost import XGBClassifier

from evaluate import (
    HERE, HORIZON_HOURS, OUT, bootstrap_gain, build, feature_sets, load, sample_cells, scores,
)


def fit_candidates(Xtr, ytr, seed: int):
    spw = float((ytr == 0).sum()) / max(int(ytr.sum()), 1)
    cands = {
        "xgboost_d5": XGBClassifier(
            n_estimators=200, max_depth=5, learning_rate=0.08,
            subsample=0.8, colsample_bytree=0.8, reg_lambda=5.0,
            scale_pos_weight=spw, eval_metric="logloss", random_state=seed, n_jobs=-1,
        ),
        "xgboost_d3_conservative": XGBClassifier(
            n_estimators=150, max_depth=3, learning_rate=0.06,
            subsample=0.8, colsample_bytree=0.8, reg_lambda=8.0,
            scale_pos_weight=spw, eval_metric="logloss", random_state=seed, n_jobs=-1,
        ),
        "hist_gradient_boosting": HistGradientBoostingClassifier(
            max_iter=150, max_depth=5, learning_rate=0.08,
            class_weight="balanced", random_state=seed,
        ),
    }
    fitted = {}
    for name, mdl in cands.items():
        mdl.fit(Xtr, ytr)
        fitted[name] = mdl
    return fitted


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default=str(HERE.parent / "Dataset_Clean_ML.csv"))
    ap.add_argument("--max-cells", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    raw = sample_cells(load(args.csv), args.max_cells, args.seed)
    df = build(raw)

    c1 = df["timestamp"].quantile(0.60)
    c2 = df["timestamp"].quantile(0.75)
    c3 = df["timestamp"].quantile(0.90)

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "cells": int(df["cell_id"].nunique()),
        "rows_total": int(len(df)),
        "cutoffs": {
            "train_end_val_start_60pct": str(c1),
            "val_end_gate_start_75pct": str(c2),
            "gate_end_final_test_start_90pct": str(c3),
            "dataset_end_100pct": str(df["timestamp"].max()),
        },
        "tasks": {},
    }

    fsets = feature_sets(df)
    eval_tasks = [
        "T0_circular",
        "T1_leakage_free",
        "T2_early_warning",
        "T3_early_warning_3h",
        "T6_early_warning_6h",
    ]

    for task in eval_tasks:
        feats, target = fsets[task]
        d = df.dropna(subset=[target]).copy()
        h = HORIZON_HOURS.get(target, 0)
        horizon_td = pd.Timedelta(hours=h)

        # Strict chronological partitioning + boundary label purging
        tr = d[(d["timestamp"] < c1) & (d["timestamp"] + horizon_td < c1)]
        va = d[(d["timestamp"] >= c1) & (d["timestamp"] < c2) & (d["timestamp"] + horizon_td < c2)]
        ga = d[(d["timestamp"] >= c2) & (d["timestamp"] < c3) & (d["timestamp"] + horizon_td < c3)]
        te = d[d["timestamp"] >= c3]

        assert tr["timestamp"].max() < va["timestamp"].min()
        assert va["timestamp"].max() < ga["timestamp"].min()
        assert ga["timestamp"].max() < te["timestamp"].min()

        med = tr[feats].median().fillna(0.0)
        Xtr, ytr = tr[feats].fillna(med), tr[target].astype(int)
        Xva, yva = va[feats].fillna(med), va[target].astype(int)
        Xga, yga = ga[feats].fillna(med), ga[target].astype(int)
        Xte, yte = te[feats].fillna(med), te[target].astype(int)

        models = fit_candidates(Xtr, ytr, args.seed)

        # Step 1: Model selection strictly on Validation (60%..75%)
        val_board = {}
        for name, mdl in models.items():
            p_va = mdl.predict_proba(Xva)[:, 1]
            val_board[name] = scores(yva, (p_va >= 0.5).astype(int), p_va)
        winner_name = max(val_board, key=lambda k: val_board[k]["f1"])
        winner = models[winner_name]

        # Step 2: Operational Promotion Gate strictly on Promotion Holdout (75%..90%)
        # Compare winning ML challenger against rule-persistence incumbent on X_gate
        p_ga = winner.predict_proba(Xga)[:, 1]
        gate_challenger = scores(yga, (p_ga >= 0.5).astype(int), p_ga)
        gate_rule_incumbent = scores(yga, ga["y_now"].astype(int).values)
        gate_promoted_over_rule = gate_challenger["f1"] >= gate_rule_incumbent["f1"]

        # Step 3: Final Untouched Scientific Test (90%..100%) — NEVER seen above
        p_te = winner.predict_proba(Xte)[:, 1]
        final_model = scores(yte, (p_te >= 0.5).astype(int), p_te)
        final_rule = scores(yte, te["y_now"].astype(int).values)
        final_gain = bootstrap_gain(
            te["cell_id"].values, yte.values, te["y_now"].astype(int).values, (p_te >= 0.5).astype(int), args.seed
        )

        report["tasks"][task] = {
            "target": target,
            "horizon_hours": h,
            "rows": {
                "train": int(len(tr)),
                "val_selection": int(len(va)),
                "promotion_gate_holdout": int(len(ga)),
                "final_scientific_test": int(len(te)),
            },
            "selected_on_val": winner_name,
            "val_f1_by_candidate": {k: round(v["f1"], 4) for k, v in val_board.items()},
            "promotion_gate_holdout": {
                "challenger_f1": round(gate_challenger["f1"], 4),
                "rule_baseline_f1": round(gate_rule_incumbent["f1"], 4),
                "promoted_vs_rule": bool(gate_promoted_over_rule),
            },
            "final_untouched_scientific_test": {
                "model_f1": round(final_model["f1"], 4),
                "model_pr_auc": round(final_model.get("pr_auc", 0.0), 4),
                "rule_baseline_f1": round(final_rule["f1"], 4),
                "f1_gain_over_rule": round(final_gain["gain"], 4),
                "ci95": [round(final_gain["ci95"][0], 4), round(final_gain["ci95"][1], 4)],
                "test_cells": final_gain["cells"],
            },
        }

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "split_integrity.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    c = report["cutoffs"]
    lines = [
        "# 4-Way Split Integrity Report — Zero Test Reuse",
        "",
        f"Generated `{report['generated_at']}` by `evaluation/split_integrity_eval.py` across `{report['cells']}` cells (`{report['rows_total']:,}` rows).",
        "",
        "## Chronological Partition Design (Strict Separation of Roles)",
        "",
        "| Slice | Time Share | Cutoff Window | Operational / Scientific Role | Decision Reuse? |",
        "|---|---|---|---|---|",
        f"| **1. Train** | `0% – 60%` | `< {c['train_end_val_start_60pct']}` | Fit candidate parameters & class weights | Training only |",
        f"| **2. Validation** | `60% – 75%` | `[{c['train_end_val_start_60pct']}, {c['val_end_gate_start_75pct']})` | Candidate model selection (`XGBoost d5`, `XGBoost d3`, `HistGB`) | Selection only |",
        f"| **3. Promotion Gate Holdout** | `75% – 90%` | `[{c['val_end_gate_start_75pct']}, {c['gate_end_final_test_start_90pct']})` | Champion vs. Challenger operational promotion decision | Promotion gate only |",
        f"| **4. Final Scientific Test** | `90% – 100%` | `>= {c['gate_end_final_test_start_90pct']}` | **Untouched final scientific evaluation** | **NEVER used for any decision** |",
        "",
        "> Boundary rows whose `+1h / +3h / +6h` target timestamp reaches or crosses the next cutoff are purged at every split boundary.",
        "",
        "## Results Across Slices (No Test Reuse)",
        "",
        "| Task | Train / Val / Gate / Final Rows | Selected on Val (`Val F1`) | Promotion Holdout (`Model` vs `Rule` F1) | Untouched Final Test (`Model` vs `Rule` F1) | Final Test F1 Gain (95% CI) |",
        "|---|---|---|---|---|---|",
    ]
    for task, tr_info in report["tasks"].items():
        rw = tr_info["rows"]
        w = tr_info["selected_on_val"]
        vf1 = tr_info["val_f1_by_candidate"][w]
        pg = tr_info["promotion_gate_holdout"]
        ft = tr_info["final_untouched_scientific_test"]
        lines.append(
            f"| `{task}` | `{rw['train']:,}` / `{rw['val_selection']:,}` / `{rw['promotion_gate_holdout']:,}` / `{rw['final_scientific_test']:,}` "
            f"| `{w}` (`{vf1:.3f}`) | `{pg['challenger_f1']:.3f}` vs `{pg['rule_baseline_f1']:.3f}` "
            f"| **`{ft['model_f1']:.3f}`** vs `{ft['rule_baseline_f1']:.3f}` "
            f"| `{ft['f1_gain_over_rule']:+.4f}` (`[{ft['ci95'][0]:+.4f}, {ft['ci95'][1]:+.4f}]`) |"
        )

    lines += [
        "",
        "## Codebase Enforcement",
        "",
        "- **`mlops_pipeline/train.py` (`split_chronological_4way`)**: enforces `60% Train / 15% Val / 15% Promotion Gate Holdout / 10% Final Scientific Test`; `champion_challenger_gate()` receives only `(X_gate, y_gate)`.",
        "- **`fastapi_app/services/upload_service.py` (`split_uploaded_dataset`)**: automatically selects `temporal_cell_aware_4way` / `temporal_4way` when timestamps exist, `group_cell_aware_4way` when cell IDs exist without timestamps, and `stratified_iid_4way` only for generic i.i.d. tables, evaluating promotion exclusively on `X_gate`.",
    ]
    (OUT / "SPLIT_INTEGRITY.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
