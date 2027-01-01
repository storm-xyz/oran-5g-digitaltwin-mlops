"""Batch ingest, early warning, the RAN simulator, measured remediation and the live connector."""

import asyncio
import json
import os
import random
import sys
import types
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "fastapi_app"), str(ROOT / "digital_twin"), str(ROOT / "evaluation")]
os.environ.setdefault("API_KEY", "test-key-for-route-enumeration")

import early_warning as ew  # noqa: E402
import main  # noqa: E402
import ran_simulator as sim  # noqa: E402
from core import state  # noqa: E402
from core.config import API_KEY  # noqa: E402
from rca_engine import FAILURE_MODES, classify_telecom_anomaly  # noqa: E402
from schemas import RemediationRequest  # noqa: E402
from services import ran_control, remediation_service  # noqa: E402

CLIENT = TestClient(main.app, headers={"X-API-Key": API_KEY})


def ingest(records):
    response = CLIENT.post("/api/ingest", json=records)
    assert response.status_code == 200
    return response.json()


def test_batch_reaches_the_dashboard_and_skips_bad_and_repeated_records():
    good = {"cell_id": "ing_A", "timestamp": "2026-01-01T00:00:00Z", "sinr_avg": 17.0}
    fault = {"cell_id": "ing_B", "timestamp": "2026-01-01T00:00:00Z", "kpi_dcr": 4.0}
    answer = ingest([good, {"cell_id": "ing_C", "sinr_avg": 999}, "junk", fault])
    assert (answer["processed"], answer["anomalies"], [r["index"] for r in answer["rejected"]]) == (2, 1, [1, 2])
    assert state.latest_metrics_store["ing_A"]["sinr_avg"] == 17.0
    assert state.anomaly_history[0]["cell_id"] == "ing_B"
    assert CLIENT.get("/api/incidents", params={"cell_id": "ing_B"}).json()["total"] == 1
    assert ingest([good, fault])["duplicates"] == 2


def test_failed_batch_can_be_sent_again(monkeypatch):
    from services import telemetry_service as ts
    record = {"cell_id": "ing_retry", "timestamp": "2026-01-01T00:00:00Z"}

    def broken(*a):
        raise RuntimeError("model busy")
    with monkeypatch.context() as m:
        m.setattr(ts, "_process", broken)
        with pytest.raises(RuntimeError):
            asyncio.run(ts.ingest([record]))
    assert ingest([record])["processed"] == 1


def history(cells=3, hours=60):
    rng = np.random.default_rng(1)
    rows = []
    for c in range(cells):
        for t in pd.date_range("2025-06-01", periods=hours, freq="h"):
            row = {k: float(rng.uniform(98.7, 100)) for k in ew.KPIS}
            row.update(kpi_dcr=float(rng.choice([0, 0.02, 0.5])), dl_throughput_mbps=float(rng.uniform(1, 40)),
                       ul_throughput_mbps=float(rng.uniform(0, 5)))
            rows.append({"cell_id": f"c{c}", "timestamp": t, "enodeb": "e", "function_name": "f_L", **row})
    return pd.DataFrame(rows)


def test_early_warning_features_match_training():
    import early_warning_train
    table = early_warning_train.build(history())
    for _, group in table.groupby("cell_id"):
        rows, faults = group[ew.KPIS].to_numpy(), group["y_now"].to_numpy(float)
        for i in (0, 1, 5, 30, 59):
            start = max(0, i + 1 - ew.HISTORY)
            served = ew.feature_row(rows[start:i + 1], faults[start:i + 1], group["timestamp"].iloc[i].hour)
            np.testing.assert_allclose(served.astype(float), group[ew.FEATURES].iloc[i].to_numpy(float), atol=1e-9)


def test_early_warnings_are_followed_to_their_outcome(monkeypatch):
    model = ew.EarlyWarning()
    assert model.ready, "trained model files are missing"
    always = types.SimpleNamespace(predict=lambda d: np.ones(d.num_row()))
    monkeypatch.setattr(model, "_models", {3: always})
    healthy = {"cell_id": "w", "source_hour": 5.0, **{k: 100.0 for k in ew.KPIS}, "kpi_dcr": 0.0}
    started = [w for _ in range(6) for w in model.update([healthy])]
    assert [w["horizon_readings"] for w in started] == [3], "one warning per approaching fault"
    model.update([healthy]), model.update([healthy]), model.update([{**healthy, "kpi_dcr": 3.0}])
    assert model.live[3] == {"hits": 1, "false_alarms": 0}


def reading_after(mode, actions, seed):
    random.seed(seed)
    now = [0.0]
    ran = sim.RanSimulator(clock=lambda: now[0])
    ran.handle({"id": 1, "type": "fault", "mode": mode, "cell_id": "x"})
    for i, action in enumerate(actions, start=2):
        ran.handle({"id": i, "type": "action", "mode": action, "cell_id": "x",
                    "parameters": FAILURE_MODES[action]["mitigation_action"]["parameters"]})
    return ran.step([], "2026-01-01T00:00:00Z")[0]


