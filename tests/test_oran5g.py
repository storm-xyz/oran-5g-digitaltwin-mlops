"""Unit tests for the real 5G O-RAN Lab models, MLOps lifecycle, feature schema, and audit invariants."""

import ast
import json
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
MODEL_DIR = ROOT / "fastapi_app" / "oran5g_model"
sys.path.insert(0, str(ROOT / "fastapi_app"))
sys.path.insert(0, str(ROOT / "digital_twin"))


def test_5g_meta_covers_all_real_categories_and_no_leakage():
    meta = json.loads((MODEL_DIR / "meta.json").read_text(encoding="utf-8"))
    assert "unknown_transport" in meta["proto_values"]
    for st in ("SF", "REJ", "S0", "RSTOS0", "S2", "S3"):
        assert st in meta["conn_states"]
    leaky = {"uid", "src_ip", "dst_ip", "src_port", "dst_port", "history", "timestamp"}
    assert leaky.isdisjoint(set(meta["feature_names"]))
    assert len(meta["classes"]) == 6
    assert "SoftVoting_Ensemble" in meta["binary_comparison"]
    assert "LightGBM" in meta["binary_comparison"]
    assert "CatBoost" in meta["binary_comparison"]
    assert "MLP_NeuralNet" in meta["binary_comparison"]
    assert "LogisticRegression" in meta["binary_comparison"]
    assert "ExtraTrees" in meta["binary_comparison"]


def test_5g_val_split_threshold_convergence_and_full_loao():
    meta = json.loads((MODEL_DIR / "meta.json").read_text(encoding="utf-8"))
    assert meta.get("val_rows", 0) > 0
    assert "val_binary_metrics" in meta
    assert "val_multiclass_metrics" in meta
    assert 0.05 <= float(meta["binary_threshold"]) <= 0.95
    assert meta.get("mlp_convergence_warnings") == 0
    loao = meta["loao_comparison"]
    for expected in (
        "LogisticRegression",
        "ExtraTrees",
        "MLP_NeuralNet",
        "XGBoost",
        "LightGBM",
        "CatBoost",
        "SoftVoting_Ensemble",
    ):
        assert expected in loao, f"Missing {expected} from LOAO comparison"
    assert "reference_stats" in meta and meta["reference_stats"]["numeric"]


def test_5g_threshold_respects_the_false_alarm_limit():
    meta = json.loads((MODEL_DIR / "meta.json").read_text(encoding="utf-8"))
    assert meta["split_protocol"] == "grouped_by_flow_pattern"
    assert meta["val_binary_metrics"]["false_alarm_rate"] <= meta["max_false_alarm"]
    assert meta["duplicates"]["test_rows_with_a_copy_in_training"] == 0


def test_5g_presets_match_schema_and_are_finite():
    meta = json.loads((MODEL_DIR / "meta.json").read_text(encoding="utf-8"))
    assert len(meta["presets"]) == 6
    for p in meta["presets"]:
        feats = p["features"]
        assert feats["proto"] in meta["proto_values"]
        assert feats["conn_state"] in meta["conn_states"]
        for col in meta["num_features"]:
            assert col in feats
            assert np.isfinite(float(feats[col])) and float(feats[col]) >= 0.0
        assert "seed=42" in p["source_split"]


def test_5g_portable_mlp_weights_exist_and_finite():
    npz = MODEL_DIR / "binary_mlp_weights.npz"
    assert npz.exists()
    with np.load(str(npz)) as data:
        n = int(np.asarray(data["n_layers"]).item())
        assert n >= 2
        for i in range(n):
            assert np.all(np.isfinite(data[f"W{i}"]))
            assert np.all(np.isfinite(data[f"b{i}"]))


def test_5g_mlp_grad_input_matches_finite_difference():
    from routers.oran5g import _featurize, _log_scale_row, _mlp_forward_and_grad_input

    meta = json.loads((MODEL_DIR / "meta.json").read_text(encoding="utf-8"))
    with np.load(str(MODEL_DIR / "binary_mlp_weights.npz")) as npz:
        weights = {k: npz[k].copy() for k in npz.files}
    X = _featurize(meta["presets"][0]["features"], meta)
    prob, attrib = _mlp_forward_and_grad_input(X, meta, weights)
    assert 0.0 <= prob <= 1.0
    assert attrib.shape == (len(meta["feature_names"]),)
    assert np.all(np.isfinite(attrib))

    # Numerical check on logit derivative for first active feature
    Xs = _log_scale_row(X, meta).astype(np.float64)
    scale = np.where(weights["scaler_scale"] == 0, 1.0, weights["scaler_scale"])
    z = (Xs - weights["scaler_mean"]) / scale

    def _logit(z_vec):
        h = z_vec
        n = int(np.asarray(weights["n_layers"]).item())
        for i in range(n):
            h = h @ weights[f"W{i}"] + weights[f"b{i}"]
            if i < n - 1:
                h = np.maximum(0.0, h)
        return float(h[0, 0])

    idx = int(np.argmax(np.abs(attrib)))
    eps = 1e-5
    zp, zm = z.copy(), z.copy()
    zp[0, idx] += eps
    zm[0, idx] -= eps
    fd = (_logit(zp) - _logit(zm)) / (2 * eps) * z[0, idx]
    assert np.isclose(attrib[idx], fd, rtol=1e-3, atol=1e-3)


