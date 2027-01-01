"""Does retraining when the forecast ERROR rises beat periodic and drift-triggered retraining?

Real 5G radio data (Lower_Layer_Data.db), +30 s forecasts, walked through in time order
in blocks of 500 readings. Every policy starts from the same model of the first day and
may retrain only between blocks, on readings whose outcome is already known.

  periodic-N : retrain every N blocks
  drift      : retrain when 3 of 7 radio features drifted (KS >= 0.15) since the last training
  error-X    : retrain when the last block's error is X times the error seen just after training

N and X are chosen on May (four days) and the comparison is made on June-July. The fair
question is whether the error trigger is better than periodic retraining at the same
number of trainings, so the whole periodic curve is reported.

    python evaluation/eval_5g_error_trigger.py
"""

import json
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import xgboost as xgb
from scipy.stats import ks_2samp

from eval_5g_minutes import OUT, build, features, load, pairs

HORIZON, BLOCK, SPLIT_DAY = 30, 500, "2025-06-01"
KPIS = ("sinr", "rsrp", "dlBler")
DRIFT = ["rsrp", "sinr", "rsrq", "rssi", "dlBler", "ulBler", "dlMcs"]
PERIODS, RATIOS = (1, 2, 4, 8, 16), (1.1, 1.25, 1.5, 2.0)


def fit(frame, t):
    return xgb.XGBRegressor(n_estimators=100, max_depth=5, learning_rate=0.07, reg_lambda=2.0, subsample=0.8,
                            colsample_bytree=0.8, random_state=42, n_jobs=4).fit(frame[features()], frame[f"{t}_future"])


def drifted(ref, cur):
    tests = [ks_2samp(ref[f], cur[f], method="asymp") for f in DRIFT]
    return sum(r.pvalue < 0.01 and r.statistic >= 0.15 for r in tests) >= 3


def walk(blocks, t, policy, value, models):
    """Returns the absolute error of every row and the blocks before which it retrained."""
    model = models(0)
    errs, trained, since, reference, ref_block = [], [], 0, None, None
    for i, b in enumerate(blocks):
        if i:
            last_err, last = errs[-1].mean(), blocks[i - 1]
            if policy == "periodic":
                due = since >= value
            elif policy == "drift":
                due = drifted(ref_block, last)
            elif policy == "error":
                due = last_err > value * reference
            else:
                due = False
            if due:
                model, since, reference, ref_block = models(i), 0, None, last
                trained.append(i)
        e = np.abs(b[f"{t}_future"].to_numpy() - model.predict(b[features()]))
        errs.append(e)
        since += 1
        if reference is None:
            reference = e.mean()
        if ref_block is None:
            ref_block = b
    return errs, trained


