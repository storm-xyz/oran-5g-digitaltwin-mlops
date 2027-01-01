"""Tests for 5G O-RAN Security & Drift-Aware MLOps platform upgrades."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "fastapi_app"))
sys.path.insert(0, str(ROOT / "digital_twin"))


def test_security_xapp_policies_are_marked_simulated():
    from services.oran5g_security_xapp import build_action_record, list_policies, recommend_policy

    policies = list_policies()
    assert len(policies) == 6
    assert recommend_policy("benign") is None
    assert recommend_policy("bruteforce", model_disagreement=True)["xapp"] == "HITL-Triage-xApp"
    assert recommend_policy("ddos")["xapp"] == "Traffic-Guard-xApp"

    applied = build_action_record("ddos", "APPLY", "eng1", flow_ref="f1", attack_probability=0.99)
    assert applied["simulated"] is True
    assert applied["no_real_ran"] is True
    assert applied["real_network_effect"] == "not_measured_no_ran_attached"
    assert applied["status"] == "simulated_active"

    rolled = build_action_record("ddos", "ROLLBACK", "eng1", flow_ref="f1")
    assert rolled["status"] == "simulated_rolled_back"

    with pytest.raises(ValueError):
        build_action_record("unknown_attack", "APPLY", "eng1")
    with pytest.raises(ValueError):
        build_action_record("ddos", "DESTROY", "eng1")


def test_store_persists_oran5g_kinds():
    from core.store import Store

    st = Store(":memory:")
    st.add_events("oran5g_stream", [{"flow_ref": "kf1", "cell_id": "5G_OAI_CELL_1", "verdict": "attack"}], "kafka_replay", "flow_ref")
    st.add_events("oran5g_xapp", [{"action_id": "xa1", "cell_id": "5G_OAI_CELL_1", "status": "simulated_active"}], "eng1", "action_id")
    assert st.count_events("oran5g_stream") == 1
    assert st.count_events("oran5g_xapp") == 1
    assert st.events("oran5g_stream")[0]["flow_ref"] == "kf1"
    assert st.events("oran5g_xapp")[0]["action_id"] == "xa1"


def test_prometheus_exposes_oran5g_metrics():
    from core import prom_metrics

    prom_metrics.record_oran5g_prediction("attack", "ddos", 0.9981)
    prom_metrics.record_oran5g_stream_ingest("kafka_replay")
    prom_metrics.record_oran5g_drift(0.625)
    prom_metrics.record_oran5g_security_action("ddos", "simulated_active")

    text = prom_metrics.render_prometheus_metrics(True, "144", "LightGBM", 2, 60.0)
    assert 'oran_5g_predictions_total{verdict="attack",category="ddos"}' in text
    assert 'oran_5g_stream_ingested_total{source="kafka_replay"}' in text
    assert 'oran_5g_security_actions_total{attack_type="ddos",status="simulated_active"}' in text
    assert "oran_5g_last_attack_probability 0.9981" in text
    assert "oran_5g_drift_share 0.6250" in text


def test_replay_flows_have_every_class_and_no_identifiers():
    from oran5g_replay import load_flows

    flows = load_flows(seed=1)
    classes = ["benign", "bruteforce", "ddos", "dos", "probe", "web"]
    assert sorted(f["ground_truth_category"] for f in flows[:6]) == classes
    leaky = {"uid", "id.orig_h", "id.resp_h", "id.orig_p", "id.resp_p", "history", "ts"}
    assert all(leaky.isdisjoint(f["features"]) and f["source"] == "kafka_replay" for f in flows)
    assert [f["features"] for f in load_flows(seed=2)] != [f["features"] for f in flows]


def test_replay_keeps_trying_until_the_api_accepts():
    from urllib.error import HTTPError, URLError

    from oran5g_replay import deliver

    answers = [URLError("down"), HTTPError("u", 503, "x", None, None), {"verdict": "attack"}]
    waits = []

    def post(_event):
        a = answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a

    assert deliver({"flow_ref": "f"}, post, waits.append) == {"verdict": "attack"}
    assert len(waits) == 2

    def refuse(_event):
        raise HTTPError("u", 422, "x", None, None)

    assert deliver({"flow_ref": "f"}, refuse, waits.append) is None and len(waits) == 2


def test_disagreement_is_never_blocked_and_rollback_needs_an_active_policy():
    from services.oran5g_security_xapp import active_action, build_action_record, with_current_status

    held = build_action_record("ddos", "APPLY", "eng1", model_disagreement=True)
    assert held["action_type"] == "HITL_ADVISORY_HOLD"

    applied = build_action_record("ddos", "APPLY", "eng1")
    assert active_action([applied], "ddos") is applied
    assert active_action([applied], "dos") is None and active_action([], "ddos") is None
    rolled = build_action_record("ddos", "ROLLBACK", "eng1")
    assert active_action([rolled, applied], "ddos") is None
    old = {**applied, "expires_at": "2020-01-01T00:00:00+00:00"}
    assert with_current_status(old)["status"] == "simulated_expired" and active_action([old], "ddos") is None

    with pytest.raises(ValueError):
        build_action_record("ddos", "APPLY", "eng1", custom_parameters={"max_pps": "many"})
    with pytest.raises(ValueError):
        build_action_record("ddos", "APPLY", "eng1", custom_parameters={"other": 1})


def test_5g_traffic_stays_out_of_the_audit_log_and_the_lte_socket():
    import main

    assert {"/api/5g/stream/ingest", "/api/5g/predict"} <= main.NOT_AUDITED
    assert "broadcast(" not in (ROOT / "fastapi_app" / "routers" / "oran5g.py").read_text(encoding="utf-8")


def test_replaced_bundle_is_restored_when_the_copy_fails(tmp_path, monkeypatch):
    from services import oran5g_mlops_service as svc

    old, new = tmp_path / "served", tmp_path / "new"
    for d, text in ((old, "old"), (new, "new")):
        d.mkdir()
        for f in svc.REQUIRED_FILES:
            (d / f).write_text(text)
    svc.install_bundle(new, old)
    assert (old / "meta.json").read_text() == "new"

    (new / "meta.json").write_text("newer")
    real, calls = svc.shutil.copyfile, []

    def failing(src, dst, **kw):
        calls.append(src)
        if len(calls) == len(svc.REQUIRED_FILES) + 2:
            raise OSError("disk full")
        return real(src, dst, **kw)

    monkeypatch.setattr(svc.shutil, "copyfile", failing)
    with pytest.raises(OSError):
        svc.install_bundle(new, old)
    assert (old / "meta.json").read_text() == "new"

    (new / "binary_xgb.json").unlink()
    with pytest.raises(RuntimeError):
        svc.install_bundle(new, old)


def test_gate_never_promotes_when_the_champion_cannot_be_read():
    from mlflow.exceptions import MlflowException

    from services.oran5g_mlops_service import _fetch_champion_meta

    class Client:
        def __init__(self, code):
            self.code = code

        def get_model_version_by_alias(self, *_):
            raise MlflowException("x", error_code=self.code)

    from mlflow.protos.databricks_pb2 import INTERNAL_ERROR, RESOURCE_DOES_NOT_EXIST

    assert _fetch_champion_meta(Client(RESOURCE_DOES_NOT_EXIST), "m") == (None, None)
    with pytest.raises(MlflowException):
        _fetch_champion_meta(Client(INTERNAL_ERROR), "m")


def test_gate_compares_different_splits_on_the_same_rows_only():
    from services.oran5g_mlops_service import champion_challenger_gate

    score = {"roc_auc": 0.99, "balanced_accuracy": 0.95, "false_alarm_rate": 0.05, "recall": 0.95}
    champion = {"generated_at": "t1", "val_binary_metrics": {"macro_f1": 0.94}}
    candidate = {"split_protocol": "grouped", "val_binary_metrics": score}
    assert not champion_challenger_gate(candidate, champion)["approved"]  # champion not scored on these rows
    same = {"generated_at": "t1", "metrics": {**score, "balanced_accuracy": 0.92, "false_alarm_rate": 0.15}}
    assert champion_challenger_gate({**candidate, "champion_same_val": same}, champion)["approved"]
    better = {**same, "metrics": {**score, "balanced_accuracy": 0.97}}
    assert not champion_challenger_gate({**candidate, "champion_same_val": better}, champion)["approved"]


def test_zookeeper_keeps_its_change_log_when_containers_are_recreated():
    """Without the log volume `down` + `up` forgets new Kafka topics and the 5G stream stops."""
    compose = (Path(__file__).resolve().parents[1] / "docker-compose.yaml").read_text(encoding="utf-8")
    for name, folder in (("zookeeper_data", "data"), ("zookeeper_log", "log")):
        assert f"- {name}:/var/lib/zookeeper/{folder}\n" in compose
        assert f"\n  {name}:\n" in compose


def test_5g_minutes_forecast_endpoint_honest_fallbacks():
    from fastapi import HTTPException
    from routers.oran5g import oran5g_minutes_forecast

    db = ROOT / "Lower_Layer_Data.db"
    if not db.exists():
        pytest.skip("Lower_Layer_Data.db not present")

    with pytest.raises(HTTPException) as exc:
        oran5g_minutes_forecast(minutes=7)
    assert exc.value.status_code == 422

    res = oran5g_minutes_forecast(minutes=5, ue_id=None)
    assert res["horizon_minutes"] == 5
    assert 1 in res["available_ue_ids"]
    by_kpi = {f["kpi"]: f for f in res["forecasts"]}
    assert by_kpi["sinr"]["proven_gain"] is True
    assert by_kpi["rsrp"]["proven_gain"] is True
    assert by_kpi["dlBler"]["proven_gain"] is True
    assert by_kpi["ulBler"]["proven_gain"] is True
    assert by_kpi["dlBler"]["serving_method"] == "median_60s"

    res15 = oran5g_minutes_forecast(minutes=15, ue_id=1)
    by15 = {f["kpi"]: f for f in res15["forecasts"]}
    assert res15["ue_id"] == 1
    assert by15["dlBler"]["proven_gain"] is True
    assert by15["ulBler"]["proven_gain"] is False
    assert "last_value" in by15["ulBler"]["serving_method"]
    assert res15["wins_vs_last_value"] == "14/15"

    with pytest.raises(HTTPException) as exc_ue:
        oran5g_minutes_forecast(minutes=5, ue_id=999)
    assert exc_ue.value.status_code == 404


def test_5g_error_trigger_prometheus_and_v4_featurize():
    from core import prom_metrics
    from routers.oran5g import _featurize

    prom_metrics.record_oran5g_error_monitor(0.145, 0.7912, True)
    text = prom_metrics.render_prometheus_metrics(True, "150", "LightGBM", 1, 10.0)
    assert "oran_5g_live_error_rate 0.1450" in text
    assert "oran_5g_live_macro_f1 0.7912" in text
    assert "oran_5g_error_trigger_fired 1" in text

    meta_v4 = {
        "num_features": ["duration", "src_bytes", "dst_bytes", "src_pkts", "dst_pkts", "src_ip_bytes", "dst_ip_bytes"],
        "proto_values": ["tcp", "udp"],
        "conn_states": ["SF", "S0"],
        "service_values": ["-", "http", "ssh"],
        "ratio_features": ["src_bpp", "dst_bpp", "src_ip_overhead", "dst_ip_overhead", "bytes_per_sec", "pkts_per_sec", "byte_asym", "pkt_asym"],
    }
    x = _featurize(
        {"duration": 2.0, "src_bytes": 100, "dst_bytes": 300, "src_pkts": 2, "dst_pkts": 3,
         "src_ip_bytes": 180, "dst_ip_bytes": 420, "proto": "tcp", "conn_state": "SF", "service": "http"},
        meta_v4,
    )
    assert x.shape == (1, 7 + 2 + 2 + 4 + 8)
    # src_bpp = 50.0, dst_bpp = 100.0
    assert float(x[0, 15]) == pytest.approx(50.0)
    assert float(x[0, 16]) == pytest.approx(100.0)

    # Also backward-compatible with v3 meta lacking service_values/ratio_features
    meta_v3 = {k: meta_v4[k] for k in ("num_features", "proto_values", "conn_states")}
    x3 = _featurize({"duration": 1.0, "proto": "tcp", "conn_state": "SF"}, meta_v3)
    assert x3.shape == (1, 11)


def test_5g_error_trigger_endpoint_persists_and_stages(monkeypatch):
    from core.store import Store
    import routers.oran5g as r5

    st = Store(":memory:")
    fake_events = [
        {"flow_ref": f"b{i}", "ground_truth_category": "benign", "is_attack": i < 3, "verdict": "attack" if i < 3 else "benign"}
        for i in range(10)
    ] + [
        {"flow_ref": f"a{i}", "ground_truth_category": "ddos", "is_attack": i >= 3, "verdict": "attack" if i >= 3 else "benign"}
        for i in range(15)
    ]
    st.add_events("oran5g_stream", fake_events, "test", "flow_ref")
    monkeypatch.setattr(r5, "store", st)
    monkeypatch.setattr(r5, "_load_models", lambda force_reload=False: {"val_binary_metrics": {"macro_f1": 0.93}})

    res = r5.oran5g_error_trigger_check(limit=50, err_threshold=0.10, f1_drop_threshold=0.05, fpr_threshold=0.12, stage_retrain=True)
    assert res["status"] == "checked"
    assert res["window_labeled"] == 25
    assert res["error_trigger_fired"] is True
    assert res["retrain_staged"] is True
    assert st.count_events("oran5g_error_monitor") == 1
    assert st.count_events("oran5g_retrain_queue") == 1


def test_5g_grafana_dashboard_and_mlops_syntax():
    import ast
    import json

    board_path = ROOT / "monitoring" / "grafana" / "dashboards_json" / "5g_security_mlops_board.json"
    board = json.loads(board_path.read_text(encoding="utf-8"))
    assert board["uid"] == "oran-5g-security-mlops"
    assert len(board["panels"]) >= 8
    for p in board["panels"]:
        assert p["datasource"]["uid"] == "prometheus"

    rt_src = (ROOT / "mlops_pipeline" / "retraining_trigger.py").read_text(encoding="utf-8")
    ast.parse(rt_src)
    assert "_check_5g_flow_drift" in rt_src


def test_academic_rigor_and_literature_artifacts():
    import json

    rigor_path = ROOT / "evaluation" / "results" / "5g_academic_rigor.json"
    rigor = json.loads(rigor_path.read_text(encoding="utf-8"))
    assert rigor["split_4way"]["train"] > 0 and rigor["split_4way"]["promo_holdout"] > 0
    assert "CatBoost" in rigor["paired_significance_vs_ensemble"]
    xai = rigor["xai_faithfulness"]["methods"]
    # L1-normalized ensemble beats raw unnormalized average & random baseline on Deletion AUC (lower better)
    assert xai["Ensemble_L1Norm_Mean"]["deletion_auc"] < xai["Ensemble_Raw_Mean"]["deletion_auc"]
    assert xai["Ensemble_L1Norm_Mean"]["deletion_auc"] < xai["Random_Baseline"]["deletion_auc"]
    assert (ROOT / "evaluation" / "results" / "5G_LITERATURE_BENCHMARK.md").exists()


def test_5g_ran_stack_endpoint_serves_real_outputs():
    from routers import oran5g

    data = oran5g.oran5g_ran_stack()
    srs = data["srsran_open5gs_zmq"]
    lena = data["fiveg_lena_validation"]
    assert srs is not None and srs["ngap_connected"] is True and srs["rrc_connected"] is True
    assert srs["pdu_session_ip"] == "10.45.0.2"
    assert srs["after_tc_tbf_1_5mbit"]["iperf_mbps"] < srs["baseline"]["iperf_mbps"]
    assert lena is not None and "nr_ddos_mitigated_tbf" in lena["scenarios"]
    assert "docker.sock" in data["security_note"]
    assert "run_srsran_stack.py" in data["rerun_commands"]["srsran_open5gs_zmq"]


def test_5g_ran_stack_details_parses_real_traces():
    import json
    from routers import oran5g

    d = oran5g.oran5g_ran_stack_details()
    assert len(d["iperf_series"]["baseline"]) >= 5
    assert len(d["iperf_series"]["mitigated"]) >= 5
    assert len(d["iperf_series"]["timeline"]) == (
        len(d["iperf_series"]["baseline"]) + len(d["iperf_series"]["mitigated"])
    )
    assert len(d["ping_series"]["combined"]) == 10
    assert len(d["handshake_steps"]) == 5
    assert all(step["ok"] is True for step in d["handshake_steps"])
    assert "5G-LENA" in d["fiveg_lena_validation"]["simulator"] or d["fiveg_lena_validation"]["scenarios"]
    assert "ZeroMQ" in d["honest_disclosure"]
    assert d["channel_counts"] is not None and len(d["channel_counts"]["groups"]) == 4
    assert d["channel_analysis"] is not None
    assert "2025-07-01" in json.dumps(d["channel_analysis"])
    assert d["channel_analysis"]["zeek_conn_state_full_1_72m"]["by_class"]["probe"]["blocked_REJ_pct"] > 50.0




