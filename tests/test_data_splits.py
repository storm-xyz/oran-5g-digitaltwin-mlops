"""
Promotion holdout vs final test: the slices never overlap, time runs forward,
cells stay together, and the gate never receives the final test.

    python -m pytest tests/test_data_splits.py
"""

import sys
import types
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "fastapi_app"))
sys.path.insert(0, str(ROOT / "mlops_pipeline"))

from services import data_split  # noqa: E402

N = 2000


def _table():
    rng = np.random.default_rng(0)
    df = pd.DataFrame({"Time": pd.Timestamp("2025-06-01") + pd.to_timedelta(rng.integers(0, 100, N), unit="h"),
                       "Cell_Name": [f"c{i}" for i in rng.integers(0, 40, N)]})
    return df, pd.Series(rng.integers(0, 2, N))


def _check_partition(parts, n):
    rows = np.concatenate(list(parts.values()))
    assert len(rows) == len(set(rows)), "a row is in two slices"
    assert rows.max() < n


def test_temporal_split_runs_forward_and_keeps_unseen_cells_out():
    df, y = _table()
    out = data_split.split_dataset(y, df["Time"], df["Cell_Name"])
    parts = out["parts"]
    assert out["strategy"] == "temporal"
    _check_partition(parts, N)
    for a, b in zip(data_split.SLICES, data_split.SLICES[1:]):
        assert df["Time"].iloc[parts[a]].max() < df["Time"].iloc[parts[b]].min()
    unseen = set(df["Cell_Name"].iloc[parts["unseen_cells"]])
    for name in data_split.SLICES:
        assert unseen and not unseen & set(df["Cell_Name"].iloc[parts[name]])


def test_group_split_when_there_is_no_time():
    df, y = _table()
    out = data_split.split_dataset(y, None, df["Cell_Name"])
    assert out["strategy"] == "group"
    _check_partition(out["parts"], N)
    assert sum(map(len, out["parts"].values())) == N
    owners = [set(df["Cell_Name"].iloc[rows]) for rows in out["parts"].values()]
    assert sum(map(len, owners)) == len(set.union(*owners)), "a cell is in two slices"


def test_random_split_is_only_a_reported_fallback():
    df, y = _table()
    out = data_split.split_dataset(y, pd.Series(["not a date"] * N), None)
    assert out["strategy"] == "stratified_random"
    assert "timestamp" in out["skipped"]["temporal"] and "group" in out["skipped"]
    assert sum(map(len, out["parts"].values())) == N


def test_unsplittable_data_is_refused():
    with pytest.raises(ValueError):
        data_split.split_dataset(pd.Series([0] * 200 + [1]))


def test_column_lookup():
    df, _ = _table()
    assert data_split.find_column(df, data_split.TIME_NAMES) == "Time"
    assert data_split.find_column(df, data_split.CELL_NAMES) == "Cell_Name"
    assert data_split.find_column(df, ("nope",)) is None


def test_training_slices_are_consecutive_and_never_divide_a_moment():
    from train import chronological_slices
    times = pd.Series(np.repeat(np.arange(37), 11))
    slices = chronological_slices(len(times), times)
    assert slices[0].start == 0 and slices[-1].stop == len(times)
    for a, b in zip(slices, slices[1:]):
        assert a.stop == b.start and times[a].max() < times[b].min()
    assert [s.stop - s.start for s in chronological_slices(100)] == [55, 15, 15, 15]


def test_gate_scores_the_incumbent_on_the_holdout_it_is_given(monkeypatch):
    import train
    X, y = pd.DataFrame({"a": [0, 1] * 100}), pd.Series([0, 1] * 100)
    seen = []

    class Incumbent:
        feature_names_in_ = ["a"]

        def predict(self, frame):
            seen.append(len(frame))
            return np.zeros(len(frame), dtype=int)

    client = types.SimpleNamespace(get_model_version_by_alias=lambda *a: types.SimpleNamespace(version=7))
    monkeypatch.setattr(train.mlflow.sklearn, "load_model", lambda uri: Incumbent())
    gate = train.champion_challenger_gate(client, "m", {"f1_score": 0.5}, X_hold=X, y_hold=y)
    assert set(seen) == {200}
    assert gate["promoted"] and gate["incumbent_holdout_f1"] == 0 and gate["challenger_holdout_f1"] == 0.5


def test_uploaded_csv_gate_uses_holdout_and_reports_the_final_test(monkeypatch, tmp_path):
    """Whole upload path with a fake registry: the champion is scored on the holdout only."""
    import mlflow
    import mlflow.sklearn
    import mlflow.tracking
    from services import upload_service

    rng = np.random.default_rng(1)
    df, _ = _table()
    df["KPI_DCR"] = rng.choice([0.0, 0.2], N, p=[0.8, 0.2])
    df["KPI_Thrp_DL_Mbps"] = rng.uniform(5, 50, N)
    path = tmp_path / "u.csv"
    df.to_csv(path, index=False)

    scored, aliases = [], []

    class Champion:
        def predict(self, frame):
            scored.append(list(frame.index))
            return np.zeros(len(frame), dtype=int)

    class Run:
        info = types.SimpleNamespace(run_id="r")
        def __enter__(self): return self
        def __exit__(self, *a): return False

    client = types.SimpleNamespace(
        set_model_version_tag=lambda *a: None, get_model_version_by_alias=lambda *a: types.SimpleNamespace(version=1),
        set_registered_model_alias=lambda name, alias, v: aliases.append(alias))
    for name in ("set_tracking_uri", "set_experiment", "log_params", "log_metrics", "set_tag"):
        monkeypatch.setattr(mlflow, name, lambda *a, **k: None)
    monkeypatch.setattr(mlflow, "start_run", lambda **k: Run())
    monkeypatch.setattr(mlflow, "register_model", lambda *a: types.SimpleNamespace(version=2))
    monkeypatch.setattr(mlflow.sklearn, "log_model", lambda *a, **k: None)
    monkeypatch.setattr(mlflow.sklearn, "load_model", lambda uri: Champion())
    monkeypatch.setattr(mlflow.tracking, "MlflowClient", lambda: client)
    monkeypatch.setattr(upload_service.model_manager, "load_model", lambda: False)

    upload_service.background_train_from_csv(str(path), "is_anomaly")
    result = upload_service.upload_status["training_result"]
    assert upload_service.upload_status["status"] == "ready", upload_service.upload_status["message"]
    assert result["split_strategy"] == "temporal" and aliases == ["champion"]

    y = (df["KPI_DCR"] > 0.05).astype(int)
    parts = data_split.split_dataset(y, df["Time"], df["Cell_Name"])["parts"]
    assert scored == [list(parts["promotion"])], "the champion was not scored on exactly the holdout"
    assert result["test_rows"] == len(parts["test"])