@pytest.mark.parametrize("mode", list(sim.FAULTS))
def test_simulated_faults_are_real_faults_and_only_the_right_action_helps(mode):
    right = wrong = 0
    for seed in range(40):
        fault = reading_after(mode, [], seed)
        assert ran_control.problems(fault), "a fault must show in the KPIs"
        assert classify_telecom_anomaly(fault)["failure_mode_id"] == mode
        right += not ran_control.problems(reading_after(mode, [mode], seed))
        wrong += sum(not ran_control.problems(reading_after(mode, [other], seed)) for other in sim.FAULTS if other != mode)
    assert right >= 14, f"the right action cleared only {right}/40"
    assert wrong == 0, f"wrong actions cleared {wrong}"


def test_simulated_readings_are_valid_input():
    from schemas import CellMetricsInput
    for mode in sim.FAULTS:
        for seed in range(20):
            CellMetricsInput.model_validate(reading_after(mode, [], seed))


def test_a_fault_ends_and_the_cell_is_forgotten():
    now = [0.0]
    ran = sim.RanSimulator(clock=lambda: now[0])
    ran.handle({"id": 1, "type": "fault", "mode": "congestion", "cell_id": "x"})
    now[0] = sim.FAULT_SECONDS + 1
    assert not ran_control.problems(ran.step([], "t")[0])
    now[0] += sim.LINGER_SECONDS
    assert ran.step([], "t") == [] and not ran.cells


@pytest.mark.parametrize("after,status", [({"sinr_avg": 14.0}, "remediated_successfully"), ({"sinr_avg": 1.0}, "not_recovered"),
                                          (None, "no_feedback")])
def test_remediation_reports_what_the_readings_show(monkeypatch, after, status):
    cell = f"rem_{status}"
    ran_control.commands_after(-1)  # the twin is listening
    monkeypatch.setattr(remediation_service, "FEEDBACK_TIMEOUT_SEC", 0.6)
    ran_control.note_reading({"cell_id": cell, "sinr_avg": 1.0}, None)

    async def scenario():
        task = asyncio.create_task(remediation_service.execute_ric_remediation_action(
            RemediationRequest(cell_id=cell, failure_mode_id="interference"), "sara"))
        await asyncio.sleep(0.05)
        command = ran_control.commands_after(0)["commands"][-1]
        assert (command["type"], command["cell_id"], command["mode"]) == ("action", cell, "interference")
        for _ in range(3):
            if after:
                ran_control.note_reading({"cell_id": cell, **after}, command["id"])
        return await task
    result = asyncio.run(scenario())
    assert (result.status, result.actor) == (status, "sara")
    assert state.store.events("remediation", 1)[0]["status"] == status


ROW = {"Time": "2026-01-05 13:00:00", "Cell_Name": "LIVE_1", "eNodeB_Name": "LIVE", "KPI_RRC_SR": 99.9, "KPI_DCR": 0,
       "KPI_HOSR": 98, "Cell_Availability": 100}


@pytest.fixture
def connector(monkeypatch, tmp_path):
    kafka = types.ModuleType("confluent_kafka")
    kafka.Producer, kafka.KafkaException = object, type("KafkaException", (Exception,), {})
    monkeypatch.setitem(sys.modules, "confluent_kafka", kafka)
    monkeypatch.delitem(sys.modules, "live_connector", raising=False)
    monkeypatch.setenv("INCOMING_DIR", str(tmp_path))
    import live_connector
    for name in ("processed", "rejected"):
        (tmp_path / name).mkdir()
    yield live_connector
    sys.modules.pop("live_connector", None)


def test_a_dead_cell_from_a_live_source_stays_dead(connector):
    reading = connector.parse_row({**ROW, "Cell_Availability": 0, "sinr_avg": 3})
    assert reading["cell_availability"] == 0 and reading["is_anomaly"] and reading["source"] == "live"
    assert reading["sinr_avg"] == 3 and "sinr_avg" not in reading["estimated_kpis"]


@pytest.mark.parametrize("change,column", [({"KPI_DCR": "x"}, "KPI_DCR"), ({"KPI_DCR": "nan"}, "KPI_DCR"), ({"Time": "soon"}, "Time"),
                                           ({"Cell_Name": ""}, "Cell_Name"), ({"KPI_RRC_SR": 140}, "KPI_RRC_SR"), ({"sinr_avg": 90}, "sinr_avg")])
def test_bad_live_rows_name_the_wrong_column(connector, change, column):
    with pytest.raises(ValueError, match=column):
        connector.parse_row({**ROW, **change})


def test_files_are_taken_whole_or_rejected_with_a_reason(connector, tmp_path):
    sent = []
    publisher = types.SimpleNamespace(send=sent.extend)
    header, line = ";".join(ROW), ";".join(map(str, ROW.values()))
    (tmp_path / "good.csv").write_text(f"{header}\n{line}\n{line}\n")
    (tmp_path / "bad.csv").write_text(f"{header}\n{line}\n{line.replace('99.9', 'oops')}\n")
    assert connector.take_file(tmp_path / "good.csv", publisher) == "processed" and len(sent) == 2
    assert connector.take_file(tmp_path / "bad.csv", publisher) == "rejected" and len(sent) == 2
    assert (tmp_path / "rejected" / "bad.csv.reason.txt").read_text() == "line 3: KPI_RRC_SR is not a number"
    json.dumps(sent)
