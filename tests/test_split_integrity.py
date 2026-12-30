"""
Unit tests for P1 4-way split integrity (Train / Validation / Promotion Gate Holdout /
Untouched Final Scientific Test) and Temporal / Group-Aware CSV Upload Splitting.
"""

import ast
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "fastapi_app"))
os.environ.setdefault("API_KEY", "test-key-split-integrity")

from services.upload_service import split_uploaded_dataset  # noqa: E402


def _load_train_4way_splitter():
    """Loads split_chronological_4way from mlops_pipeline/train.py via AST (no mlflow required)."""
    src = (ROOT / "mlops_pipeline" / "train.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "split_chronological_4way")
    mod = ast.Module(body=[fn], type_ignores=[])
    ns = {"pd": pd, "List": List, "Dict": Dict, "Any": Any}
    exec(compile(mod, "train.py", "exec"), ns)
    return ns["split_chronological_4way"]


split_chronological_4way = _load_train_4way_splitter()


def test_mlops_4way_chronological_split_has_zero_overlap_and_strict_time_order():
    t0 = pd.Timestamp("2025-06-01 00:00:00")
    rows = []
    for i in range(200):
        rows.append({
            "timestamp": t0 + pd.Timedelta(hours=i),
            "f1": float(i),
            "is_anomaly": int(i % 5 == 0),
        })
    # Shuffle input to verify chronological sorting inside split_chronological_4way
    shuffled = pd.DataFrame(rows).sample(frac=1.0, random_state=99).reset_index(drop=True)
    sp = split_chronological_4way(shuffled, ["f1"])

    n_total = sum(len(sp[k]) for k in ("X_train", "X_val", "X_gate", "X_final_test"))
    assert n_total == 200
    assert len(sp["X_train"]) == 120   # 60%
    assert len(sp["X_val"]) == 30      # 15%
    assert len(sp["X_gate"]) == 30     # 15% (Promotion Holdout)
    assert len(sp["X_final_test"]) == 20  # 10% (Untouched Final Scientific Test)

    # Since f1 == hour offset, strict temporal separation means max(prev) < min(next)
    assert sp["X_train"]["f1"].max() < sp["X_val"]["f1"].min()
    assert sp["X_val"]["f1"].max() < sp["X_gate"]["f1"].min()
    assert sp["X_gate"]["f1"].max() < sp["X_final_test"]["f1"].min()


def test_csv_upload_uses_temporal_split_when_timestamps_present():
    rng = np.random.default_rng(11)
    t0 = pd.Timestamp("2025-06-01 00:00:00")
    df_raw = pd.DataFrame({
        "Time": [(t0 + pd.Timedelta(hours=i % 50)).isoformat() for i in range(300)],
        "Cell_Name": [f"cell_{i // 50:02d}" for i in range(300)],
        "epoch_hour": [float(i % 50) for i in range(300)],
        "kpi": rng.uniform(0, 1, 300),
        "is_anomaly": [int(i % 4 == 0) for i in range(300)],
    }).sample(frac=1.0, random_state=7).reset_index(drop=True)

    X = df_raw[["epoch_hour", "kpi"]]
    y = df_raw["is_anomaly"]
    sp = split_uploaded_dataset(df_raw, X, y)

    assert sp["strategy"] == "temporal_cell_aware_4way"
    assert sum(len(sp[k]) for k in ("X_fit", "X_val", "X_gate", "X_final_test")) == 300
    assert sp["X_fit"]["epoch_hour"].max() <= sp["X_val"]["epoch_hour"].min()
    assert sp["X_val"]["epoch_hour"].max() <= sp["X_gate"]["epoch_hour"].min()
    assert sp["X_gate"]["epoch_hour"].max() <= sp["X_final_test"]["epoch_hour"].min()


def test_csv_upload_uses_group_cell_split_when_cells_present_without_timestamps():
    df_raw = pd.DataFrame({
        "Cell_Name": [f"cell_{i // 20:02d}" for i in range(240)],  # 12 cells x 20 rows
        "cell_num": [float(i // 20) for i in range(240)],
        "is_anomaly": [int(i % 3 == 0) for i in range(240)],
    })
    X = df_raw[["cell_num"]]
    y = df_raw["is_anomaly"]
    sp = split_uploaded_dataset(df_raw, X, y)

    assert sp["strategy"] == "group_cell_aware_4way"
    sets = [set(sp[k]["cell_num"].tolist()) for k in ("X_fit", "X_val", "X_gate", "X_final_test")]
    # Pairwise disjoint cell groups across all 4 slices
    for i in range(4):
        for j in range(i + 1, 4):
            assert not (sets[i] & sets[j]), f"Cell leak between slice {i} and {j}"


def test_csv_upload_falls_back_to_stratified_iid_only_without_time_or_cells():
    df_raw = pd.DataFrame({
        "a": [float(i % 7) for i in range(250)],
        "b": [float(i % 11) for i in range(250)],
        "label": [int(i % 5 == 0) for i in range(250)],
    })
    sp = split_uploaded_dataset(df_raw, df_raw[["a", "b"]], df_raw["label"])
    assert sp["strategy"] == "stratified_iid_4way"
    assert sum(len(sp[k]) for k in ("X_fit", "X_val", "X_gate", "X_final_test")) == 250