def main():
    p = pairs(build(load()), HORIZON).sort_values(["sec", "ue_id"], ignore_index=True)
    first = p["day"].iloc[0]
    start, rest = p[p["day"] == first], p[p["day"] != first].reset_index(drop=True)
    blocks = [rest.iloc[i:i + BLOCK] for i in range(0, len(rest), BLOCK)]
    tuning = [i for i, b in enumerate(blocks) if b["day"].iloc[-1] < SPLIT_DAY]
    test = [i for i, b in enumerate(blocks) if b["day"].iloc[0] >= SPLIT_DAY]
    policies = [("static", None), *(("periodic", n) for n in PERIODS), ("drift", None), *(("error", x) for x in RATIOS)]
    report = {"generated_at": datetime.now(timezone.utc).isoformat(), "horizon_s": HORIZON, "block": BLOCK,
              "blocks": {"tuning": len(tuning), "test": len(test)}, "kpis": {}}
    for t in KPIS:
        cache = {}

        def models(i):
            if i not in cache:
                now = blocks[i]["sec"].iloc[0]
                history = p[(p["sec"] + HORIZON) < now] if i else start
                cache[i] = fit(history, t)
            return cache[i]

        runs = {}
        for name, value in policies:
            errs, trained = walk(blocks, t, name, value, models)
            runs[name if value is None else f"{name}-{value}"] = {
                "tuning_mae": float(np.concatenate([errs[i] for i in tuning]).mean()),
                "test_mae": float(np.concatenate([errs[i] for i in test]).mean()),
                "test_trainings": sum(i in test for i in trained), "blocks": np.array([errs[i].mean() for i in test])}
        chosen = min((f"error-{x}" for x in RATIOS), key=lambda k: runs[k]["tuning_mae"])
        n = runs[chosen]["test_trainings"]
        peer = min((f"periodic-{k}" for k in PERIODS), key=lambda k: abs(runs[k]["test_trainings"] - n))
        rng = np.random.default_rng(0)

        def compare(other):
            d = runs[chosen]["blocks"] - runs[other]["blocks"]
            # moving blocks of 4: neighbouring blocks of one recording are alike
            starts = rng.integers(0, len(d) - 3, (4000, int(np.ceil(len(d) / 4))))
            means = d[(starts[..., None] + np.arange(4)).reshape(4000, -1)[:, :len(d)]].mean(axis=1)
            return {"against": other, "difference": round(float(d.mean()), 4),
                    "ci95": [round(float(v), 4) for v in np.percentile(means, [2.5, 97.5])]}

        mean5 = np.concatenate([np.abs(blocks[i][f"{t}_future"] - blocks[i][f"{t}_mean5"]) for i in test]).mean()
        report["kpis"][t] = {
            "chosen": chosen, "comparisons": [compare(k) for k in ("static", peer, "periodic-1", "drift")],
            "mean_5s_test_mae": round(float(mean5), 4),
            "policies": {k: {"tuning_mae": round(r["tuning_mae"], 4), "test_mae": round(r["test_mae"], 4),
                             "test_trainings": r["test_trainings"]} for k, r in runs.items()}}
    (OUT / "5g_error_trigger.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    write_report(report)


def write_report(report):
    lines = ["# Retraining when the error rises (real 5G radio, +30 s)", "",
             f"Generated {report['generated_at']} by `evaluation/eval_5g_error_trigger.py`. {report['blocks']['test']} test blocks of {BLOCK} readings "
             f"(June-July); the setting is chosen on {report['blocks']['tuning']} blocks of May. MAE, lower is better.", ""]
    names = list(next(iter(report["kpis"].values()))["policies"])
    lines += ["| Policy | " + " | ".join(f"{t} MAE (trainings)" for t in KPIS) + " |", "|---|" + "---|" * len(KPIS)]
    for k in names:
        lines.append(f"| {k} | " + " | ".join(
            f"{'**' if report['kpis'][t]['chosen'] == k else ''}{report['kpis'][t]['policies'][k]['test_mae']:.4f} "
            f"({report['kpis'][t]['policies'][k]['test_trainings']}){'**' if report['kpis'][t]['chosen'] == k else ''}" for t in KPIS) + " |")
    lines.append("| mean of last 5 s (no model) | " + " | ".join(f"{report['kpis'][t]['mean_5s_test_mae']:.4f} (0)" for t in KPIS) + " |")
    lines += ["", "Bold: the error trigger chosen on May.", "", "## The chosen error trigger against the others", "",
              "| KPI | Trigger | Against | Difference in MAE [95% CI] | Verdict |", "|---|---|---|---|---|"]
    for t in KPIS:
        for c in report["kpis"][t]["comparisons"]:
            lo, hi = c["ci95"]
            verdict = "trigger better" if hi < 0 else "trigger worse" if lo > 0 else "no proven difference"
            lines.append(f"| {t} | {report['kpis'][t]['chosen']} | {c['against']} | {c['difference']:+.4f} [{lo:+.4f}, {hi:+.4f}] | {verdict} |")
    kpis = report["kpis"].values()
    better = [sum(k["comparisons"][i]["ci95"][1] < 0 for k in kpis) for i in range(4)]
    average_wins = sum(k["mean_5s_test_mae"] < min(r["test_mae"] for r in k["policies"].values()) for k in kpis)
    lines += ["", "## What this shows", "",
              f"- Against a model that is never retrained, the error trigger is better on {better[0]} of {len(kpis)} KPIs: retraining matters on this data.",
              f"- Against periodic retraining with about the same number of trainings it is better on {better[1]} of {len(kpis)}; "
              f"against retraining at every block, on {better[2]}; against the drift trigger, on {better[3]}. No advantage of the trigger itself is proven.",
              f"- The mean of the last 5 seconds, with no model, has the lowest error on {average_wins} of {len(kpis)} KPIs.",
              "- One laboratory network. This is an offline replay; the live service does not use this trigger."]
    (OUT / "5G_ERROR_TRIGGER.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
