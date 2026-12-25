"""RCA picks the cause, not a symptom of it."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "fastapi_app"))

from rca_engine import CHAOS_PRESETS, classify_telecom_anomaly  # noqa: E402


def test_latency_caused_by_saturation_is_diagnosed_as_congestion():
    shap = [{"feature": "latency_ms", "percentage": 40}, {"feature": "packet_loss_rate", "percentage": 30}]
    result = classify_telecom_anomaly({"prb_util_dl": 93, "latency_ms": 62, "connected_ues": 200}, shap)
    assert result["failure_mode_id"] == "congestion"


def test_every_chaos_preset_is_diagnosed_as_itself():
    for preset in CHAOS_PRESETS:
        result = classify_telecom_anomaly(preset["overrides"])
        assert result["failure_mode_id"] == preset["id"], preset["id"]
