"""Test and simulated readings stay out of training, and an uninformative holdout cannot promote."""

import sys
import types
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("mlflow")
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def pipeline(monkeypatch):
    """mlops_pipeline and fastapi_app both have top-level modules: import these in isolation."""
    before = dict(sys.modules)
    monkeypatch.syspath_prepend(str(ROOT / "mlops_pipeline"))
    for name in [m for m in sys.modules if m == "utils" or m.startswith("utils.") or m == "train"]:
        del sys.modules[name]
    import train
    from utils import influx_loader
    yield types.SimpleNamespace(train=train, loader=influx_loader)
    for name in set(sys.modules) - set(before):
        if name == "train" or name.split(".")[0] == "utils":
            del sys.modules[name]


def test_only_measured_readings_are_kept(pipeline):
    df = pd.DataFrame({"cell_id": ["real", "real", "demo_x", "loadtest_001", "real"],
                       "source_hour": [5.0, 6.0, np.nan, 3.0, 7.0],
                       "anomaly_type": ["None", "LTE_REAL", "None", "None", "SIM_CONGESTION"]})
    assert pipeline.loader.keep_measured(df).index.size == 2
    synthetic = df.assign(source_hour=np.nan).iloc[:3]
    assert len(pipeline.loader.keep_measured(synthetic)) == 3


@pytest.mark.parametrize("rows,faults", [(3000, 0), (3000, 9), (150, 50)])
def test_a_holdout_that_cannot_compare_keeps_the_champion(pipeline, rows, faults):
    client = types.SimpleNamespace(get_model_version_by_alias=lambda *a: types.SimpleNamespace(version="137"))
    y = pd.Series([1] * faults + [0] * (rows - faults))
    gate = pipeline.train.champion_challenger_gate(client, "m", {"f1_score": 0.0}, pd.DataFrame({"x": range(rows)}), y)
    assert not gate["promoted"] and gate["decision"] == "rejected_holdout_too_small"
