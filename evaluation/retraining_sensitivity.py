"""
Drift-threshold sensitivity and controlled-shift test for adaptive retraining.

Extends retraining_eval.py (where KS>0.1 never crossed 30% on the 4-day natural
dataset) by evaluating two things honestly:
  1. Natural 4-day replay across drift-share thresholds (0.05..0.30).
  2. Controlled covariate-shift scenario (SYNTHETIC shift applied at block >= 2,
     explicitly flagged as synthetic) proving whether the drift-triggered policy
     detects real shift, triggers retraining, and recovers F1 vs static/periodic.

    python evaluation/retraining_sensitivity.py [--max-cells 2000]
"""

import argparse
import json
from datetime import datetime, timezone

import numpy as np
import pandas as pd
from scipy.stats import ks_2samp
from sklearn.metrics import f1_score

from evaluate import HERE, KPIS, OUT, build, feature_sets, fit_xgb, load, rule_label, sample_cells

TRAIN_H, BLOCK_H = 36, 12
KS_THRESH = 0.1


def run_policy(df, feats, policy, share_threshold=0.30, shift_after_block=None):
    hour = pd.Timedelta(hours=1)
    start, end = df["timestamp"].min(), df["timestamp"].max()
    shift_time = start + (TRAIN_H + shift_after_block * BLOCK_H) * hour if shift_after_block is not None else None

    def apply_shift(frame):
        if shift_time is None:
            return frame
        f = frame.copy()
        mask = f["timestamp"] >= shift_time
        if not mask.any():
            return f
        # Controlled synthetic covariate shift (explicitly labeled in report):
        # degrades radio KPIs moderately to mimic a real network regime change
        # (e.g. peak event / gradual RF degradation) while keeping both classes.
        for col in ("dl_throughput_mbps", "ul_throughput_mbps"):
            if col in f.columns:
                f.loc[mask, col] = f.loc[mask, col] * 0.65
        if "kpi_dcr" in f.columns:
            f.loc[mask, "kpi_dcr"] = f.loc[mask, "kpi_dcr"] * 1.8 + 0.015
        if "kpi_rrc_sr" in f.columns:
            f.loc[mask, "kpi_rrc_sr"] = (f.loc[mask, "kpi_rrc_sr"] - 0.5).clip(lower=0.0)
        if "handover_success_rate" in f.columns:
            f.loc[mask, "handover_success_rate"] = (f.loc[mask, "handover_success_rate"] - 1.5).clip(lower=0.0)
        # Recompute the threshold-rule label for ALL rows (avoids NaN on pre-shift rows)
        f["is_anomaly"] = rule_label(f).astype(int)
        # Keep next-hour label aligned inside shifted regime without leakage
        f = f.sort_values(["cell_id", "timestamp"])
        f["y_next"] = f.groupby("cell_id")["is_anomaly"].shift(-1)
        return f.dropna(subset=["y_next"])

    work = apply_shift(df)

    def between(lo, hi):
        return work[(work["timestamp"] >= lo) & (work["timestamp"] < hi)]

    model = reference = None
    y_true, y_pred, blocks, retrains = [], [], [], 0
    post_shift_true, post_shift_pred = [], []
    t = start + TRAIN_H * hour
    while t <= end:
        window = between(t - TRAIN_H * hour, t - hour)  # purge: next-hour label
        share = None
        if reference is not None:
            recent = between(t - BLOCK_H * hour, t)
            if len(recent):
                share = float(
                    np.mean(
                        [
                            ks_2samp(reference[k].dropna(), recent[k].dropna()).statistic > KS_THRESH
                            for k in KPIS
                        ]
                    )
                )
        should_retrain = (
            model is None
            or policy == "periodic"
            or (policy == "drift" and share is not None and share > share_threshold)
        )
        if should_retrain and len(window) >= 100 and window["y_next"].nunique() >= 2:
            model = fit_xgb(window[feats].fillna(0), window["y_next"].astype(int), 42)
            reference = window
            retrains += 1
        test = between(t, t + BLOCK_H * hour)
        if len(test):
            pred = model.predict(test[feats].fillna(0))
            yt = test["y_next"].astype(int)
            y_true.extend(yt)
            y_pred.extend(pred)
            if shift_time is not None and t >= shift_time:
                post_shift_true.extend(yt)
                post_shift_pred.extend(pred)
            blocks.append(
                {
                    "start": str(t),
                    "f1": round(float(f1_score(yt, pred)), 4),
                    "drift_share": round(share, 4) if share is not None else None,
                    "retrained": bool(should_retrain),
                }
            )
        t += BLOCK_H * hour

    res = {
        "policy": policy,
        "share_threshold": share_threshold if policy == "drift" else None,
        "f1_overall": round(float(f1_score(y_true, y_pred)), 4),
        "trainings": retrains,
        "rows_scored": len(y_true),
        "blocks": blocks,
    }
    if post_shift_true:
        res["f1_post_shift"] = round(float(f1_score(post_shift_true, post_shift_pred)), 4)
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default=str(HERE.parent / "Dataset_Clean_ML.csv"))
    ap.add_argument("--max-cells", type=int, default=2000)
    args = ap.parse_args()

    df = build(sample_cells(load(args.csv), args.max_cells, 42)).dropna(subset=["y_next"])
    feats, _ = feature_sets(df)["T2_early_warning"]

    natural = [
        run_policy(df, feats, "static"),
        run_policy(df, feats, "periodic"),
    ] + [
        run_policy(df, feats, "drift", share_threshold=th)
        for th in (0.05, 0.10, 0.15, 0.20, 0.30)
    ]

    # Controlled synthetic regime shift after block 2 (explicitly labeled synthetic)
    controlled_shift = [
        run_policy(df, feats, "static", shift_after_block=2),
        run_policy(df, feats, "periodic", shift_after_block=2),
        run_policy(df, feats, "drift", share_threshold=0.30, shift_after_block=2),
    ]

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "cells": int(df["cell_id"].nunique()),
        "train_hours": TRAIN_H,
        "block_hours": BLOCK_H,
        "ks_statistic_threshold": KS_THRESH,
        "natural_4day_sensitivity": natural,
        "controlled_synthetic_shift": {
            "simulated_shift": True,
            "shift_after_block": 2,
            "description": (
                "Synthetic covariate shift applied at block >= 2 (DL/UL x0.65, DCR x1.8+0.015, "
                "RRC SR -0.5pp, HOSR -1.5pp) to verify drift trigger responsiveness while keeping both classes."
            ),
            "results": controlled_shift,
        },
    }

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "retraining_sensitivity.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    lines = [
        "# Adaptive Retraining — Threshold Sensitivity & Controlled Shift",
        "",
        f"Generated {report['generated_at']} ({report['cells']} cells, {TRAIN_H}h window, {BLOCK_H}h blocks, KS > {KS_THRESH}).",
        "",
        "## 1. Natural 4-day replay (real KPIs)",
        "",
        "| Policy | Drift threshold | F1 (next hour) | Trainings |",
        "|---|---|---|---|",
    ]
    for r in natural:
        th = f"{r['share_threshold']:.2f}" if r["share_threshold"] is not None else "—"
        lines.append(f"| {r['policy']} | {th} | {r['f1_overall']:.4f} | {r['trainings']} |")

    lines += [
        "",
        "## 2. Controlled synthetic covariate shift (after block 2)",
        "",
        "> Explicitly **simulated** regime shift to test whether drift-triggered retraining fires and adapts when distribution truly shifts.",
        "",
        "| Policy | Drift threshold | Overall F1 | Post-shift F1 | Trainings |",
        "|---|---|---|---|---|",
    ]
    for r in controlled_shift:
        th = f"{r['share_threshold']:.2f}" if r["share_threshold"] is not None else "—"
        lines.append(
            f"| {r['policy']} | {th} | {r['f1_overall']:.4f} | {r.get('f1_post_shift', '—')} | {r['trainings']} |"
        )
    lines += [
        "",
        "Note: On natural 4-day data KS-based drift is mild; the controlled shift test demonstrates trigger mechanics only, not multi-month real-world drift frequency.",
    ]
    (OUT / "RETRAINING_SENSITIVITY.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