def test_5g_lower_layer_db_schema():
    db = ROOT / "Lower_Layer_Data.db"
    if not db.exists():
        pytest.skip("Lower_Layer_Data.db not present")
    con = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)
    try:
        cnt = con.execute("SELECT COUNT(*) FROM lower_layer_data").fetchone()[0]
        assert cnt == 45244
        cols = {r[1] for r in con.execute("PRAGMA table_info(lower_layer_data)")}
        for required in ("rsrp", "rsrq", "sinr", "rssi", "cqi", "dlMcs", "ulMcs", "dlBler", "ulBler", "attack_category"):
            assert required in cols
    finally:
        con.close()


def test_5g_featurize_rejects_bad_proto_and_state():
    from fastapi import HTTPException
    from routers.oran5g import _featurize

    meta = json.loads((MODEL_DIR / "meta.json").read_text(encoding="utf-8"))
    good = dict(meta["presets"][0]["features"])
    vec = _featurize(good, meta)
    assert vec.shape == (1, len(meta["feature_names"]))

    for patch in (
        {"proto": "invalid_proto"},
        {"conn_state": "INVALID"},
        {"duration": -1.0},
    ):
        with pytest.raises(HTTPException) as exc:
            _featurize({**good, **patch}, meta)
        assert exc.value.status_code == 422


def test_5g_drift_and_champion_challenger_gate():
    from services.oran5g_mlops_service import champion_challenger_gate, compute_flow_drift

    meta = json.loads((MODEL_DIR / "meta.json").read_text(encoding="utf-8"))
    ref = meta["reference_stats"]
    base = dict(meta["presets"][0]["features"])
    # Heavily shifted batch should trigger drift
    shifted = [{**base, "src_bytes": 1e9, "dst_bytes": 1e9, "duration": 9999.0, "src_pkts": 50000.0} for _ in range(40)]
    rep = compute_flow_drift(shifted, ref)
    assert rep["drift_detected"] is True
    assert rep["drifted_features"] >= 3

    # Data with the training distribution itself is not drift, whatever the ties (mostly zeros)
    rng = np.random.default_rng(0)
    def draw(freq):
        p = np.array(list(freq.values()))
        return str(rng.choice(list(freq), p=p / p.sum()))

    same = [{**{c: float(rng.choice(r["quantiles"])) for c, r in ref["numeric"].items()},
             "proto": draw(ref["proto_freq"]), "conn_state": draw(ref["conn_state_freq"])} for _ in range(1000)]
    assert compute_flow_drift(same, ref)["drifted_features"] == 0

    # Promotion gate rejects regressed candidate and approves improved candidate
    champ = {
        "val_binary_metrics": {"macro_f1": 0.92, "f1": 0.98, "benign_f1": 0.86},
        "val_multiclass_metrics": {"macro_f1": 0.85},
        "loao_comparison": {"SoftVoting_Ensemble": {"mean_roc_auc": 0.97}},
        "reference_stats": {"numeric": {}},
    }
    worse = {
        "val_binary_metrics": {"macro_f1": 0.88, "f1": 0.95, "benign_f1": 0.81},
        "val_multiclass_metrics": {"macro_f1": 0.82},
        "loao_comparison": {"SoftVoting_Ensemble": {"mean_roc_auc": 0.94}},
        "reference_stats": {"numeric": {}},
    }
    better = {
        "val_binary_metrics": {"macro_f1": 0.93, "f1": 0.985, "benign_f1": 0.875},
        "val_multiclass_metrics": {"macro_f1": 0.86},
        "loao_comparison": {"SoftVoting_Ensemble": {"mean_roc_auc": 0.975}},
        "reference_stats": {"numeric": {}},
    }
    assert champion_challenger_gate(worse, champ)["approved"] is False
    assert champion_challenger_gate(better, champ)["approved"] is True


def test_audit_hygiene_invariants():
    # No dead joblib import in train_5g_model.py
    src_train = (ROOT / "evaluation" / "train_5g_model.py").read_text(encoding="utf-8")
    tree_train = ast.parse(src_train)
    imports = [n.names[0].name for n in ast.walk(tree_train) if isinstance(n, ast.Import)]
    assert "joblib" not in imports

    # No silent broad `except Exception` blocks without logging or re-raising in oran5g.py
    src_router = (ROOT / "fastapi_app" / "routers" / "oran5g.py").read_text(encoding="utf-8")
    tree_router = ast.parse(src_router)
    for node in ast.walk(tree_router):
        if isinstance(node, ast.ExceptHandler):
            exc_name = ast.unparse(node.type) if node.type else ""
            if exc_name in ("", "Exception", "BaseException"):
                body_src = ast.unparse(node)
                assert ("logger." in body_src) or ("raise " in body_src), f"Silent except block found: {body_src}"

    # Single source of truth for ESCALATED_PARAMETERS & within simulator actuator caps
    import ran_simulator as sim
    from services.escalation_policy import ESCALATED_PARAMETERS

    assert not hasattr(sim, "ESCALATED_PARAMETERS")
    for mode, params in ESCALATED_PARAMETERS.items():
        ctrl = sim.control_from(mode, params)
        if mode == "congestion":
            assert ctrl["offload"] <= 0.50
        elif mode == "interference":
            assert ctrl["icic_db"] <= 12.0
        elif mode == "coverage_hole":
            assert ctrl["power_db"] <= 12.0
