"""
Internal timestamp plausibility and RAT/gap breakdown for Dataset_Clean_ML.csv.

Note: This validates *internal* consistency (diurnal traffic shape, gap
distribution, monotonic ordering, function suffixes). It cannot verify wall-clock
timezone against an external OSS/NTP log.

    python evaluation/timestamp_validation.py [--csv Dataset_Clean_ML.csv]
"""

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
OUT = HERE / "results"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default=str(HERE.parent / "Dataset_Clean_ML.csv"))
    args = ap.parse_args()

    df = pd.read_csv(
        args.csv,
        sep=";",
        usecols=[
            "Time",
            "eNodeB_Name",
            "Cell_Name",
            "eNodeB_Function_Name",
            "KPI_Thrp_DL_Mbps",
            "KPI_Thrp_UL_Mbps",
            "Cell_Availability",
        ],
    )
    df["ts"] = pd.to_datetime(df["Time"], errors="coerce")
    unparseable = int(df["ts"].isna().sum())
    df = df.dropna(subset=["ts"])

    # Hourly diurnal profile across all rows
    df["hour"] = df["ts"].dt.hour
    hourly = (
        df.groupby("hour")
        .agg(
            rows=("ts", "size"),
            dl_mbps_mean=("KPI_Thrp_DL_Mbps", "mean"),
            ul_mbps_mean=("KPI_Thrp_UL_Mbps", "mean"),
            avail_mean=("Cell_Availability", "mean"),
        )
        .reset_index()
    )
    peak_row = hourly.loc[hourly["dl_mbps_mean"].idxmax()]
    trough_row = hourly.loc[hourly["dl_mbps_mean"].idxmin()]
    peak_to_trough = float(peak_row["dl_mbps_mean"] / max(trough_row["dl_mbps_mean"], 1e-6))

    # Timestamp gap distribution per cell
    df_sorted = df[["Cell_Name", "ts"]].sort_values(["Cell_Name", "ts"])
    diffs = df_sorted.groupby("Cell_Name")["ts"].diff().dropna()
    diff_hours = diffs.dt.total_seconds() / 3600.0
    gap_counts = {
        "exact_1h": int((diff_hours == 1.0).sum()),
        "sub_1h": int(((diff_hours > 0) & (diff_hours < 1.0)).sum()),
        "zero_duplicate": int((diff_hours == 0.0).sum()),
        "gap_2h": int((diff_hours == 2.0).sum()),
        "gap_3h_to_6h": int(((diff_hours > 2.0) & (diff_hours <= 6.0)).sum()),
        "gap_gt_6h": int((diff_hours > 6.0).sum()),
    }
    total_steps = int(len(diff_hours))
    cells_with_gaps = int(df_sorted.loc[diffs[diff_hours > 1.0].index, "Cell_Name"].nunique())

    # RAT suffix breakdown (eNodeB_Function_Name)
    suffixes = (
        df["eNodeB_Function_Name"]
        .fillna("")
        .astype(str)
        .str.rsplit("_", n=1)
        .str[-1]
        .value_counts()
        .to_dict()
    )
    n_suffix_cells = int(
        df.loc[
            df["eNodeB_Function_Name"].fillna("").astype(str).str.endswith("_N"),
            "Cell_Name",
        ].nunique()
    )

    # Hour-by-hour span completeness
    time_min = df["ts"].min()
    time_max = df["ts"].max()
    expected_hours = int((time_max - time_min).total_seconds() // 3600) + 1
    observed_hours = int(df["ts"].nunique())

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "file": Path(args.csv).name,
        "rows_checked": int(len(df)),
        "unparseable_timestamps": unparseable,
        "time_min": str(time_min),
        "time_max": str(time_max),
        "expected_hourly_buckets": expected_hours,
        "observed_hourly_buckets": observed_hours,
        "missing_global_hours": expected_hours - observed_hours,
        "total_cell_steps": total_steps,
        "gap_breakdown": gap_counts,
        "gap_share_exact_1h": round(gap_counts["exact_1h"] / max(total_steps, 1), 6),
        "max_gap_hours": round(float(diff_hours.max()), 2) if total_steps else 0.0,
        "cells_with_gaps_gt_1h": cells_with_gaps,
        "diurnal_profile": {
            "peak_dl_hour": int(peak_row["hour"]),
            "peak_dl_mbps": round(float(peak_row["dl_mbps_mean"]), 4),
            "trough_dl_hour": int(trough_row["hour"]),
            "trough_dl_mbps": round(float(trough_row["dl_mbps_mean"]), 4),
            "peak_to_trough_ratio": round(peak_to_trough, 4),
            "plausible_human_diurnal_cycle": bool(
                int(trough_row["hour"]) in (0, 1, 2, 3, 4, 5, 6)
                and peak_to_trough > 1.05
            ),
            "hourly_dl_mbps_mean": {
                f"{int(r.hour):02d}": round(float(r.dl_mbps_mean), 4)
                for r in hourly.itertuples(index=False)
            },
        },
        "function_name_suffixes": {str(k): int(v) for k, v in suffixes.items()},
        "suffix_N_unique_cells": n_suffix_cells,
        "note": (
            "Internal plausibility check only (diurnal throughput pattern, gaps, suffixes). "
            "No external OSS/NTP timestamp source is available in this repository to confirm "
            "exact timezone offset."
        ),
    }

    OUT.mkdir(parents=True, exist_ok=True)
    out_path = OUT / "timestamp_validation.json"
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "diurnal_profile"}, indent=2))
    print("DIURNAL:", json.dumps({k: v for k, v in report["diurnal_profile"].items() if k != "hourly_dl_mbps_mean"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
