"""
Trains and evaluates the early-warning models served by fastapi_app/early_warning.py.

    python evaluation/early_warning_train.py [--max-cells 1500]

- Measured KPIs only, features identical to serving (tests/test_early_warning.py).
- Time order: train < validation < test, labels purged at each boundary; 20 % of
  the cells are never seen in training.
- Thresholds are chosen on validation only: the lowest one reaching the target precision.
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost
from sklearn.metrics import average_precision_score, precision_recall_curve

import evaluate as E

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "fastapi_app"))
from early_warning import FEATURES, HORIZONS, KPIS, LONG, MODEL_DIR  # noqa: E402

TARGET = 0.85          # all rows
TARGET_HEALTHY = 0.75  # rows of cells with no fault yet: the warnings the API raises
MIN_WARNINGS = 100     # validation warnings a threshold must rest on


def build(df: pd.DataFrame) -> pd.DataFrame:
    """The vectorised equivalent of early_warning.feature_row for whole histories."""
    df = E.build(df)
    g = df.groupby('cell_id', sort=False)
    extra = {}
    for k in LONG:
        roll = g[k].rolling(24, min_periods=1)
        extra[f'{k}_mean24'] = roll.mean().reset_index(level=0, drop=True)
        extra[f'{k}_worst24'] = (roll.max() if k == 'kpi_dcr' else roll.min()).reset_index(level=0, drop=True)
    for w in (6, 24):
        extra[f'fault_rate{w}'] = g['y_now'].rolling(w, min_periods=1).mean().reset_index(level=0, drop=True)
    for h in HORIZONS:
        extra[f'fault_yday_{h}'] = g['y_now'].shift(24 - h)
    df = pd.concat([df, pd.DataFrame(extra)], axis=1)
    # Serving fills a KPI that was never sent with its healthy value.
    df[KPIS] = df[KPIS].fillna(100.0)
    return df


def lowest_threshold(y, prob, target) -> float:
    p, _, thresholds = precision_recall_curve(y, prob)
    warnings = len(prob) - np.searchsorted(np.sort(prob), thresholds)
    supported = np.where(warnings >= MIN_WARNINGS, p[:-1], 0)
    ok = supported >= min(target, supported.max())  # unreachable target: the most precise supported threshold
    return float(thresholds[np.argmax(ok)])


def score(y, warn, healthy_now) -> dict:
    s = E.scores(y, warn)
    h = E.scores(y[healthy_now], warn[healthy_now])
    return {"precision": s["precision"], "recall": s["recall"], "f1": s["f1"], "rows": s["n"],
            "warnings": int(warn.sum()), "healthy_now": {"precision": h["precision"], "recall": h["recall"],
                                                         "warnings": int(warn[healthy_now].sum())}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--csv', default=str(ROOT / 'Dataset_Clean_ML.csv'))
    ap.add_argument('--max-cells', type=int, default=1500)
    ap.add_argument('--seed', type=int, default=42)
    a = ap.parse_args()

    df = build(E.sample_cells(E.load(Path(a.csv)), a.max_cells, a.seed))
    cells = df['cell_id'].unique()
    unseen = set(np.random.default_rng(a.seed).choice(cells, len(cells) // 5, replace=False))
    seen = ~df['cell_id'].isin(unseen)
    ts, val_cut, test_cut = df['timestamp'], df['timestamp'].quantile(0.65), df['timestamp'].quantile(0.8)

    MODEL_DIR.mkdir(exist_ok=True)
    report = {"generated_at": datetime.now(timezone.utc).isoformat(), "features": FEATURES,
              "xgboost": xgboost.__version__, "cells": len(cells), "unseen_cells": len(unseen),
              "validation_from": str(val_cut), "test_from": str(test_cut), "target_precision": TARGET, "target_precision_healthy_now": TARGET_HEALTHY,
              "label": "threshold rule, not confirmed trouble tickets", "horizons": {}}
    for h in HORIZONS:
        target, step = df[f'y_next_{h}h'], pd.Timedelta(hours=h)
        ok = target.notna()
        train = ok & seen & (ts + step < val_cut)
        val = ok & seen & (ts >= val_cut) & (ts + step < test_cut)
        model = E.fit_xgb(df.loc[train, FEATURES], target[train].astype(int), a.seed)
        y_val, p_val = target[val].astype(int).to_numpy(), model.predict_proba(df.loc[val, FEATURES])[:, 1]
        healthy = df.loc[val, 'y_now'].to_numpy() == 0
        threshold = lowest_threshold(y_val, p_val, TARGET)
        threshold_healthy = lowest_threshold(y_val[healthy], p_val[healthy], TARGET_HEALTHY)
        entry = {"threshold": threshold, "threshold_healthy": threshold_healthy, "train_rows": int(train.sum()), "validation_rows": int(val.sum()), "test": {}}
        for name, mask in (("known_cells", ok & seen & (ts >= test_cut)), ("unseen_cells", ok & ~seen & (ts >= test_cut))):
            y = target[mask].astype(int).to_numpy()
            now = df.loc[mask, 'y_now'].to_numpy()
            prob = model.predict_proba(df.loc[mask, FEATURES])[:, 1]
            warn = (prob >= np.where(now == 0, threshold_healthy, threshold)).astype(int)
            entry["test"][name] = {"fault_share": float(y.mean()), "pr_auc": float(average_precision_score(y, prob)),
                                   "model": score(y, warn, now == 0), "rule_fault_continues": score(y, now, now == 0),
                                   "f1_gain_over_rule": E.bootstrap_gain(df.loc[mask, 'cell_id'].to_numpy(), y, now, warn, a.seed)}
        report["horizons"][str(h)] = entry
        model.get_booster().save_model(str(MODEL_DIR / f"horizon_{h}.json"))
    (MODEL_DIR / "meta.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    (E.OUT / "early_warning.json").write_text(json.dumps(report, indent=1), encoding="utf-8")

    L = ["# Early warning (the models served by the API)", "",
         f"Generated {report['generated_at']} by `evaluation/early_warning_train.py`: {len(cells)} cells, "
         f"{len(unseen)} of them never seen in training. Thresholds chosen on validation for precision ≥ {TARGET} overall and ≥ {TARGET_HEALTHY} on cells that are healthy now.", "",
         "| Horizon | Test cells | Faults | Precision | Recall | F1 | Rule F1 | F1 gain (95% CI) | Precision, healthy now | Recall, healthy now |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for h, e in report["horizons"].items():
        for name, t in e["test"].items():
            m, g = t["model"], t["f1_gain_over_rule"]
            L.append(f"| +{h} readings | {name.replace('_', ' ')} | {t['fault_share']:.1%} | {m['precision']:.3f} | {m['recall']:.3f} | "
                     f"{m['f1']:.3f} | {t['rule_fault_continues']['f1']:.3f} | {g['gain']:+.3f} [{g['ci95'][0]:+.3f}, {g['ci95'][1]:+.3f}] | "
                     f"{m['healthy_now']['precision']:.3f} | {m['healthy_now']['recall']:.3f} |")
    L += ["", "- **Healthy now** is the harder and more useful case: the cell has no fault yet when the warning is given.",
          "- The rule says \"a cell in fault now stays in fault\", so it can never warn about a healthy cell.",
          "- The label is the threshold rule, not confirmed trouble tickets."]
    (E.OUT / "EARLY_WARNING.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))


if __name__ == '__main__':
    main()
