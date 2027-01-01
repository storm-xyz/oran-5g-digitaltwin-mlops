"""
Evaluates short-horizon 5G RF/MAC forecasting (+10s, +30s, +60s) and real 53-day
channel drift on Lower_Layer_Data.db (OpenAirInterface 5G + USRP SDRs).

Methodological fixes from self-audit:
  - STRICT exact horizon matching: sec(t+h) - sec(t) == h (zero +-1s slack!)
  - PRIMARY evaluation: strict chronological day split (earliest ~70% rows/days -> train,
    later unseen future days -> test, zero cross-day leakage!)
  - SECONDARY evaluation: contiguous UE seg_id group split (comparison only, no +-60s overlap)
  - Compares persistence vs mean5 vs Ridge-residual vs XGBoost-residual vs raw XGBoost
    honestly — never hides when mean5 wins!
  - Reports BOTH all-row KS drift AND Benign-only KS drift in JSON, Markdown, and UI.
"""

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb
from scipy.stats import ks_2samp
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "evaluation" / "results"
OUT_DIR.mkdir(parents=True, exist_ok=True)

TARGETS = ["sinr", "rsrp", "dlBler", "ulBler", "dlMcs"]
HORIZONS = [10, 30, 60]  # seconds
RF_BASE = ["rsrp", "rsrq", "sinr", "rssi", "cqi", "dlMcs", "ulMcs", "dlBler", "ulBler", "ri", "phr", "pucchSnr", "puschSnr"]


