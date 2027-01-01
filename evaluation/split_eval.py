"""
Separate promotion holdout and final test, checked on the real KPIs.

Uses the splitter of the CSV upload path (fastapi_app/services/data_split.py) on
the next-hour task, where the label is not a function of the inputs. For each
strategy it reports the F1 on the promotion holdout (what the gate sees) and on
the final test (reported only), and what the old random split would have claimed.

    python evaluation/split_eval.py [--max-cells 1000]
"""

import argparse
import json
import sys
from datetime import datetime, timezone

import pandas as pd
from sklearn.metrics import f1_score

from evaluate import HERE, OUT, build, feature_sets, fit_xgb, load, sample_cells

sys.path.insert(0, str(HERE.parent / 'fastapi_app'))
from services.data_split import SLICES, split_dataset  # noqa: E402


def overlap(df, parts):
    """Rows, cells and time ranges shared by the training rows and the final test."""
    train, test = df.iloc[parts['train']], df.iloc[parts['test']]
    return {'rows': len(set(parts['train']) & set(parts['test'])),
            'cells': len(set(train['cell_id']) & set(test['cell_id'])),
            'time_forward': bool(train['timestamp'].max() < test['timestamp'].min())}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--csv', default=str(HERE.parent / 'Dataset_Clean_ML.csv'))
    ap.add_argument('--max-cells', type=int, default=1000)
    a = ap.parse_args()
    df = build(sample_cells(load(a.csv), a.max_cells, 42)).dropna(subset=['y_next']).reset_index(drop=True)
    feats, _ = feature_sets(df)['T2_early_warning']
    X, y = df[feats].fillna(0), df['y_next'].astype(int)

    results = {}
    for wanted, times, cells in (('temporal', df['timestamp'], df['cell_id']), ('group', None, df['cell_id']),
                                 ('stratified_random', None, None)):
        split = split_dataset(y, times, cells)
        assert split['strategy'] == wanted, split
        parts = split['parts']
        used = [r for rows in parts.values() for r in rows]
        assert len(used) == len(set(used)), 'a row is in two slices'
        train = parts['train']
        if wanted == 'temporal':  # the label is one hour ahead: drop training rows whose label is in the next slice
            cut = df['timestamp'].iloc[parts['val']].min()
            train = train[(df['timestamp'].iloc[train] + pd.Timedelta(hours=1) < cut).to_numpy()]
        model = fit_xgb(X.iloc[train], y.iloc[train], 42)
        f1 = {name: float(f1_score(y.iloc[rows], model.predict(X.iloc[rows])))
              for name, rows in parts.items() if name != 'train'}
        results[wanted] = {'rows': {k: int(len(v)) for k, v in parts.items()}, 'f1': f1,
                           'rule_f1_on_test': float(f1_score(y.iloc[parts['test']], df['y_now'].iloc[parts['test']])),
                           'train_vs_test': overlap(df, parts)}
        if wanted == 'temporal':
            results[wanted]['periods'] = {n: [str(df['timestamp'].iloc[parts[n]].min()), str(df['timestamp'].iloc[parts[n]].max())]
                                          for n in SLICES}

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'split_metrics.json').write_text(json.dumps(results, indent=2), encoding='utf-8')
    t = results['temporal']
    L = ["# Promotion holdout and final test are separate", "",
         f"Generated {datetime.now(timezone.utc).isoformat()} by `evaluation/split_eval.py` "
         f"({df['cell_id'].nunique()} LTE cells, next-hour label).", "",
         "| Slice | Used for | Period | Rows |", "|---|---|---|---|"]
    use = {'train': 'fitting', 'val': 'choosing the model', 'promotion': 'champion/challenger gate', 'test': 'reporting only'}
    L += [f"| {n} | {use[n]} | {t['periods'][n][0]} → {t['periods'][n][1]} | {t['rows'][n]:,} |" for n in SLICES]
    L += [f"| unseen_cells | reporting only (cells absent from every other slice) | same as test | {t['rows']['unseen_cells']:,} |", "",
          "## F1 by split strategy", "",
          "| Strategy | Used when the file has | F1 promotion holdout | F1 final test | F1 unseen cells | Rule on final test | Cells in both train and test | Test is later than training |",
          "|---|---|---|---|---|---|---|---|"]
    when = {'temporal': 'timestamps', 'group': 'cells only', 'stratified_random': 'neither (old behaviour for every file)'}
    for name, r in results.items():
        unseen = f"{r['f1']['unseen_cells']:.4f}" if 'unseen_cells' in r['f1'] else '—'
        L.append(f"| {name} | {when[name]} | {r['f1']['promotion']:.4f} | {r['f1']['test']:.4f} | {unseen} | "
                 f"{r['rule_f1_on_test']:.4f} | {r['train_vs_test']['cells']} | {'yes' if r['train_vs_test']['time_forward'] else 'no'} |")
    L += ["", "No row is in two slices (asserted on every run and in `tests/test_data_splits.py`). The gate receives the promotion "
          "holdout only; the final test is computed for the report and plays no part in the decision.", "",
          "The strategies are tested on different rows, so their F1 values are not a ranking of models."]
    (OUT / 'SPLITS.md').write_text("\n".join(L) + "\n", encoding='utf-8')
    print("\n".join(L))


if __name__ == '__main__':
    main()
