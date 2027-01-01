"""
Offline replay on the real KPIs: no retraining vs periodic vs drift-triggered.

Task: next-hour anomaly (T2 of evaluate.py). Every BLOCK hours the policy may
retrain on the last TRAIN hours (labels already known), then predicts the block.
Drift = share of KPIs whose two-sample KS statistic vs the training window
exceeds 0.1; retrain when the share exceeds a threshold (30% in the live
pipeline, which uses Evidently on twin telemetry).

Scenarios. The first is the data as measured. The other two change the INPUT of
the model from SHIFT_H on; labels always come from the original values.
  real            nothing changed
  traffic_shift   throughput halves (load change: KPIs move, their meaning does not)
  counter_change  three success-rate counters start reporting failures (100 - x),
                  so what the model learned about them becomes wrong

    python evaluation/retraining_eval.py [--max-cells 2000]
"""

import argparse
import json
from datetime import datetime, timezone

import numpy as np
import pandas as pd
from scipy.stats import ks_2samp
from sklearn.metrics import f1_score

from evaluate import HERE, KPIS, OUT, bootstrap_gain, build, feature_sets, fit_xgb, load, sample_cells

TRAIN_H, BLOCK_H, SHIFT_H = 36, 12, 60
THRESHOLDS = (0.10, 0.20, 0.30, 0.50)
LIVE_THRESHOLD = 0.30
FLIPPED = ('handover_success_rate', 'kpi_rrc_sr', 'cell_availability')


def shifted(df: pd.DataFrame, scenario: str, since) -> pd.DataFrame:
    """Applies the scenario to a KPI and to its rolling/lag features, never to the labels."""
    if scenario == 'real':
        return df
    df = df.copy()
    after = df['timestamp'] >= since
    kpis = FLIPPED if scenario == 'counter_change' else ('dl_throughput_mbps', 'ul_throughput_mbps')
    for kpi in kpis:
        df.loc[after, kpi] = 100 - df.loc[after, kpi] if scenario == 'counter_change' else df.loc[after, kpi] * 0.5
        g = df.groupby('cell_id', sort=False)[kpi]
        df[f'{kpi}_roll5'] = g.transform(lambda x: x.rolling(5, min_periods=1).mean())
        df[f'{kpi}_lag1'] = g.shift(1).fillna(df[kpi])
    return df


def replay(df, feats, start, end, policies):
    hour = pd.Timedelta(hours=1)
    models, results = {}, {}

    def between(lo, hi):
        return df[(df['timestamp'] >= lo) & (df['timestamp'] < hi)]

    def window(t):
        return between(t - TRAIN_H * hour, t - hour)  # purge: label is t+1

    def model_at(t):  # policies that train at the same moment share the model
        if t not in models:
            w = window(t)
            models[t] = fit_xgb(w[feats].fillna(0), w['y_next'].astype(int), 42)
        return models[t]

    for name, threshold in policies.items():
        trained_at, trainings, blocks, scored = None, [], [], []
        t = start + TRAIN_H * hour
        while t <= end:
            share = None
            if trained_at is not None:
                reference, recent = window(trained_at), between(t - BLOCK_H * hour, t)
                share = float(np.mean([ks_2samp(reference[k].dropna(), recent[k].dropna()).statistic > 0.1
                                       for k in KPIS]))
            if trained_at is None or name == 'periodic' or (threshold is not None and share > threshold):
                trained_at = t
                trainings.append(str(t))
            test = between(t, t + BLOCK_H * hour)
            if len(test):
                part = pd.DataFrame({'cell_id': test['cell_id'], 'timestamp': test['timestamp'],
                                     'y': test['y_next'].astype(int),
                                     'pred': model_at(trained_at).predict(test[feats].fillna(0))})
                scored.append(part)
                blocks.append({'start': str(t), 'f1': float(f1_score(part['y'], part['pred'])), 'drift_share': share})
            t += BLOCK_H * hour
        rows = pd.concat(scored, ignore_index=True)
        late = rows[rows['timestamp'] >= start + SHIFT_H * hour]
        results[name] = {'f1': float(f1_score(rows['y'], rows['pred'])),
                         'f1_after_shift_time': float(f1_score(late['y'], late['pred'])),
                         'trainings': len(trainings), 'trained_at': trainings, 'blocks': blocks, 'rows': rows}
    static = results['static']['rows']
    for r in results.values():
        rows = r.pop('rows')
        r['rows_scored'] = len(rows)
        r['vs_static'] = bootstrap_gain(rows['cell_id'].to_numpy(), rows['y'].to_numpy(),
                                        static['pred'].to_numpy(), rows['pred'].to_numpy(), 42)
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--csv', default=str(HERE.parent / 'Dataset_Clean_ML.csv'))
    ap.add_argument('--max-cells', type=int, default=2000)
    a = ap.parse_args()
    df = build(sample_cells(load(a.csv), a.max_cells, 42))
    feats, _ = feature_sets(df)['T2_early_warning']
    start, end = df['timestamp'].min(), df['timestamp'].max()
    since = start + pd.Timedelta(hours=SHIFT_H)
    policies = {'static': None, 'periodic': None, **{f'drift>{t:.0%}': t for t in THRESHOLDS}}

    results = {}
    for scenario in ('real', 'traffic_shift', 'counter_change'):
        results[scenario] = replay(shifted(df, scenario, since).dropna(subset=['y_next']), feats, start, end, policies)
        print(scenario, {k: (round(v['f1'], 4), v['trainings']) for k, v in results[scenario].items()}, flush=True)

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'retraining_metrics.json').write_text(json.dumps(results, indent=2), encoding='utf-8')
    titles = {'real': '1. Real data, unchanged',
              'traffic_shift': f'2. Synthetic: throughput halves after hour {SHIFT_H}',
              'counter_change': f'3. Synthetic: three success-rate counters are reported as failures after hour {SHIFT_H}'}
    L = ["# Adaptive retraining — when it helps and when it does not", "",
         f"Generated {datetime.now(timezone.utc).isoformat()} by `evaluation/retraining_eval.py` "
         f"({df['cell_id'].nunique()} LTE cells, {TRAIN_H}h training window, a decision every {BLOCK_H}h, next-hour label).", "",
         f"`drift>{LIVE_THRESHOLD:.0%}` is the live pipeline's threshold. \"vs static\" is the F1 difference over the whole "
         "replay with a 95% bootstrap interval over cells; it is a real difference only when the interval excludes 0."]
    for scenario, title in titles.items():
        L += ["", f"## {title}", "", "| Policy | F1 (all) | F1 (after hour 60) | Trainings | vs static [95% CI] |", "|---|---|---|---|---|"]
        for name, r in results[scenario].items():
            g = r['vs_static']
            ci = "—" if name == 'static' else f"{g['gain']:+.4f} [{g['ci95'][0]:+.4f}, {g['ci95'][1]:+.4f}]"
            L.append(f"| {name} | {r['f1']:.4f} | {r['f1_after_shift_time']:.4f} | {r['trainings']} | {ci} |")
    L += ["", "## Limits", "",
          "- The data covers about 4 days, so nothing here says how the policies behave over weeks.",
          "- Scenarios 2 and 3 are constructed. They show how the mechanism reacts, not how often such changes happen.",
          "- What the drift policy controls is **how often training runs**. It is not claimed to give a better F1 than periodic retraining."]
    (OUT / 'RETRAINING.md').write_text("\n".join(L) + "\n", encoding='utf-8')
    print("\n".join(L))


if __name__ == '__main__':
    main()
