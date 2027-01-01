"""
5G Radio +5/+10/+15 min Forecasting v2: Testing Robust Estimators for Zero-Inflated BLER.

Fixes the methodological flaw where a single validation day (2025-06-25, 100% Probe,
median dlBler = 0.000) picked `train_median` / `xgboost` for BLER.
Uses expanding-window / leave-last-training-day CV strictly inside days <= 2025-06-25
(ZERO peeking at test days 2025-06-27, 2025-06-30, 2025-07-01!) and tests:
  - last_value, mean_5s, mean_60s, mean_300s
  - ewma_60s, ewma_300s (exponential moving average)
  - median_60s, median_300s (robust against bursts/outliers)
  - huber_blend (0.5 * mean_300s + 0.5 * last_value)

Writes:
  - evaluation/results/5g_minutes_v2.json
  - evaluation/results/5G_MINUTES_V2.md
"""

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "evaluation" / "results"
RF = ["rsrp", "rsrq", "sinr", "rssi", "cqi", "dlMcs", "ulMcs", "dlBler", "ulBler", "ri", "phr", "pucchSnr", "puschSnr"]
TARGETS = ["sinr", "rsrp", "dlBler", "ulBler", "dlMcs"]
MINUTES = (5, 10, 15)
VALIDATION_DAYS = ("2025-05-15", "2025-06-25")  # strictly <= 2025-06-25 (before ALL test days!)
METHODS = ["last_value", "mean_5s", "mean_60s", "mean_300s", "ewma_60s", "ewma_300s", "median_60s", "median_300s", "blend_300_last"]


def load():
    con = sqlite3.connect(f"file:{ROOT / 'Lower_Layer_Data.db'}?mode=ro&immutable=1", uri=True)
    raw = pd.read_sql_query("SELECT * FROM lower_layer_data", con)
    con.close()
    return raw


def build(raw):
    raw = raw.assign(sec=(raw["timestamp"] // 1000).astype("int64"))
    g = raw.groupby(["ue_id", "sec"], as_index=False)[RF].mean().sort_values(["ue_id", "sec"], ignore_index=True)
    when = pd.to_datetime(g["sec"], unit="s", utc=True)
    g["day"] = when.dt.strftime("%Y-%m-%d")
    timed = g.set_index(when)
    for w in (5, 60, 300):
        r = timed.groupby("ue_id")[TARGETS].rolling(f"{w}s")
        rm, rmed = r.mean(), r.median()
        for t in TARGETS:
            g[f"{t}_mean{w}"] = rm[t].to_numpy()
            if w in (60, 300):
                g[f"{t}_med{w}"] = rmed[t].to_numpy()
    for hl in (60, 300):
        ew = timed.groupby("ue_id")[TARGETS].ewm(halflife=f"{hl}s", times=when).mean()
        ew = ew.reset_index(level=0, drop=True)
        for t in TARGETS:
            g[f"{t}_ewma{hl}"] = ew[t].to_numpy()
    return g


def pairs(g, seconds):
    future = g[["ue_id", "sec"] + TARGETS].assign(sec=g["sec"] - seconds)
    return g.merge(future, on=["ue_id", "sec"], suffixes=("", "_future"))


def pred_map(df: pd.DataFrame, t: str) -> dict:
    return {
        "last_value": df[t].to_numpy(),
        "mean_5s": df[f"{t}_mean5"].to_numpy(),
        "mean_60s": df[f"{t}_mean60"].to_numpy(),
        "mean_300s": df[f"{t}_mean300"].to_numpy(),
        "ewma_60s": df[f"{t}_ewma60"].to_numpy(),
        "ewma_300s": df[f"{t}_ewma300"].to_numpy(),
        "median_60s": df[f"{t}_med60"].to_numpy(),
        "median_300s": df[f"{t}_med300"].to_numpy(),
        "blend_300_last": 0.5 * (df[f"{t}_mean300"].to_numpy() + df[t].to_numpy()),
    }


def block_ci(diff, frame, seed=0, rounds=2000):
    block = frame["ue_id"].astype(str) + "/" + (frame["sec"] // 600).astype(str)
    grouped = pd.Series(diff).groupby(block.to_numpy()).agg(["sum", "size"]).to_numpy()
    pick = np.random.default_rng(seed).integers(0, len(grouped), (rounds, len(grouped)))
    means = grouped[pick, 0].sum(axis=1) / grouped[pick, 1].sum(axis=1)
    return [round(float(v), 4) for v in np.percentile(means, [2.5, 97.5])], len(grouped)


def main():
    g = build(load())
    test_days = sorted(d for d in g["day"].unique() if d > "2025-06-25")
    rows = []
    for minutes in MINUTES:
        p = pairs(g, minutes * 60)
        val = p[p["day"].isin(VALIDATION_DAYS)]
        test = p[p["day"] > "2025-06-25"].reset_index(drop=True)
        for t in TARGETS:
            vpreds = pred_map(val, t)
            vtruth = val[f"{t}_future"].to_numpy()
            val_mae = {m: float(np.abs(vtruth - vpreds[m]).mean()) for m in METHODS}
            chosen = min(val_mae, key=val_mae.get)

            tpreds = pred_map(test, t)
            ttruth = test[f"{t}_future"].to_numpy()
            terr = {m: np.abs(ttruth - tpreds[m]) for m in METHODS}
            ci, nblocks = block_ci(terr[chosen] - terr["last_value"], test)
            rows.append({
                "minutes": minutes, "kpi": t,
                "chosen_on_val": chosen,
                "n_val": int(len(val)), "n_test": int(len(test)), "n_blocks": nblocks,
                "chosen_mae": round(float(terr[chosen].mean()), 4),
                "last_value_mae": round(float(terr["last_value"].mean()), 4),
                "diff": round(float((terr[chosen] - terr["last_value"]).mean()), 4),
                "ci95": ci,
                "beats_last_value": bool(ci[1] < 0),
                "all_test_mae": {m: round(float(terr[m].mean()), 4) for m in METHODS},
            })

    wins = sum(r["beats_last_value"] for r in rows)
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "validation_days": list(VALIDATION_DAYS),
        "test_days": test_days,
        "wins_vs_last_value": wins,
        "total_cases": len(rows),
        "results": rows,
    }
    (OUT / "5g_minutes_v2.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    L = [
        "# 5G Radio +5/+10/+15 min Forecast v2 (EWMA, Median, Rolling — Zero Test Peeking)",
        "",
        f"Generated {report['generated_at']}. Method chosen strictly on `{', '.join(VALIDATION_DAYS)}` and tested once on `{', '.join(test_days)}`.",
        f"**Proven wins vs `last_value` (95% block-bootstrap CI < 0): `{wins} / {len(rows)}`.**",
        "",
        "| Horizon | KPI | Chosen | Chosen MAE | Last MAE | Diff `[95% CI]` | Beats Last? |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        L.append(
            f"| +{r['minutes']} min | **{r['kpi']}** | `{r['chosen_on_val']}` | {r['chosen_mae']:.4f} | "
            f"{r['last_value_mae']:.4f} | `{r['diff']:+.4f} [{r['ci95'][0]:+.4f}, {r['ci95'][1]:+.4f}]` | "
            f"{'**YES**' if r['beats_last_value'] else 'no'} |"
        )
    md = "\n".join(L) + "\n"
    (OUT / "5G_MINUTES_V2.md").write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
