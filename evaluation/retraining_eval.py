"""
Offline replay on the real KPIs: no retraining vs periodic vs drift-triggered.

Task: next-hour anomaly (T2 of evaluate.py). Every BLOCK hours the policy may
retrain on the last TRAIN hours (labels already known), then predicts the block.
Drift = share of KPIs whose two-sample KS statistic vs the training window
exceeds 0.1; retrain when the share exceeds 30% (same share threshold as the
live pipeline; the live one uses Evidently on twin telemetry).

    python evaluation/retraining_eval.py [--max-cells 2000]
"""

import argparse
import json
from datetime import datetime, timezone

import numpy as np
import pandas as pd
from scipy.stats import ks_2samp
from sklearn.metrics import f1_score

from evaluate import HERE, KPIS, OUT, build, feature_sets, fit_xgb, load, sample_cells

TRAIN_H, BLOCK_H = 36, 12


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--csv', default=str(HERE.parent / 'Dataset_Clean_ML.csv'))
    ap.add_argument('--max-cells', type=int, default=2000)
    a = ap.parse_args()
    df = build(sample_cells(load(a.csv), a.max_cells, 42)).dropna(subset=['y_next'])
    feats, _ = feature_sets(df)['T2_early_warning']
    hour = pd.Timedelta(hours=1)
    start, end = df['timestamp'].min(), df['timestamp'].max()

    def between(lo, hi):
        return df[(df['timestamp'] >= lo) & (df['timestamp'] < hi)]

    results = {}
    for policy in ('static', 'periodic', 'drift'):
        model = reference = None
        y_true, y_pred, blocks, retrains = [], [], [], 0
        t = start + TRAIN_H * hour
        while t <= end:
            window = between(t - TRAIN_H * hour, t - hour)  # purge: label is t+1
            share = None
            if reference is not None:
                recent = between(t - BLOCK_H * hour, t)
                share = float(np.mean([ks_2samp(reference[k].dropna(), recent[k].dropna()).statistic > 0.1
                                       for k in KPIS]))
            if model is None or policy == 'periodic' or (policy == 'drift' and share > 0.30):
                model = fit_xgb(window[feats].fillna(0), window['y_next'].astype(int), 42)
                reference = window
                retrains += 1
            test = between(t, t + BLOCK_H * hour)
            if len(test):
                pred = model.predict(test[feats].fillna(0))
                y_true.extend(test['y_next'].astype(int))
                y_pred.extend(pred)
                blocks.append({'start': str(t), 'f1': float(f1_score(test['y_next'].astype(int), pred)),
                               'drift_share': share})
            t += BLOCK_H * hour
        results[policy] = {'f1': float(f1_score(y_true, y_pred)), 'trainings': retrains,
                           'rows_scored': len(y_true), 'blocks': blocks}

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'retraining_metrics.json').write_text(json.dumps(results, indent=2), encoding='utf-8')
    L = ["# Adaptive retraining — offline replay on real KPIs", "",
         f"Generated {datetime.now(timezone.utc).isoformat()} by `evaluation/retraining_eval.py` "
         f"({df['cell_id'].nunique()} cells, {TRAIN_H}h training window, {BLOCK_H}h blocks).", "",
         "| Policy | F1 (next hour) | Trainings (incl. initial) |", "|---|---|---|"]
    L += [f"| {k} | {v['f1']:.4f} | {v['trainings']} |" for k, v in results.items()]
    L += ["", "The dataset covers only ~4 days, so this shows short-term behaviour, not long-term drift."]
    (OUT / 'RETRAINING.md').write_text("\n".join(L) + "\n", encoding='utf-8')
    print("\n".join(L))


if __name__ == '__main__':
    main()