def build_contiguous_segments(df: pd.DataFrame) -> pd.DataFrame:
    df = df.sort_values(["ue_id", "timestamp"]).reset_index(drop=True)
    dt_sec = df.groupby("ue_id")["timestamp"].diff().div(1000.0)
    df["new_seg"] = (dt_sec.isna()) | (dt_sec > 5.0)
    df["seg_id"] = df["new_seg"].cumsum()

    df["sec"] = (df["timestamp"] // 1000).astype("int64")
    agg = {c: "mean" for c in RF_BASE}
    agg["traffic_type"] = "max"
    agg["ue_id"] = "first"
    agg["attack_category"] = "first"
    g = df.groupby(["seg_id", "sec"], as_index=False).agg(agg)
    g = g.sort_values(["seg_id", "sec"]).reset_index(drop=True)
    g["day"] = pd.to_datetime(g["sec"], unit="s", utc=True).dt.strftime("%Y-%m-%d")

    for col in TARGETS:
        grp = g.groupby("seg_id")[col]
        g[f"{col}_lag1"] = grp.shift(1)
        g[f"{col}_mean5"] = grp.transform(lambda s: s.rolling(5, min_periods=1).mean())
        g[f"{col}_std5"] = grp.transform(lambda s: s.rolling(5, min_periods=2).std().fillna(0.0))
        g[f"{col}_slope5"] = g[col] - grp.shift(5)
    return g


def _score_split(tr: pd.DataFrame, te: pd.DataFrame, tgt: str, feat_cols: list[str]) -> dict:
    y_tr = tr["y"].to_numpy()
    y_te = te["y"].to_numpy()
    m5_tr = tr[f"{tgt}_mean5"].to_numpy()
    m5_te = te[f"{tgt}_mean5"].to_numpy()
    p_pers = te[tgt].to_numpy()
    p_m5 = m5_te

    X_tr = tr[feat_cols].fillna(0.0)
    X_te = te[feat_cols].fillna(0.0)
    res_tr = y_tr - m5_tr

    ridge = Pipeline([("sc", StandardScaler()), ("rg", Ridge(alpha=500.0))])
    ridge.fit(X_tr, res_tr)
    p_ridge_res = m5_te + ridge.predict(X_te)

    xgb_res = xgb.XGBRegressor(
        n_estimators=120, max_depth=3, learning_rate=0.03,
        reg_lambda=10.0, subsample=0.7, colsample_bytree=0.7, random_state=42, n_jobs=-1,
    )
    xgb_res.fit(X_tr, res_tr)
    p_xgb_res = m5_te + xgb_res.predict(X_te)

    xgb_raw = xgb.XGBRegressor(
        n_estimators=160, max_depth=5, learning_rate=0.07,
        subsample=0.8, colsample_bytree=0.8, random_state=42, n_jobs=-1,
    )
    xgb_raw.fit(X_tr, y_tr)
    p_xgb_raw = xgb_raw.predict(X_te)

    def err(pred):
        return {
            "mae": round(float(mean_absolute_error(y_te, pred)), 4),
            "rmse": round(float(np.sqrt(mean_squared_error(y_te, pred))), 4),
        }

    e = {
        "persistence": err(p_pers),
        "mean5": err(p_m5),
        "ridge_residual": err(p_ridge_res),
        "xgb_residual": err(p_xgb_res),
        "xgboost": err(p_xgb_raw),
    }
    best = min(e.keys(), key=lambda k: e[k]["mae"])
    return {
        "n_train": int(len(tr)),
        "n_test": int(len(te)),
        "train_days": sorted(tr["day"].unique().tolist()),
        "test_days": sorted(te["day"].unique().tolist()),
        **e,
        "best_mae": best,
    }


def eval_forecasting(g: pd.DataFrame) -> tuple[dict, dict]:
    feat_cols = (
        RF_BASE
        + [f"{c}_lag1" for c in TARGETS]
        + [f"{c}_mean5" for c in TARGETS]
        + [f"{c}_std5" for c in TARGETS]
        + [f"{c}_slope5" for c in TARGETS]
    )
    chrono_results = {}
    group_results = {}

    for h in HORIZONS:
        grp_seg = g.groupby("seg_id")
        future_sec = grp_seg["sec"].shift(-h)
        # STRICT exact == h second gap inside the same contiguous UE segment (zero +-1s slack!)
        valid_h = (future_sec - g["sec"]) == h

        ch_h = {}
        gr_h = {}
        for tgt in TARGETS:
            y_all = grp_seg[tgt].shift(-h)
            sub = g.loc[valid_h & y_all.notna()].copy()
            sub["y"] = y_all.loc[sub.index]
            if len(sub) < 200:
                ch_h[tgt] = {"n": int(len(sub)), "skipped": True}
                gr_h[tgt] = {"n": int(len(sub)), "skipped": True}
                continue

            # PRIMARY: strict chronological day split (earliest ~70% of ordered samples cut at day boundary)
            day_counts = sub.groupby("day").size().sort_index()
            cum = day_counts.cumsum() / day_counts.sum()
            cut_days = set(cum[cum <= 0.72].index.tolist())
            if not cut_days:
                cut_days = {day_counts.index[0]}
            if len(cut_days) == len(day_counts):
                cut_days.remove(day_counts.index[-1])
            tr_c = sub[sub["day"].isin(cut_days)]
            te_c = sub[~sub["day"].isin(cut_days)]
            if len(tr_c) >= 100 and len(te_c) >= 50:
                ch_h[tgt] = _score_split(tr_c, te_c, tgt, feat_cols)
            else:
                ch_h[tgt] = {"n": int(len(sub)), "skipped": True}

            # SECONDARY: shuffled contiguous UE seg_id group split (zero cross-session leakage)
            rng = np.random.default_rng(42)
            segs = sorted(sub["seg_id"].unique())
            rng.shuffle(segs)
            cut_s = max(1, int(len(segs) * 0.7))
            tr_segs = set(segs[:cut_s])
            tr_g = sub[sub["seg_id"].isin(tr_segs)]
            te_g = sub[~sub["seg_id"].isin(tr_segs)]
            if len(tr_g) >= 100 and len(te_g) >= 50:
                gr_h[tgt] = _score_split(tr_g, te_g, tgt, feat_cols)
            else:
                gr_h[tgt] = {"n": int(len(sub)), "skipped": True}

        chrono_results[f"{h}s"] = ch_h
        group_results[f"{h}s"] = gr_h
    return chrono_results, group_results


def eval_drift(df: pd.DataFrame) -> dict:
    df = df.copy()
    df["dt"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True, errors="coerce")
    df["day"] = df["dt"].dt.strftime("%Y-%m-%d")

    days = sorted(df["day"].dropna().unique())
    drift_feats = ["rsrp", "sinr", "rsrq", "rssi", "dlBler", "ulBler", "dlMcs"]
    benign_all = df[df["attack_category"] == "Benign"]
    ref_day = sorted(benign_all["day"].unique())[0]
    ref = benign_all[benign_all["day"] == ref_day]

    by_day = []
    for d in days:
        gd = df[df["day"] == d]
        gb = benign_all[benign_all["day"] == d]
        if len(gd) < 30:
            continue
        ks_all = {}
        med_all = {}
        drifted_all = 0
        for f in drift_feats:
            stat, pval = ks_2samp(ref[f].dropna(), gd[f].dropna())
            is_d = bool(pval < 0.01 and stat >= 0.15)
            if is_d:
                drifted_all += 1
            ks_all[f] = round(float(stat), 4)
            med_all[f] = round(float(gd[f].median()), 3)

        benign_ks = {}
        drifted_benign = 0
        if len(gb) >= 30 and d != ref_day:
            for f in drift_feats:
                stat, pval = ks_2samp(ref[f].dropna(), gb[f].dropna())
                benign_ks[f] = round(float(stat), 4)
                if pval < 0.01 and stat >= 0.15:
                    drifted_benign += 1

        by_day.append({
            "day": d,
            "rows": int(len(gd)),
            "benign_rows": int(len(gb)),
            "categories": {k: int(v) for k, v in gd["attack_category"].value_counts().items()},
            "drifted_features_all": int(drifted_all),
            "drifted_features_benign_only": int(drifted_benign) if (len(gb) >= 30 and d != ref_day) else (0 if d == ref_day else None),
            "total_features": len(drift_feats),
            "drift_share_all": round(drifted_all / len(drift_feats), 3),
            "medians_all": med_all,
            "ks_vs_ref_all": ks_all,
            "ks_vs_ref_benign_only": benign_ks,
        })

    return {
        "reference_day": ref_day,
        "reference_rows": int(len(ref)),
        "span_days": int((pd.to_datetime(days[-1]) - pd.to_datetime(days[0])).days),
        "features": drift_feats,
        "days": by_day,
    }


def _render_fc_table(title: str, fc: dict) -> list[str]:
    counts: dict[str, int] = {}
    lines = [
        title,
        "| Horizon | KPI | n_test | persistence | mean5 | ridge_res | xgb_res | xgb_raw | best (MAE) |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for h_key, row in fc.items():
        for tgt, m in row.items():
            if m.get("skipped"):
                lines.append(f"| {h_key} | {tgt} | {m['n']} | — | — | — | — | — | skipped |")
            else:
                b = m["best_mae"]
                counts[b] = counts.get(b, 0) + 1
                lines.append(
                    f"| {h_key} | {tgt} | {m['n_test']:,} | {m['persistence']['mae']:.3f} | {m['mean5']['mae']:.3f} | "
                    f"{m['ridge_residual']['mae']:.3f} | {m['xgb_residual']['mae']:.3f} | {m['xgboost']['mae']:.3f} | **{b}** |"
                )
    lines.append("")
    lines.append("Winner counts (MAE): " + ", ".join(f"`{k}`={v}" for k, v in sorted(counts.items(), key=lambda x: -x[1])))
    lines.append("")
    return lines


def main():
    con = sqlite3.connect(str(ROOT / "Lower_Layer_Data.db"))
    df = pd.read_sql_query("SELECT * FROM lower_layer_data", con)
    con.close()

    print("Building contiguous 1s segments...")
    g = build_contiguous_segments(df)
    n_segs = int(g["seg_id"].nunique())
    print(f"Built {len(g):,} 1s rows across {n_segs:,} contiguous UE segments")

    print("Evaluating STRICT exact-horizon (+10s / +30s / +60s) forecasting...")
    fc_chrono, fc_group = eval_forecasting(g)

    print("Evaluating 53-day RF channel drift (all + benign-only)...")
    dr = eval_drift(df)

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset": "Lower_Layer_Data.db (5G OAI + USRP SDRs)",
        "raw_rows": int(len(df)),
        "grid_1s_rows": int(len(g)),
        "contiguous_segments": n_segs,
        "exact_horizon_match": True,
        "primary_split": "chronological_day_split",
        "forecasting": fc_chrono,
        "forecasting_seg_group_split": fc_group,
        "drift_53d": dr,
    }
    (OUT_DIR / "5g_horizon_drift.json").write_text(json.dumps(report, indent=1), encoding="utf-8")

    L = [
        "# 5G O-RAN Short-Horizon Forecasting & 53-Day Real RF Drift",
        "",
        f"Generated {report['generated_at']} by `evaluation/eval_5g_horizon_and_drift.py`.",
        f"- Source: `Lower_Layer_Data.db` ({len(df):,} raw rows → {len(g):,} 1-second rows across **{n_segs:,} contiguous UE segments**, gap > 5s breaks session).",
        "- Horizon matching: **STRICT `sec(t+h) - sec(t) == h`** (zero ±1s slack).",
        "",
    ]
    L += _render_fc_table("## 1A. Primary: Strict Chronological Day Split (Train Earlier Days → Test Unseen Future Days, MAE)", fc_chrono)
    L += _render_fc_table("## 1B. Secondary: Shuffled `seg_id` Group Split (Comparison Only, MAE)", fc_group)
    L += [
        f"## 2. Real 53-Day RF Drift vs `{dr['reference_day']}` Benign Baseline ({dr['reference_rows']:,} rows)",
        "| Day | Rows | Benign Rows | Dominant Mix | Drifted (All) | Drifted (Benign-only) | Benign SINR KS | Benign RSRP KS | Med RSRP | Med SINR | Med dlBler |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for d in dr["days"]:
        mix = ", ".join(f"{k}:{v}" for k, v in list(d["categories"].items())[:2])
        b_cnt = f"{d['drifted_features_benign_only']}/{d['total_features']}" if d["drifted_features_benign_only"] is not None else "—"
        b_ks = d.get("ks_vs_ref_benign_only") or {}
        b_sinr = f"{b_ks['sinr']:.3f}" if "sinr" in b_ks else "—"
        b_rsrp = f"{b_ks['rsrp']:.3f}" if "rsrp" in b_ks else "—"
        L.append(
            f"| {d['day']} | {d['rows']:,} | {d['benign_rows']:,} | {mix} | "
            f"{d['drifted_features_all']}/{d['total_features']} ({d['drift_share_all']*100:.0f}%) | {b_cnt} | "
            f"{b_sinr} | {b_rsrp} | "
            f"{d['medians_all']['rsrp']:.0f} | {d['medians_all']['sinr']:.1f} | {d['medians_all']['dlBler']:.3f} |"
        )

    md = "\n".join(L) + "\n"
    (OUT_DIR / "5G_HORIZON_DRIFT.md").write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
