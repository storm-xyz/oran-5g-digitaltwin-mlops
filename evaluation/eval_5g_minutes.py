"""Forecasts of real 5G radio KPIs 5, 10 and 15 minutes ahead (Lower_Layer_Data.db).

The rules were fixed before any test score was read:
  - The target is the 1-second KPI value exactly h seconds later for the same ue_id.
  - Features only use the past (trailing windows of 5 s, 1 min and 5 min).
  - The method of every KPI and horizon is chosen on 2025-06-25 (trained on the days
    before it), refitted on all days up to 2025-06-25, and tested once on later days.
  - 95% intervals resample 10-minute blocks of one ue_id, not rows, because
    neighbouring seconds are nearly the same reading.

    python evaluation/eval_5g_minutes.py
"""

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "evaluation" / "results"
RF = ["rsrp", "rsrq", "sinr", "rssi", "cqi", "dlMcs", "ulMcs", "dlBler", "ulBler", "ri", "phr", "pucchSnr", "puschSnr"]
TARGETS = ["sinr", "rsrp", "dlBler", "ulBler", "dlMcs"]
MINUTES = (5, 10, 15)
WINDOWS = (5, 60, 300)
VALIDATION_DAY = "2025-06-25"


def load():
    con = sqlite3.connect(f"file:{ROOT / 'Lower_Layer_Data.db'}?mode=ro&immutable=1", uri=True)
    raw = pd.read_sql_query("SELECT * FROM lower_layer_data", con)
    con.close()
    return raw


