"""
State that must survive a restart, and the live-only topology / cell list.

    python -m pytest tests/test_restart_state.py
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "fastapi_app"))
sys.path.insert(0, str(ROOT / "mlops_pipeline"))

import online_features  # noqa: E402
from decision_engine import AdaptiveDecisionEngine, RetrainingEvent  # noqa: E402


def _row(dl):
    return pd.DataFrame([{"cell_id": "A", "dl_throughput_mbps": dl, "ul_throughput_mbps": 1.0,
                          "kpi_dcr": 0.0, "kpi_rrc_sr": 99.9, "prb_util_dl": 40.0}])


def test_feature_history_survives_restart(tmp_path):
    path = str(tmp_path / "state" / "history.json")
    before = online_features.OnlineFeatureStore()
    for dl in (10, 20, 30):
        before.transform(_row(dl), commit=True)
    before.save(path)

    after = online_features.OnlineFeatureStore()
    assert after.restore(path) == 1
    pd.testing.assert_frame_equal(after.transform(_row(40)), before.transform(_row(40)))


@pytest.mark.parametrize("content", ["stale", "{broken", "[]"])
def test_unusable_snapshot_is_ignored(tmp_path, content):
    path = tmp_path / "history.json"
    if content == "stale":
        content = json.dumps({"saved_at": 0, "window": online_features.WINDOW, "hist": {"A": []}, "last": {}})
    path.write_text(content)
    assert online_features.OnlineFeatureStore().restore(str(path)) == 0


def test_retraining_history_and_cooldown_survive_restart(tmp_path, monkeypatch):
    monkeypatch.setenv("RETRAIN_HISTORY_FILE", str(tmp_path / "s" / "h.json"))
    AdaptiveDecisionEngine().record_retrain(RetrainingEvent(
        timestamp=datetime.now(timezone.utc).isoformat(), trigger="drift", reason="r", run_id="1", success=True))

    restarted = AdaptiveDecisionEngine()
    assert [e["trigger"] for e in restarted.get_retraining_history()] == ["drift"]
    assert restarted.evaluate(drift_share=0.9).trigger == "cooldown"


def test_silent_cells_leave_the_store_and_topology_is_live_only():
    import asyncio
    from core import state
    from routers.metrics import get_topology

    state.latest_metrics_store.clear()
    state.cell_last_seen.clear()
    state.store_reading("old", {"gnb_id": "S1"})
    state.cell_last_seen["old"] -= state.CELL_TTL_SEC + 1
    state.store_reading("new", {"gnb_id": "S2", "sinr_avg": 2.0})
    assert list(state.latest_metrics_store) == ["new"]

    topology = asyncio.run(get_topology())
    assert [g["gnb_id"] for g in topology["gnbs"]] == ["S2"]
    assert topology["gnbs"][0]["cells"][0]["status"] == "anomaly_critical"
