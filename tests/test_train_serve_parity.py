"""
Train/serve parity for the 7 window features (roll5 / std5 / lag1).

Feeds the same multi-cell time series to:
  * training:  mlops_pipeline/utils/feature_engineering.engineer_features()
  * serving:   fastapi_app/online_features.OnlineFeatureStore, one reading at a
               time in arrival order, exactly as /predict receives them
and requires identical values for every row.

Needs pandas + numpy only.

    python tests/test_train_serve_parity.py      # or: python -m pytest tests/
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mlops_pipeline"))
sys.path.insert(0, str(ROOT / "fastapi_app"))

from utils.feature_engineering import engineer_features  # noqa: E402
from online_features import OnlineFeatureStore, WINDOW_FEATURES  # noqa: E402

TOL = 1e-9


def _series(n_per_cell: int = 12, cells=("A_e1", "B_e2", "C_e3"), seed: int = 7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    t0 = pd.Timestamp("2025-06-01 00:00:00")
    rid = 0
    for c_i, cell in enumerate(cells):
        for h in range(n_per_cell):
            rows.append({
                "row_id": rid,
                "timestamp": t0 + pd.Timedelta(hours=h, minutes=c_i),  # interleaved cells
                "cell_id": cell,
                "kpi_dcr": float(abs(rng.normal(0.05, 0.05))),
                "kpi_rrc_sr": float(rng.uniform(97, 100)),
                "dl_throughput_mbps": float(rng.uniform(2, 40)),
                "prb_util_dl": float(rng.uniform(5, 95)),
            })
            rid += 1
    df = pd.DataFrame(rows)
    # One missing KPI: both sides must fill it with the same default before windowing.
    df.loc[5, "dl_throughput_mbps"] = np.nan
    return df


def _serve(df: pd.DataFrame) -> pd.DataFrame:
    store = OnlineFeatureStore()
    out = []
    for _, row in df.sort_values("timestamp", kind="mergesort").iterrows():
        one = store.transform(pd.DataFrame([row]), commit=True)
        out.append(one[["row_id"] + WINDOW_FEATURES])
    return pd.concat(out, ignore_index=True)


def test_window_features_match_training():
    df = _series()
    train = engineer_features(df.sample(frac=1.0, random_state=1))  # arrival order must not matter for training
    serve = _serve(df)
    merged = train[["row_id"] + WINDOW_FEATURES].merge(serve, on="row_id", suffixes=("_train", "_serve"))
    assert len(merged) == len(df), "row ids lost between the two paths"
    for feat in WINDOW_FEATURES:
        diff = (merged[f"{feat}_train"] - merged[f"{feat}_serve"]).abs().max()
        assert diff < TOL, f"{feat}: max |train - serve| = {diff}"


def test_batch_equals_one_by_one():
    """A whole batch in one call must give the same result as row-by-row calls."""
    df = _series().sort_values("timestamp", kind="mergesort").reset_index(drop=True)
    batch = OnlineFeatureStore().transform(df, commit=True)
    single = _serve(df)
    merged = batch[["row_id"] + WINDOW_FEATURES].merge(single, on="row_id", suffixes=("_b", "_s"))
    for feat in WINDOW_FEATURES:
        assert (merged[f"{feat}_b"] - merged[f"{feat}_s"]).abs().max() < TOL, feat


def test_peek_does_not_change_history():
    df = _series(n_per_cell=4, cells=("A_e1",))
    store = OnlineFeatureStore()
    store.transform(df.iloc[:3], commit=True)
    before = store.history_len("A_e1")
    a = store.transform(df.iloc[[3]], commit=False)
    b = store.transform(df.iloc[[3]], commit=False)
    assert store.history_len("A_e1") == before
    for feat in WINDOW_FEATURES:
        assert a[feat].iloc[0] == b[feat].iloc[0]


def test_cached_returns_features_of_last_committed_row():
    df = _series(n_per_cell=6, cells=("A_e1",))
    store = OnlineFeatureStore()
    committed = store.transform(df, commit=True)
    again = store.transform(df.iloc[[-1]], cached=True)
    for feat in WINDOW_FEATURES:
        assert abs(committed[feat].iloc[-1] - again[feat].iloc[0]) < TOL, feat


def test_offline_transform_matches_training_and_leaves_live_store_alone():
    """CSV-upload path: shuffled table in, training values out, live buffer untouched."""
    import online_features as of
    df = _series()
    of.online_feature_store.reset()
    of.online_feature_store.transform(df[df.cell_id == "A_e1"].iloc[:2], commit=True)
    live_before = of.online_feature_store.history_len("A_e1")

    shuffled = df.sample(frac=1.0, random_state=3)
    off = of.offline_transform(shuffled)
    assert list(off.index) == list(shuffled.index), "row order must be preserved"
    train = engineer_features(df)
    merged = train[["row_id"] + WINDOW_FEATURES].merge(off[["row_id"] + WINDOW_FEATURES],
                                                       on="row_id", suffixes=("_t", "_o"))
    for feat in WINDOW_FEATURES:
        assert (merged[f"{feat}_t"] - merged[f"{feat}_o"]).abs().max() < TOL, feat
    assert of.online_feature_store.history_len("A_e1") == live_before


def test_client_cannot_inject_window_values():
    df = _series(n_per_cell=3, cells=("A_e1",))
    df["kpi_dcr_roll5"] = 999.0
    out = OnlineFeatureStore().transform(df, commit=True)
    assert (out["kpi_dcr_roll5"] < 999.0).all()


if __name__ == "__main__":
    for _name, _fn in sorted(globals().items()):
        if _name.startswith("test_"):
            _fn()
            print(f"ok  {_name}")
    print("\ntrain/serve window features identical")