def build(raw):
    """One row per ue_id and second, with trailing time windows."""
    raw = raw.assign(sec=(raw["timestamp"] // 1000).astype("int64"))
    g = raw.groupby(["ue_id", "sec"], as_index=False)[RF].mean().sort_values(["ue_id", "sec"], ignore_index=True)
    when = pd.to_datetime(g["sec"], unit="s", utc=True)
    g["day"] = when.dt.strftime("%Y-%m-%d")
    # an outage of more than 5 s starts a new unbroken recording
    g["segment"] = (g.groupby("ue_id")["sec"].diff().fillna(1e9) > 5).cumsum()
    timed = g.set_index(when)
    for w in WINDOWS:
        rolled = timed.groupby("ue_id")[TARGETS].rolling(f"{w}s")
        mean, std = rolled.mean(), rolled.std().fillna(0.0)
        for t in TARGETS:
            g[f"{t}_mean{w}"] = mean[t].to_numpy()
            g[f"{t}_std{w}"] = std[t].to_numpy()
    return g


def pairs(g, seconds):
    future = g[["ue_id", "sec", "segment"] + TARGETS].assign(sec=g["sec"] - seconds)
    return g.merge(future, on=["ue_id", "sec"], suffixes=("", "_future"))


def features():
    return RF + [f"{t}_{s}{w}" for t in TARGETS for s in ("mean", "std") for w in WINDOWS]


def forecasts(train, test, t):
    x, x_test, anchor = train[features()], test[features()], f"{t}_mean60"
    change = train[f"{t}_future"] - train[anchor]
    ridge = make_pipeline(StandardScaler(), Ridge(alpha=500.0)).fit(x, change)
    trees = xgb.XGBRegressor(n_estimators=120, max_depth=3, learning_rate=0.03, reg_lambda=10.0, subsample=0.7,
                             colsample_bytree=0.7, random_state=42, n_jobs=4).fit(x, change)
    return {"last_value": test[t].to_numpy(),
            **{f"mean_{w}s": test[f"{t}_mean{w}"].to_numpy() for w in WINDOWS},
            "train_median": np.full(len(test), train[f"{t}_future"].median()),
            "ridge": test[anchor].to_numpy() + ridge.predict(x_test),
            "xgboost": test[anchor].to_numpy() + trees.predict(x_test)}


def errors(frame, preds, t):
    truth = frame[f"{t}_future"].to_numpy()
    return {m: np.abs(truth - p) for m, p in preds.items()}


def interval(diff, frame, seed=0, rounds=2000):
    """Bootstrap interval of the mean difference over 10-minute blocks of one ue_id."""
    block = frame["ue_id"].astype(str) + "/" + (frame["sec"] // 600).astype(str)
    grouped = pd.Series(diff).groupby(block.to_numpy()).agg(["sum", "size"]).to_numpy()
    pick = np.random.default_rng(seed).integers(0, len(grouped), (rounds, len(grouped)))
    means = grouped[pick, 0].sum(axis=1) / grouped[pick, 1].sum(axis=1)
    return [round(float(v), 4) for v in np.percentile(means, [2.5, 97.5])], len(grouped)


def main():
    g = build(load())
    rows = []
    for minutes in MINUTES:
        p = pairs(g, minutes * 60)
        before, val = p[p["day"] < VALIDATION_DAY], p[p["day"] == VALIDATION_DAY]
        train, test = p[p["day"] <= VALIDATION_DAY], p[p["day"] > VALIDATION_DAY].reset_index(drop=True)
        unbroken = (test["segment"] == test["segment_future"]).to_numpy()
        for t in TARGETS:
            val_mae = {m: float(e.mean()) for m, e in errors(val, forecasts(before, val, t), t).items()}
            chosen = min(val_mae, key=val_mae.get)
            err = errors(test, forecasts(train, test, t), t)
            ci, blocks = interval(err[chosen] - err["last_value"], test)
            rows.append({
                "minutes": minutes, "kpi": t, "chosen_on_validation": chosen,
                "rows": {"train_for_validation": len(before), "validation": len(val), "train": len(train),
                         "test": len(test), "test_blocks": blocks, "test_unbroken": int(unbroken.sum())},
                "test_mae": {m: round(float(e.mean()), 4) for m, e in err.items()},
                "test_mae_unbroken": {m: round(float(e[unbroken].mean()), 4) for m, e in err.items()} if unbroken.any() else None,
                "validation_mae": {m: round(v, 4) for m, v in val_mae.items()},
                "chosen_minus_last_value": round(float((err[chosen] - err["last_value"]).mean()), 4), "ci95": ci,
                "beats_last_value": ci[1] < 0,
                "lowest_on_test": min(err, key=lambda m: err[m].mean()),
                "test_sd": round(float(test[f"{t}_future"].std()), 4)})
    report = {"generated_at": datetime.now(timezone.utc).isoformat(), "validation_day": VALIDATION_DAY,
              "test_days": sorted(d for d in g["day"].unique() if d > VALIDATION_DAY), "results": rows}
    (OUT / "5g_minutes.json").write_text(json.dumps(report, indent=1), encoding="utf-8")

    wins = sum(r["beats_last_value"] for r in rows)
    learned_wins = sum(r["lowest_on_test"] in ("ridge", "xgboost") for r in rows)
    lines = ["# Real 5G radio KPIs, 5 / 10 / 15 minutes ahead", "",
             f"Generated {report['generated_at']} by `evaluation/eval_5g_minutes.py`. An offline evaluation: the API does not serve it.", "",
             f"The method is chosen on {VALIDATION_DAY} and tested once on {', '.join(report['test_days'])}. "
             "MAE, lower is better. Intervals are 95%, over 10-minute blocks.", "",
             "| Ahead | KPI | Test rows (blocks) | Chosen | Its MAE | Last value | Difference [95% CI] | Better than last value |",
             "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        m = r["test_mae"]
        lines.append(f"| {r['minutes']} min | {r['kpi']} | {r['rows']['test']:,} ({r['rows']['test_blocks']}) | {r['chosen_on_validation']} | "
                     f"{m[r['chosen_on_validation']]:.3f} | {m['last_value']:.3f} | {r['chosen_minus_last_value']:+.3f} [{r['ci95'][0]:+.3f}, {r['ci95'][1]:+.3f}] | "
                     f"{'yes' if r['beats_last_value'] else 'not proven'} |")
    lines += ["", "## Test MAE of every method", "",
              "| Ahead | KPI | " + " | ".join(rows[0]["test_mae"]) + " | KPI spread (SD) |", "|---|---|" + "---|" * (len(rows[0]["test_mae"]) + 1)]
    lines += [f"| {r['minutes']} min | {r['kpi']} | " + " | ".join(f"{v:.3f}" for v in r["test_mae"].values()) + f" | {r['test_sd']:.3f} |" for r in rows]
    lines += ["", "## What this shows", "",
              f"- The chosen method beats repeating the last value in {wins} of {len(rows)} cases. "
              f"A trained model (ridge or XGBoost) has the lowest test error in {learned_wins} of {len(rows)}: simple averages forecast better here.",
              "- Few days: training before validation has "
              + ", ".join(f"{next(r for r in rows if r['minutes'] == m)['rows']['train_for_validation']:,} rows at {m} min" for m in MINUTES) + ".",
              "- Unbroken recordings of the test days give "
              + ", ".join(f"{next(r for r in rows if r['minutes'] == m)['rows']['test_unbroken']:,} rows at {m} min" for m in MINUTES)
              + "; the other pairs cross a recording gap, and a ue_id could have reconnected in between. Scores on unbroken pairs only are in the JSON.",
              "- One laboratory network with attack traffic, not a commercial one. The hourly LTE data cannot be used for minutes."]
    (OUT / "5G_MINUTES.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
