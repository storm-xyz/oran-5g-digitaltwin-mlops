"""
Per-cell error of the hourly next-reading forecast on the real KPIs.

The API serves one horizon, the next hourly reading (h = 1). h = 2 and 3 are
measured only to show how the error grows. Methods compared:
  persistence  last value
  mean6        mean of the last 6 hours (what forecaster.py serves)
  linear6      least-squares trend over the last 6 hours

    python evaluation/forecast_eval.py [--max-cells 2000]
"""

import argparse
import json
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from evaluate import HERE, KPIS, OUT, load, sample_cells

WINDOW, HORIZONS = 6, (1, 2, 3)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--csv', default=str(HERE.parent / 'Dataset_Clean_ML.csv'))
    ap.add_argument('--max-cells', type=int, default=2000)
    a = ap.parse_args()
    df = sample_cells(load(a.csv), a.max_cells, 42)
    df = df.dropna(subset=['timestamp', 'cell_id']).drop_duplicates(['cell_id', 'timestamp'])

    x = np.arange(WINDOW) - (WINDOW - 1) / 2
    errors = {}  # (kpi, horizon, method) -> list of per-cell error arrays
    for _, cell in df.groupby('cell_id', sort=False):
        # regular hourly grid so a horizon is always real hours; gaps stay NaN
        series = cell.set_index('timestamp')[KPIS].sort_index().asfreq('h')
        if len(series) < WINDOW + max(HORIZONS):
            continue
        for kpi in KPIS:
            v = series[kpi].to_numpy(dtype=float)
            windows = np.lib.stride_tricks.sliding_window_view(v, WINDOW)
            for h in HORIZONS:
                w, y = windows[:-h], v[WINDOW - 1 + h:]
                ok = ~np.isnan(w).any(axis=1) & ~np.isnan(y)
                if not ok.any():
                    continue
                w, y = w[ok], y[ok]
                slope = w @ x / (x @ x)
                preds = {'persistence': w[:, -1], 'mean6': w.mean(axis=1),
                         'linear6': w.mean(axis=1) + slope * (x[-1] + h)}
                for name, p in preds.items():
                    errors.setdefault((kpi, h, name), []).append(p - y)

    rows = []
    for (kpi, h, name), per_cell in errors.items():
        e = np.concatenate(per_cell)
        cell_mae = np.array([np.abs(c).mean() for c in per_cell])
        rows.append({'kpi': kpi, 'horizon_h': h, 'method': name, 'n': int(len(e)), 'cells': len(per_cell),
                     'mae': float(np.abs(e).mean()), 'rmse': float(np.sqrt((e ** 2).mean())),
                     'cell_mae_median': float(np.median(cell_mae)),
                     'cell_mae_p90': float(np.quantile(cell_mae, 0.9))})
    res = pd.DataFrame(rows)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'forecast_metrics.json').write_text(json.dumps(rows, indent=2), encoding='utf-8')

    L = ["# Hourly next-reading forecast — per-cell error on real KPIs", "",
         f"Generated {datetime.now(timezone.utc).isoformat()} by `evaluation/forecast_eval.py` "
         f"({df['cell_id'].nunique()} cells).", "",
         "Scope: the project forecasts the **next hourly reading** (h = 1), the only horizon the API serves. "
         "h = 2 and 3 show how the error grows. The data is hourly, so no shorter horizon is offered or claimed.", "",
         "| KPI | h | persistence MAE / RMSE | mean6 MAE / RMSE | linear6 MAE / RMSE | best (MAE) |",
         "|---|---|---|---|---|---|"]
    for (kpi, h), g in res.groupby(['kpi', 'horizon_h']):
        m = g.set_index('method')
        cell = lambda n: f"{m.loc[n, 'mae']:.3f} / {m.loc[n, 'rmse']:.3f}"
        L.append(f"| {kpi} | {h} | {cell('persistence')} | {cell('mean6')} | {cell('linear6')} | {m['mae'].idxmin()} |")
    wins = res.loc[res.groupby(['kpi', 'horizon_h'])['mae'].idxmin(), 'method'].value_counts()
    L += ["", "Best method count: " + ", ".join(f"{k}={v}" for k, v in wins.items())]
    (OUT / 'FORECAST.md').write_text("\n".join(L) + "\n", encoding='utf-8')
    print("\n".join(L[-20:]))


if __name__ == '__main__':
    main()
