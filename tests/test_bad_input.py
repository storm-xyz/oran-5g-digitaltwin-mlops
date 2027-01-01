"""Bad input gets a clear 4xx, never a 500, and a zero KPI is a reading, not a missing value."""

import asyncio
import os
import sys
from io import BytesIO
from pathlib import Path

import pytest
from fastapi import BackgroundTasks, HTTPException, UploadFile
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "fastapi_app"))
os.environ.setdefault("API_KEY", "test-key-for-route-enumeration")

import main  # noqa: E402
from core.config import API_KEY  # noqa: E402
from core.state import anomaly_history, latest_metrics_global, latest_metrics_store, upload_status  # noqa: E402
from rca_engine import classify_telecom_anomaly, reading  # noqa: E402
from services import upload_service  # noqa: E402

client = TestClient(main.app)  # no `with`: no model load, so the rule-based fallback answers
HEADERS = {"X-API-Key": API_KEY}


def post(path, **kwargs):
    return client.post(path, headers={**HEADERS, "Content-Type": "application/json"}, **kwargs)


@pytest.mark.parametrize("field", ["sinr_avg", "dl_throughput_mbps", "latency_ms", "kpi_dcr"])
@pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity"])
def test_nan_and_infinity_are_refused(field, value):
    response = post("/predict", content=f'{{"cell_id": "c1", "{field}": {value}}}')
    assert response.status_code == 422
    assert field in response.json()["detail"][0]["loc"]


def test_empty_cell_id_is_refused():
    assert post("/predict", json={"cell_id": ""}).status_code == 422


@pytest.mark.parametrize("body", [
    {"scenario_id": "no_such_scenario"},
    {"scenario_id": "congestion", "custom_overrides": {"prb_util_dl": 500}},
    {"scenario_id": "custom", "custom_overrides": {"prb_util_dl": "abc"}},
])
def test_bad_chaos_request_is_refused(body):
    assert post("/api/chaos/inject", json=body).status_code == 422


def test_healthy_injection_is_not_listed_as_an_anomaly():
    before = len(anomaly_history)
    response = post("/api/chaos/inject", json={"scenario_id": "custom", "cell_id": "ok1",
                                               "custom_overrides": {"prb_util_dl": 30, "cell_id": "other"}})
    assert response.status_code == 200 and response.json()["prediction_result"]["is_anomaly"] is False
    assert response.json()["injected_metrics"]["cell_id"] == "ok1"
    assert len(anomaly_history) == before


def test_unknown_failure_mode_is_refused():
    assert post("/api/ric/remediate", json={"cell_id": "c1", "failure_mode_id": "nope"}).status_code == 422


def test_a_dead_cell_is_not_reported_as_optimal():
    dead = {"cell_id": "dead", "cell_availability": 0.0, "kpi_rrc_sr": 0.0, "sinr_avg": 0.0}
    latest_metrics_store["dead"] = dead
    latest_metrics_global.clear()
    latest_metrics_global.update(dead)
    try:
        assert client.get("/api/copilot/explain", headers=HEADERS).json()["status"] == "ANOMALY_ACTIVE"
        cells = [c for g in client.get("/api/network/topology", headers=HEADERS).json()["gnbs"] for c in g["cells"]]
        assert [c["status"] for c in cells if c["cell_id"] == "dead"] == ["anomaly_critical"]
    finally:
        latest_metrics_store.pop("dead")
        latest_metrics_global.clear()
    assert reading({"x": 0}, "x", 9) == 0 and reading({"x": None}, "x", 9) == 9
    assert classify_telecom_anomaly({"sinr_avg": 0})["kpi_scores"]["interference"] > 0


@pytest.mark.parametrize("state", ["processing", "training"])
def test_second_upload_is_refused_while_training(monkeypatch, state):
    monkeypatch.setitem(upload_status, "status", state)
    with pytest.raises(HTTPException) as error:
        asyncio.run(upload_service.handle_csv_upload(
            UploadFile(BytesIO(b"a,b\n1,2\n"), filename="x.csv"), "b", BackgroundTasks()))
    assert error.value.status_code == 409
