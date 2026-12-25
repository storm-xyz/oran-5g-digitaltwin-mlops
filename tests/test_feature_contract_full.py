"""
All model features, by name and value: training (engineer_features) vs serving
(ModelManager._prepare_features fed one reading at a time).

    python -m pytest tests/test_feature_contract_full.py
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mlops_pipeline"))
sys.path.insert(0, str(ROOT / "fastapi_app"))

import model_loader  # noqa: E402
from online_features import online_feature_store  # noqa: E402
from utils.feature_engineering import engineer_features, get_feature_columns  # noqa: E402

RAW = [
    "prb_util_dl", "prb_util_ul", "cqi_avg", "rsrp_avg", "rsrq_avg", "sinr_avg", "connected_ues",
    "dl_throughput_mbps", "ul_throughput_mbps", "latency_ms", "packet_loss_rate",
    "handover_success_rate", "kpi_rrc_sr", "kpi_dcr", "kpi_erab_sr", "cell_availability", "csfb_sr",
    "kpi_hosr_inter_freq", "kpi_hosr_inter_rat",
]


def _readings():
    rng = np.random.default_rng(11)
    rows = []
    for hour in range(12):
        for c, cell in enumerate(("A", "B", "C")):
            row = {name: float(rng.uniform(1, 99)) for name in RAW}
            row.update(cell_id=cell, gnb_id="g", row_id=len(rows),
                       timestamp=pd.Timestamp("2025-06-01") + pd.Timedelta(hours=hour, minutes=c))
            rows.append(row)
    return pd.DataFrame(rows)


@pytest.mark.parametrize("replayed", [False, True])
def test_every_model_feature_matches_training(replayed):
    df = _readings()
    if replayed:  # twin data: measured hour differs from the replay timestamp
        df["source_hour"] = (df["row_id"] % 24).astype(float)
    features = get_feature_columns()
    train = engineer_features(df).set_index("row_id").sort_index()
    missing = [f for f in features if f not in train.columns]
    assert not missing, f"training does not produce {missing}"

    class Model:
        feature_names_in_ = np.array(features)

    online_feature_store.reset()
    manager = model_loader.ModelManager()
    served = pd.concat(
        [manager._prepare_features(df.iloc[[i]], Model(), update_state=True).assign(row_id=i)
         for i in range(len(df))]
    ).set_index("row_id").sort_index()
    online_feature_store.reset()

    assert list(served.columns) == features
    diff = (served[features] - train[features].astype(float)).abs().max()
    assert (diff < 1e-6).all(), f"train/serve skew:\n{diff[diff >= 1e-6]}"
