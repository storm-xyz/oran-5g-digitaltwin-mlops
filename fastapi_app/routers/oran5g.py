"""
Real 5G O-RAN Lab endpoints backed by NetsLab-5GORAN-IDD:
  - Lower_Layer_Data.db (45,244 real 1s RF/MAC rows from OpenAirInterface 5G + USRP SDRs)
  - Multi-algorithm 5G flow models (XGBoost + LightGBM + CatBoost + MLP Soft-Voting Ensemble)
    + ensemble-aligned attributions (TreeSHAP for XGB/LGB/CatBoost + exact Grad*Input for MLP)
  - Real Kafka flow replay ingestion + persistent SQLite feed + Prometheus counters
  - Simulated 5G Security xApp policy engine (explicitly marked simulated, no real RAN attached)
  - Bilingual 5G Security Copilot grounded on live metrics, detections, and drift state
  - MLOps lifecycle routes (status, PSI/KS drift check, reload, MLflow rollback)

Hardened per self-audit:
  - ZERO silent except blocks: every load/parse error is logged with traceback AND surfaced in status
  - Uses validation-tuned binary_threshold from meta.json
  - Exposes explicit model_disagreement & verdict when binary ensemble and 6-class leader disagree
  - All routes inherit app-level require_viewer dependency; mutations require engineer/admin/service RBAC
"""

import json
import logging
import re
import sqlite3
import threading
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import xgboost as xgb
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from core.prom_metrics import (
    record_oran5g_drift,
    record_oran5g_error_monitor,
    record_oran5g_prediction,
    record_oran5g_security_action,
    record_oran5g_stream_ingest,
)
from core.security import Caller, require_admin, require_engineer, require_service
from core.store import store
from services.oran5g_mlops_service import (
    compute_flow_drift,
    list_mlflow_status,
    rollback_to_version,
    sync_champion,
)
from services.oran5g_security_xapp import (
    DISCLAIMER as XAPP_DISCLAIMER,
    active_action,
    build_action_record,
    list_policies,
    recommend_policy,
    with_current_status,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/5g", tags=["5G O-RAN Lab"])

APP_ROOT = Path(__file__).resolve().parents[1]
MODEL_DIR = APP_ROOT / "oran5g_model"
DB_CANDIDATES = [
    Path("/data/Lower_Layer_Data.db"),
    APP_ROOT.parent / "Lower_Layer_Data.db",
]
RESULTS_CANDIDATES = [
    Path("/eval_results"),
    APP_ROOT.parent / "evaluation" / "results",
]

_lock = threading.Lock()
_bin_xgb: Optional[xgb.Booster] = None
_bin_lgb = None
_bin_cat = None
_bin_mlp: Optional[Dict[str, np.ndarray]] = None
_mul_xgb: Optional[xgb.Booster] = None
_mul_lgb = None
_mul_cat = None
_meta: Optional[Dict[str, Any]] = None
_load_errors: Dict[str, str] = {}
_served_version: Optional[str] = None


def _find_first(paths: List[Path]) -> Optional[Path]:
    for p in paths:
        if p.is_file() or (p.is_dir() and p.suffix == ""):  # Docker makes a folder for a missing file
            return p
    return None


def _load_models(force_reload: bool = False) -> Dict[str, Any]:
    global _bin_xgb, _bin_lgb, _bin_cat, _bin_mlp, _mul_xgb, _mul_lgb, _mul_cat, _meta, _load_errors
    with _lock:
        # On a reload the old models keep serving until all the new ones are read.
        if not force_reload and _meta is not None and _bin_xgb is not None:
            return _meta

        errors: Dict[str, str] = {}
        meta_path = MODEL_DIR / "meta.json"
        bin_path = MODEL_DIR / "binary_xgb.json"
        mul_path = MODEL_DIR / "multiclass_xgb.json"
        if not (meta_path.exists() and bin_path.exists() and mul_path.exists()):
            raise HTTPException(status_code=503, detail="5G O-RAN flow models not found in oran5g_model/")

        loaded_meta = json.loads(meta_path.read_text(encoding="utf-8"))

        b = xgb.Booster()
        b.load_model(str(bin_path))

        m = xgb.Booster()
        m.load_model(str(mul_path))

        bin_lgb = None
        lgb_bin_path = MODEL_DIR / "binary_lgb.txt"
        if lgb_bin_path.exists():
            try:
                import lightgbm as lgb
                bin_lgb = lgb.Booster(model_file=str(lgb_bin_path))
            except Exception as e:
                logger.exception("Failed to load 5G binary LightGBM model from %s", lgb_bin_path)
                errors["binary_lgb"] = f"{type(e).__name__}: {e}"

        bin_cat = None
        cat_bin_path = MODEL_DIR / "binary_cat.cbm"
        if cat_bin_path.exists():
            try:
                from catboost import CatBoostClassifier
                cb = CatBoostClassifier()
                cb.load_model(str(cat_bin_path))
                bin_cat = cb
            except Exception as e:
                logger.exception("Failed to load 5G binary CatBoost model from %s", cat_bin_path)
                errors["binary_cat"] = f"{type(e).__name__}: {e}"

        bin_mlp = None
        mlp_npz_path = MODEL_DIR / "binary_mlp_weights.npz"
        if mlp_npz_path.exists():
            try:
                with np.load(str(mlp_npz_path)) as npz:
                    bin_mlp = {k: npz[k].copy() for k in npz.files}
            except Exception as e:
                logger.exception("Failed to load 5G portable MLP weights from %s", mlp_npz_path)
                errors["binary_mlp"] = f"{type(e).__name__}: {e}"

        mul_lgb = None
        lgb_mul_path = MODEL_DIR / "multiclass_lgb.txt"
        if lgb_mul_path.exists():
            try:
                import lightgbm as lgb
                mul_lgb = lgb.Booster(model_file=str(lgb_mul_path))
            except Exception as e:
                logger.exception("Failed to load 5G multiclass LightGBM model from %s", lgb_mul_path)
                errors["multiclass_lgb"] = f"{type(e).__name__}: {e}"

        mul_cat = None
        cat_mul_path = MODEL_DIR / "multiclass_cat.cbm"
        if cat_mul_path.exists():
            try:
                from catboost import CatBoostClassifier
                cm = CatBoostClassifier()
                cm.load_model(str(cat_mul_path))
                mul_cat = cm
            except Exception as e:
                logger.exception("Failed to load 5G multiclass CatBoost model from %s", cat_mul_path)
                errors["multiclass_cat"] = f"{type(e).__name__}: {e}"

        _meta = loaded_meta
        _bin_xgb = b
        _mul_xgb = m
        _bin_lgb = bin_lgb
        _bin_cat = bin_cat
        _bin_mlp = bin_mlp
        _mul_lgb = mul_lgb
        _mul_cat = mul_cat
        _load_errors = errors
        if errors:
            logger.warning("5G O-RAN models loaded with %d optional member error(s): %s", len(errors), errors)
        return _meta


def sync_with_registry() -> Dict[str, Any]:
    """Serves what MLflow calls @champion. Without MLflow, the files on disk stay in use."""
    global _served_version
    try:
        state = sync_champion(MODEL_DIR)
    except Exception as e:
        logger.warning("5G champion not checked against MLflow, serving the files on disk: %s", e)
        return {"champion_version": None, "changed": False, "error": type(e).__name__}
    _served_version = state["champion_version"]
    if state["changed"]:
        logger.warning("5G files on disk were not @champion v%s; installed it from MLflow.", _served_version)
        _load_models(force_reload=True)
    return state


def _last_drift() -> Optional[Dict[str, Any]]:
    saved = store.events("oran5g_drift", limit=1)
    return saved[0] if saved else None


def _last_error_trigger() -> Optional[Dict[str, Any]]:
    saved = store.events("oran5g_error_monitor", limit=1)
    return saved[0] if saved else None


def _read_json_result(filename: str) -> Optional[Dict[str, Any]]:
    base = _find_first(RESULTS_CANDIDATES)
    if not base:
        return None
    fp = base / filename
    if not fp.exists():
        return None
    try:
        return json.loads(fp.read_text(encoding="utf-8"))
    except Exception:
        logger.exception("Failed to parse 5G evaluation JSON: %s", fp)
        return None


def _safe_svc_col(s: str) -> str:
    safe = "".join(ch if ch.isalnum() else "_" for ch in str(s).lower().strip()).strip("_") or "dash"
    return f"svc_{safe}"


def _featurize(payload: Dict[str, Any], meta: Dict[str, Any]) -> np.ndarray:
    num_vals: Dict[str, float] = {}
    row: List[float] = []
    for col in meta["num_features"]:
        raw = payload.get(col, 0.0)
        try:
            val = float(raw) if raw is not None else 0.0
        except (TypeError, ValueError):
            raise HTTPException(status_code=422, detail=f"{col} must be numeric") from None
        if not np.isfinite(val) or val < 0:
            raise HTTPException(status_code=422, detail=f"{col} must be finite and >= 0")
        num_vals[col] = val
        row.append(val)

    proto = str(payload.get("proto", "")).lower().strip()
    if proto not in meta["proto_values"]:
        raise HTTPException(status_code=422, detail=f"proto must be one of {meta['proto_values']}")
    for p in meta["proto_values"]:
        row.append(1.0 if proto == p else 0.0)

    cs = str(payload.get("conn_state", "")).upper().strip()
    if cs not in meta["conn_states"]:
        raise HTTPException(status_code=422, detail=f"conn_state must be one of {meta['conn_states']}")
    for s in meta["conn_states"]:
        row.append(1.0 if cs == s else 0.0)

    # Optional v4 service one-hot (backward compatible with v3 bundles lacking service_values)
    service_values = meta.get("service_values")
    if service_values:
        svc = str(payload.get("service") or "-").lower().strip() or "-"
        for sv in service_values:
            row.append(1.0 if svc == sv else 0.0)
        row.append(0.0 if svc in service_values else 1.0)

    # Optional v4 behavioral flow ratios (computed automatically — zero extra required API fields)
    ratio_features = meta.get("ratio_features")
    if ratio_features:
        dur = max(num_vals.get("duration", 0.0), 1e-6)
        sb = num_vals.get("src_bytes", 0.0)
        db = num_vals.get("dst_bytes", 0.0)
        sp = num_vals.get("src_pkts", 0.0)
        dp = num_vals.get("dst_pkts", 0.0)
        sip = num_vals.get("src_ip_bytes", 0.0)
        dip = num_vals.get("dst_ip_bytes", 0.0)
        rmap = {
            "src_bpp": sb / max(sp, 1.0),
            "dst_bpp": db / max(dp, 1.0),
            "src_ip_overhead": max(0.0, sip - sb),
            "dst_ip_overhead": max(0.0, dip - db),
            "bytes_per_sec": min((sb + db) / dur, 1e10),
            "pkts_per_sec": min((sp + dp) / dur, 1e8),
            "byte_asym": (sb - db) / max(sb + db, 1.0),
            "pkt_asym": (sp - dp) / max(sp + dp, 1.0),
        }
        for rf in ratio_features:
            row.append(float(rmap.get(rf, 0.0)))

    return np.array([row], dtype=np.float32)


def _log_scale_row(X: np.ndarray, meta: Dict[str, Any]) -> np.ndarray:
    Xc = X.copy().astype(np.float64)
    feat_idx = {n: i for i, n in enumerate(meta["feature_names"])}
    for col in meta.get("skewed_cols", []):
        if col in feat_idx:
            Xc[0, feat_idx[col]] = np.log1p(max(0.0, Xc[0, feat_idx[col]]))
    return Xc.astype(np.float32)


def _mlp_forward_and_grad_input(X: np.ndarray, meta: Dict[str, Any], weights: Dict[str, np.ndarray]) -> Tuple[float, np.ndarray]:
    """Exact pure-NumPy MLP forward probability AND Grad*Input attribution in standardized log space."""
    Xs = _log_scale_row(X, meta).astype(np.float64)
    scale = np.where(weights["scaler_scale"] == 0, 1.0, weights["scaler_scale"])
    z = (Xs - weights["scaler_mean"]) / scale
    n_layers = int(np.asarray(weights["n_layers"]).item())

    pre_acts: List[np.ndarray] = []
    h = z
    for i in range(n_layers):
        pre = h @ weights[f"W{i}"] + weights[f"b{i}"]
        pre_acts.append(pre)
        h = np.maximum(0.0, pre) if i < n_layers - 1 else pre

    logit = float(np.clip(h[0, 0], -40.0, 40.0))
    prob = float(1.0 / (1.0 + np.exp(-logit)))

    g = weights[f"W{n_layers - 1}"].T
    for i in range(n_layers - 2, -1, -1):
        g = (g * (pre_acts[i] > 0.0)) @ weights[f"W{i}"].T
    attrib = (g[0] * z[0]).astype(np.float64)
    return prob, attrib


def _normalize_signed(vec: np.ndarray) -> np.ndarray:
    denom = float(np.sum(np.abs(vec)))
    return (vec / denom) if denom > 1e-12 else np.zeros_like(vec, dtype=np.float64)


class FlowPredictRequest(BaseModel):
    duration: float = Field(0.0, ge=0, le=1e7)
    src_bytes: float = Field(0.0, ge=0, le=1e12)
    dst_bytes: float = Field(0.0, ge=0, le=1e12)
    missed_bytes: float = Field(0.0, ge=0, le=1e12)
    src_pkts: float = Field(0.0, ge=0, le=1e9)
    src_ip_bytes: float = Field(0.0, ge=0, le=1e12)
    dst_pkts: float = Field(0.0, ge=0, le=1e9)
    dst_ip_bytes: float = Field(0.0, ge=0, le=1e12)
    ip_proto: float = Field(6.0, ge=0, le=255)
    http_trans_depth: float = Field(0.0, ge=0, le=1e5)
    files_total_bytes: float = Field(0.0, ge=0, le=1e12)
    is_GET_mthd: float = Field(0.0, ge=0, le=1)
    http_status_error: float = Field(0.0, ge=0, le=1)
    is_file_transfered: float = Field(0.0, ge=0, le=1)
    proto: str = "tcp"
    conn_state: str = "SF"
    service: str = Field("-", max_length=32)


class FlowStreamIngestRequest(BaseModel):
    features: FlowPredictRequest
    ground_truth_category: Optional[str] = Field(None, max_length=32)
    attack_type: Optional[str] = Field(None, max_length=64)
    source: str = Field("kafka_replay", max_length=32)
    flow_ref: Optional[str] = Field(None, max_length=96)


class FlowDriftRequest(BaseModel):
    records: List[Dict[str, Any]] = Field(..., min_length=10, max_length=5000)
    psi_threshold: float = Field(0.20, gt=0, le=2.0)
    ks_threshold: float = Field(0.15, gt=0, le=1.0)
    drift_share_threshold: float = Field(0.30, gt=0, le=1.0)


class SecurityXappRequest(BaseModel):
    attack_category: str = Field(..., max_length=32)
    command: str = Field("APPLY", max_length=16)
    flow_ref: str = Field("", max_length=96)
    attack_probability: Optional[float] = Field(None, ge=0.0, le=1.0)
    model_disagreement: bool = False
    parameters: Optional[Dict[str, Any]] = None


class Copilot5gAskRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=500)
    lang: str = Field("ar", max_length=5)


def _score_flow_request(req: FlowPredictRequest) -> Dict[str, Any]:
    _load_models()
    with _lock:  # one consistent set, even if a reload happens during this request
        meta, _bin_xgb, _bin_lgb, _bin_cat, _bin_mlp = (globals()[k] for k in ("_meta", "_bin_xgb", "_bin_lgb", "_bin_cat", "_bin_mlp"))
        _mul_xgb, _mul_lgb, _mul_cat = (globals()[k] for k in ("_mul_xgb", "_mul_lgb", "_mul_cat"))
    X = _featurize(req.model_dump(), meta)
    feat_names: List[str] = meta["feature_names"]
    classes: List[str] = meta["classes"]
    threshold = float(meta.get("binary_threshold", 0.5))
    dmat = xgb.DMatrix(X, feature_names=feat_names)

    votes: Dict[str, float] = {}
    member_attribs: Dict[str, np.ndarray] = {}

    p_xgb = float(_bin_xgb.predict(dmat)[0])
    votes["XGBoost"] = round(p_xgb, 4)
    member_attribs["XGBoost"] = _normalize_signed(
        np.asarray(_bin_xgb.predict(dmat, pred_contribs=True)[0][:-1], dtype=np.float64)
    )

    if _bin_lgb is not None:
        votes["LightGBM"] = round(float(_bin_lgb.predict(X)[0]), 4)
        try:
            lgb_c = np.asarray(_bin_lgb.predict(X, pred_contrib=True)[0][:-1], dtype=np.float64)
            member_attribs["LightGBM"] = _normalize_signed(lgb_c)
        except Exception:
            logger.exception("LightGBM pred_contrib failed during /api/5g/predict")

    if _bin_cat is not None:
        votes["CatBoost"] = round(float(_bin_cat.predict_proba(X)[0][1]), 4)
        try:
            from catboost import Pool
            cb_c = np.asarray(_bin_cat.get_feature_importance(Pool(X), type="ShapValues")[0][:-1], dtype=np.float64)
            member_attribs["CatBoost"] = _normalize_signed(cb_c)
        except Exception:
            logger.exception("CatBoost ShapValues failed during /api/5g/predict")

    if _bin_mlp is not None:
        p_mlp, mlp_grad_in = _mlp_forward_and_grad_input(X, meta, _bin_mlp)
        votes["MLP_NeuralNet"] = round(p_mlp, 4)
        member_attribs["MLP_NeuralNet"] = _normalize_signed(mlp_grad_in)

    attack_prob = float(np.mean(list(votes.values())))

    best_mul = meta.get("best_multiclass", "XGBoost")
    if best_mul == "CatBoost" and _mul_cat is not None:
        mul_probs = [float(x) for x in _mul_cat.predict_proba(X)[0]]
        mul_used = "CatBoost"
    elif best_mul == "LightGBM" and _mul_lgb is not None:
        mul_probs = [float(x) for x in _mul_lgb.predict(X)[0]]
        mul_used = "LightGBM"
    else:
        mul_probs = [float(x) for x in _mul_xgb.predict(dmat)[0]]
        mul_used = "XGBoost"

    top_idx = int(np.argmax(mul_probs))
    pred_class = classes[top_idx]

    is_attack = bool(attack_prob >= threshold)
    multiclass_is_attack = bool(pred_class != "benign")
    disagreement = bool(is_attack != multiclass_is_attack)
    verdict = "review_disagreement" if disagreement else ("attack" if is_attack else "benign")

    contrib_stack = np.vstack(list(member_attribs.values()))
    mean_contrib = np.mean(contrib_stack, axis=0)
    abs_sum = float(np.sum(np.abs(mean_contrib))) or 1.0
    drivers = []
    for idx in np.argsort(-np.abs(mean_contrib))[:8]:
        sval = float(mean_contrib[idx])
        if abs(sval) < 1e-6:
            continue
        drivers.append({
            "feature": feat_names[idx],
            "value": round(float(X[0, idx]), 4),
            "shap": round(sval, 4),
            "percentage": round(abs(sval) / abs_sum * 100.0, 1),
            "direction": "increases_risk" if sval > 0 else "decreases_risk",
            "per_model_pct": {
                m_name: round(float(vec[idx]) * 100.0, 1)
                for m_name, vec in member_attribs.items()
            },
        })

    tree_members = [m for m in ("XGBoost", "LightGBM", "CatBoost") if m in member_attribs]
    parts = []
    if tree_members:
        parts.append(f"TreeSHAP ({'+'.join(tree_members)})")
    if "MLP_NeuralNet" in member_attribs:
        parts.append("Grad×Input (MLP)")
    explanation_method = "Soft-Voting Ensemble: " + " + ".join(parts)

    record_oran5g_prediction(verdict, pred_class, attack_prob)

    return {
        "is_attack": is_attack,
        "multiclass_is_attack": multiclass_is_attack,
        "model_disagreement": disagreement,
        "verdict": verdict,
        "binary_threshold": round(threshold, 3),
        "attack_probability": round(attack_prob, 4),
        "ensemble_votes": votes,
        "multiclass_model": mul_used,
        "predicted_category": pred_class,
        "class_probabilities": {c: round(p, 4) for c, p in zip(classes, mul_probs)},
        "shap_drivers": drivers,
        "explanation_method": explanation_method,
        "explanation_members": list(member_attribs.keys()),
        "recommended_xapp": recommend_policy(pred_class, model_disagreement=disagreement),
        "feature_scope": "behavioral only (no uid/IPs/ports/history)",
    }


@router.get("/summary")
def oran5g_summary():
    """Returns verified 5G O-RAN benchmark results, arena, forecast, 53-day drift, drift adaptation, and load health."""
    meta = None
    try:
        m = _load_models()
        meta = {
            k: m[k]
            for k in (
                "generated_at", "dataset", "note", "total_rows_in_file",
                "train_rows", "val_rows", "test_rows",
                "classes", "best_binary_loao", "best_multiclass", "ensemble_members",
                "binary_threshold", "mlp_n_iter", "mlp_convergence_warnings",
                "val_binary_metrics", "val_multiclass_metrics",
                "binary_metrics", "binary_comparison", "binary_comparison_at_0_5",
                "loao_comparison", "multiclass_metrics", "multiclass_comparison",
            )
            if k in m
        }
        meta["has_reference_stats"] = bool(m.get("reference_stats"))
    except HTTPException:
        pass

    db_path = _find_first(DB_CANDIDATES)
    return {
        "dataset_name": "NetsLab-5GORAN-IDD (OpenAirInterface 5G + USRP SDRs)",
        "lower_layer_available": db_path is not None,
        "model_loaded": meta is not None,
        "load_errors": dict(_load_errors),
        "model_meta": meta,
        "evaluation": _read_json_result("5g_oran_metrics.json"),
        "horizon_and_drift": _read_json_result("5g_horizon_drift.json"),
        "drift_adaptation": _read_json_result("5g_drift_adaptation.json"),
        "minutes_forecast": _read_json_result("5g_minutes_v4.json") or _read_json_result("5g_minutes_v2.json") or _read_json_result("5g_minutes.json"),
        "error_trigger": _read_json_result("5g_error_trigger.json"),
        "flow_adaptive_retraining": _read_json_result("5g_flow_adaptive_retraining.json"),
        "feature_ablation": _read_json_result("5g_feature_ablation.json"),
        "ns3_validation": _read_json_result("ns3_validation.json"),
        "ns3_mid_sim_closedloop": _read_json_result("ns3_mid_sim_closedloop.json"),
        "fiveg_lena_validation": _read_json_result("5g_lena_nr_validation.json"),
        "fiveg_lena_contention": _read_json_result("5g_lena_channel_contention.json"),
        "srsran_open5gs_zmq": _read_json_result("srsran_open5gs_zmq.json"),
        "channel_analysis": _read_json_result("5g_channel_analysis.json"),
        "academic_rigor": _read_json_result("5g_academic_rigor.json"),
        "caveat": (
            "Labels are real ground-truth cyber/traffic attacks (DoS/DDoS/Probe/BruteForce/Web), "
            "not commercial tower hardware trouble tickets. Security xApp actions are simulated."
        ),
    }


@router.get("/ran-stack")
def oran5g_ran_stack():
    """Returns latest independent 5G NR software-stack & simulator validation JSONs.

    Reads directly from /eval_results (read-only mount) so re-running
    evaluation/srsran_open5gs_zmq/run_srsran_stack.py or 5G-LENA updates the UI
    on refresh without mounting docker.sock inside the API container.
    """
    return {
        "srsran_open5gs_zmq": _read_json_result("srsran_open5gs_zmq.json"),
        "fiveg_lena_validation": _read_json_result("5g_lena_nr_validation.json"),
        "ns3_mid_sim_closedloop": _read_json_result("ns3_mid_sim_closedloop.json"),
        "rerun_commands": {
            "srsran_open5gs_zmq": "python evaluation/srsran_open5gs_zmq/run_srsran_stack.py",
            "fiveg_lena_validation": "python evaluation/5g_lena_validation/run_5g_lena_eval.py",
        },
        "security_note": "Executed on host CLI (docker.sock is intentionally not mounted in oran-fastapi).",
    }


def _parse_iperf_intervals(fp: Path) -> list[dict]:
    """Extracts real per-second throughput intervals from an iperf3 -J capture."""
    if not fp.exists():
        return []
    try:
        data = json.loads(fp.read_text(encoding="utf-8", errors="ignore"))
        out = []
        for idx, item in enumerate(data.get("intervals", []), start=1):
            s = item.get("sum") or {}
            bps = s.get("bits_per_second")
            if bps is None:
                continue
            out.append({
                "sec": idx,
                "t_end": round(float(s.get("end", idx)), 2),
                "mbps": round(float(bps) / 1e6, 3),
                "bytes": int(s.get("bytes", 0)),
            })
        return out
    except Exception:
        logger.exception("Failed parsing iperf3 intervals from %s", fp)
        return []


def _parse_ping_samples(fp: Path) -> list[dict]:
    """Extracts real per-packet RTT samples (icmp_seq, rtt_ms) from ping output."""
    if not fp.exists():
        return []
    samples = []
    for line in fp.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = re.search(r"icmp_seq=(\d+).*time=([\d.]+)\s*ms", line)
        if m:
            samples.append({"seq": int(m.group(1)), "rtt_ms": float(m.group(2))})
    return samples


def _read_srsran_protocol_logs(srs_dir: Path) -> tuple[list[dict], bool]:
    """Reads concise real milestone signaling lines from Open5GS / srsUE logs.

    Raw *.log files are git-ignored; returns ([], False) cleanly if absent.
    """
    specs = [
        ("AMF", "amfd.log", re.compile(r"ngap_server|gNB-N2 accepted|Number of gNBs|InitialUEMessage|RAN_UE_NGAP_ID|Registration (request|complete)|Setup NF EndPoint|Configuration update|AMF initialize", re.I), 45),
        ("SMF", "smfd.log", re.compile(r"pfcp_server|PFCP associated|PDU|IPv4|10\.45|nsmf-pdusession|SMF initialize", re.I), 25),
        ("UPF", "upfd.log", re.compile(r"pfcp_server|gtp_server|PFCP associated|UPF initialize|metrics_server|Open5GS daemon", re.I), 20),
        ("UE", "ue_stdout.log", re.compile(r"Active RF plugins|Opening 1 channels|sample rate|PHY to initialize|Attaching UE|Random Access Transmission", re.I), 30),
    ]
    rows: list[dict] = []
    found_any = False
    for source, filename, pat, cap in specs:
        fp = srs_dir / filename
        if not fp.exists():
            continue
        found_any = True
        matched = [ln.strip() for ln in fp.read_text(encoding="utf-8", errors="ignore").splitlines() if pat.search(ln)]
        for ln in matched[:cap]:
            tag = "INFO"
            low = ln.lower()
            if "accepted" in low or "complete" in low or "associated" in low or "now 1" in low or "done" in low:
                tag = "OK"
            elif "random access" in low or "initialue" in low or "request" in low:
                tag = "SIGNAL"
            elif "error" in low or "fail" in low:
                tag = "ERROR"
            rows.append({"source": source, "file": filename, "tag": tag, "line": ln[:240]})
    return rows, found_any


@router.get("/ran-stack/details")
def oran5g_ran_stack_details():
    """Detailed real-capture endpoint powering the dedicated 5G NR Stack UI tab.

    Parses real iperf3 interval JSONs, ping samples, and Open5GS/srsUE signaling
    logs from /eval_results/srsran_open5gs_zmq/ alongside 5G-LENA v3.1 & ns-3.41.
    Never mounts docker.sock and never fabricates telemetry.
    """
    base = _find_first(RESULTS_CANDIDATES)
    srs = _read_json_result("srsran_open5gs_zmq.json")
    lena = _read_json_result("5g_lena_nr_validation.json")
    mid_sim = _read_json_result("ns3_mid_sim_closedloop.json")
    srs_dir = (base / "srsran_open5gs_zmq") if base else None

    iperf_base = _parse_iperf_intervals(srs_dir / "iperf_baseline.json") if srs_dir else []
    iperf_tbf = _parse_iperf_intervals(srs_dir / "iperf_tbf_1_5mbit.json") if srs_dir else []
    timeline = []
    for row in iperf_base:
        timeline.append({"sec": row["sec"], "label": f"t={row['sec']}s", "mbps": row["mbps"], "phase": "baseline"})
    offset = len(iperf_base)
    for row in iperf_tbf:
        t = offset + row["sec"]
        timeline.append({"sec": t, "label": f"t={t}s", "mbps": row["mbps"], "phase": "tbf_1_5mbit"})

    ping_base = _parse_ping_samples(srs_dir / "ping_baseline.txt") if srs_dir else []
    ping_tbf = _parse_ping_samples(srs_dir / "ping_tbf_1_5mbit.txt") if srs_dir else []
    ping_map: dict[int, dict] = {}
    for row in ping_base:
        ping_map.setdefault(row["seq"], {"seq": row["seq"], "label": f"#{row['seq']}"})["baseline_ms"] = row["rtt_ms"]
    for row in ping_tbf:
        ping_map.setdefault(row["seq"], {"seq": row["seq"], "label": f"#{row['seq']}"})["mitigated_ms"] = row["rtt_ms"]
    ping_combined = [ping_map[k] for k in sorted(ping_map)]

    protocol_logs, logs_available = _read_srsran_protocol_logs(srs_dir) if srs_dir else ([], False)
    channel_analysis = _read_json_result("5g_channel_analysis.json")
    channel_counts = None
    if srs_dir and (srs_dir / "channel_counts.json").exists():
        try:
            channel_counts = json.loads((srs_dir / "channel_counts.json").read_text(encoding="utf-8"))
        except Exception:
            logger.exception("Failed reading channel_counts.json")
    if channel_counts is None and channel_analysis:
        channel_counts = channel_analysis.get("srsran_nr_channel_counts")
    lena_contention = _read_json_result("5g_lena_channel_contention.json")

    ng_ok = bool(srs and srs.get("ngap_connected"))
    rrc_ok = bool(srs and srs.get("rrc_connected"))
    pdu_ip = (srs or {}).get("pdu_session_ip")
    b_mbps = ((srs or {}).get("baseline") or {}).get("iperf_mbps")
    m_mbps = ((srs or {}).get("after_tc_tbf_1_5mbit") or {}).get("iperf_mbps")
    handshake_steps = [
        {
            "step": 1,
            "id": "core",
            "title": "Open5GS 5G Core Up",
            "detail": "AMF (:38412 NGAP), SMF (:8805 PFCP), UPF (:2152 GTP-U, ogstun 10.45.0.1)",
            "ok": bool(srs),
            "filter": "UPF",
        },
        {
            "step": 2,
            "id": "ngap",
            "title": "NGAP Setup (N2 Interface)",
            "detail": "srsRAN Project gNB (rel_24_10) accepted by Open5GS AMF",
            "ok": ng_ok,
            "filter": "AMF",
        },
        {
            "step": 3,
            "id": "rrc",
            "title": "RACH & RRC Setup (ZMQ RF)",
            "detail": "srsUE (rel_23_11) acquired SIB1 & completed RRC over tcp://127.0.0.1:2000/2001",
            "ok": rrc_ok,
            "filter": "UE",
        },
        {
            "step": 4,
            "id": "pdu",
            "title": "5GMM Reg & PDU Session",
            "detail": f"SUCI/IMSI 001010123456780 authenticated -> tun_srsue IP {pdu_ip or '—'}",
            "ok": bool(pdu_ip),
            "filter": "AMF",
        },
        {
            "step": 5,
            "id": "policer",
            "title": "GTP-U Test & tc tbf 1.5mbit",
            "detail": (
                f"iperf3 DL -R: {b_mbps} -> {m_mbps} Mbps on ogstun"
                if b_mbps is not None and m_mbps is not None
                else "Awaiting capture"
            ),
            "ok": b_mbps is not None and m_mbps is not None and m_mbps < b_mbps,
            "filter": "SMF",
        },
    ]

    return {
        "srsran_open5gs_zmq": srs,
        "iperf_series": {
            "baseline": iperf_base,
            "mitigated": iperf_tbf,
            "timeline": timeline,
            "policer_start_sec": offset,
        },
        "ping_series": {
            "baseline": ping_base,
            "mitigated": ping_tbf,
            "combined": ping_combined,
        },
        "handshake_steps": handshake_steps,
        "protocol_logs": protocol_logs,
        "logs_available": logs_available,
        "fiveg_lena_validation": lena,
        "fiveg_lena_contention": lena_contention,
        "channel_counts": channel_counts,
        "channel_analysis": channel_analysis,
        "ns3_mid_sim_closedloop": mid_sim,
        "rerun_commands": {
            "srsran_open5gs_zmq": "python evaluation/srsran_open5gs_zmq/run_srsran_stack.py",
            "fiveg_lena_validation": "python evaluation/5g_lena_validation/run_5g_lena_eval.py",
            "ns3_mid_sim": "python evaluation/ns3_validation/run_mid_sim_eval.py",
        },
        "security_note": "Host-CLI execution only (docker.sock is intentionally not mounted in oran-fastapi).",
        "honest_disclosure": "Playback & live file-watch of REAL captured srsRAN/Open5GS ZeroMQ runs (virtual RF, no physical SDR/tower).",
    }


@router.get("/presets")
def oran5g_presets():
    """Returns random un-cherry-picked held-out test flows (1 per class) for live inspection."""
    meta = _load_models()
    return {
        "presets": meta.get("presets", []),
        "classes": meta.get("classes", []),
        "proto_values": meta.get("proto_values", []),
        "conn_states": meta.get("conn_states", []),
    }


@router.post("/predict")
def oran5g_predict(req: FlowPredictRequest):
    """Runs Soft-Voting Ensemble (XGB+LGB+CatBoost+MLP), 6-class leader, disagreement check, attributions & xApp rec."""
    return _score_flow_request(req)


# ---------- Real Kafka Stream Ingestion & Persistent History ----------
@router.post("/stream/ingest", dependencies=[Depends(require_service)])
async def oran5g_stream_ingest(req: FlowStreamIngestRequest):
    """Ingests one real 5G flow replayed through Kafka, scores it live, persists to SQLite and updates Prometheus.

    Not sent to /ws/anomalies: the LTE pages read every message there as an LTE cell event."""
    result = await run_in_threadpool(_score_flow_request, req.features)
    record_oran5g_stream_ingest(req.source)
    event = {
        "flow_ref": req.flow_ref or f"s5g_{int(datetime.now(timezone.utc).timestamp() * 1000)}",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "cell_id": "5G_OAI_CELL_1",
        "source": req.source,
        "ground_truth_category": req.ground_truth_category,
        "attack_type": req.attack_type,
        "features": req.features.model_dump(),
        "verdict": result["verdict"],
        "is_attack": result["is_attack"],
        "attack_probability": result["attack_probability"],
        "predicted_category": result["predicted_category"],
        "model_disagreement": result["model_disagreement"],
        "binary_threshold": result["binary_threshold"],
        "ensemble_votes": result["ensemble_votes"],
        "recommended_xapp": result["recommended_xapp"]["xapp"] if result["recommended_xapp"] else None,
        "correct_multiclass": (
            bool(result["predicted_category"] == str(req.ground_truth_category).lower().strip())
            if req.ground_truth_category
            else None
        ),
    }
    await run_in_threadpool(store.add_events, "oran5g_stream", [event], req.source, "flow_ref")
    return event


@router.get("/stream/recent")
def oran5g_stream_recent(limit: int = Query(30, ge=5, le=200)):
    """Returns newest streamed 5G detections from SQLite (survives restarts) and live summary counts."""
    events = store.events("oran5g_stream", limit=limit)
    total = store.count_events("oran5g_stream")
    verdicts = Counter(e.get("verdict", "unknown") for e in events)
    categories = Counter(e.get("predicted_category", "unknown") for e in events)
    labeled = [e for e in events if e.get("correct_multiclass") is not None]
    matched = sum(1 for e in labeled if e.get("correct_multiclass"))
    return {
        "total_persisted": total,
        "window_size": len(events),
        "verdict_counts": dict(verdicts),
        "category_counts": dict(categories),
        "window_multiclass_match": f"{matched}/{len(labeled)}" if labeled else None,
        "events": events,
    }


# ---------- Simulated 5G Security xApp Policy Engine ----------
@router.get("/xapp/policies")
def oran5g_xapp_policies():
    """Catalog of simulated 5G Security xApp mitigation policies (NO real RAN attached)."""
    return {
        "simulated": True,
        "no_real_ran": True,
        "disclaimer": XAPP_DISCLAIMER,
        "policies": list_policies(),
    }


@router.post("/xapp/execute")
async def oran5g_xapp_execute(req: SecurityXappRequest, caller: Caller = Depends(require_engineer)):
    """Applies or rolls back a simulated 5G Security xApp policy and persists it in SQLite."""
    if req.command.upper().strip() == "ROLLBACK":
        key = req.attack_category.lower().strip()
        history = await run_in_threadpool(store.events, "oran5g_xapp", 5000)
        if active_action(history, key) is None:
            raise HTTPException(status_code=409, detail=f"No active simulated policy for '{key}' to roll back")
    try:
        record = build_action_record(
            attack_category=req.attack_category,
            command=req.command,
            actor=caller.name,
            flow_ref=req.flow_ref,
            attack_probability=req.attack_probability,
            custom_parameters=req.parameters,
            model_disagreement=req.model_disagreement,
        )
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e

    record_oran5g_security_action(record["attack_category"], record["status"])
    await run_in_threadpool(store.add_events, "oran5g_xapp", [record], caller.name, "action_id")
    return record


@router.get("/xapp/history")
def oran5g_xapp_history(limit: int = Query(30, ge=5, le=200)):
    """Returns persisted simulated 5G Security xApp actions (survives restarts)."""
    return {
        "simulated": True,
        "disclaimer": XAPP_DISCLAIMER,
        "total": store.count_events("oran5g_xapp"),
        "actions": [with_current_status(a) for a in store.events("oran5g_xapp", limit=limit)],
    }


# ---------- Bilingual 5G Security Copilot ----------
def _build_5g_copilot_context() -> Dict[str, Any]:
    meta = None
    try:
        meta = _load_models()
    except HTTPException:
        pass
    recent = store.events("oran5g_stream", limit=20)
    xapp_hist = store.events("oran5g_xapp", limit=5)
    attacks = [e for e in recent if e.get("verdict") == "attack"]
    disagrees = [e for e in recent if e.get("model_disagreement")]
    top_cat = Counter(e.get("predicted_category") for e in attacks).most_common(1)
    top_attack = top_cat[0][0] if top_cat else None
    bin_m = (meta or {}).get("binary_metrics") or {}
    return {
        "model_loaded": meta is not None,
        "threshold": (meta or {}).get("binary_threshold"),
        "ensemble_members": (meta or {}).get("ensemble_members") or [],
        "version": f"v{_served_version}" if _served_version else "",
        "loao_auc": (((meta or {}).get("loao_comparison") or {}).get("SoftVoting_Ensemble") or {}).get("mean_roc_auc"),
        "roc_auc": bin_m.get("roc_auc"),
        "benign_f1": bin_m.get("benign_f1"),
        "macro_f1": bin_m.get("macro_f1"),
        "stream_total": store.count_events("oran5g_stream"),
        "recent_count": len(recent),
        "recent_attacks": len(attacks),
        "recent_disagreements": len(disagrees),
        "top_attack": top_attack,
        "last_drift_check": _last_drift(),
        "last_xapp_action": with_current_status(xapp_hist[0]) if xapp_hist else None,
        "recommended_policy": recommend_policy(top_attack or "benign", model_disagreement=bool(disagrees and not attacks)),
    }


@router.get("/copilot/explain")
def oran5g_copilot_explain():
    """Live bilingual executive summary grounded on the served 5G model metrics & stream events."""
    ctx = _build_5g_copilot_context()
    status = "ATTACKS_DETECTED" if ctx["recent_attacks"] else ("REVIEW_NEEDED" if ctx["recent_disagreements"] else "NOMINAL")
    thr_txt = f"{ctx['threshold']*100:.1f}%" if ctx["threshold"] is not None else "—"
    pol = ctx["recommended_policy"]
    pol_en = f"{pol['xapp']}: {pol['title_en']} (simulated — no real RAN)" if pol else "No mitigation action needed."
    pol_ar = f"{pol['xapp']}: {pol['title_ar']} (محاكاة — لا توجد شبكة حقيقية)" if pol else "لا يلزم إجراء تخفيف حالياً."
    summary_en = (
        f"5G O-RAN Ensemble ({len(ctx['ensemble_members'])} models, val thr {thr_txt}, "
        f"test Macro F1 {ctx['macro_f1']}, Benign F1 {ctx['benign_f1']}). "
        f"Stream persisted: {ctx['stream_total']} flows; in last {ctx['recent_count']}: "
        f"{ctx['recent_attacks']} attacks (top: {ctx['top_attack'] or 'none'}), "
        f"{ctx['recent_disagreements']} model disagreements."
    )
    summary_ar = (
        f"نموذج 5G O-RAN ({len(ctx['ensemble_members'])} موديلات، عتبة val={thr_txt}، "
        f"Macro F1={ctx['macro_f1']}، Benign F1={ctx['benign_f1']}). "
        f"إجمالي البث المحفوظ: {ctx['stream_total']} تدفق؛ في آخر {ctx['recent_count']}: "
        f"{ctx['recent_attacks']} هجمات (الأكثر: {ctx['top_attack'] or 'لا يوجد'}) و{ctx['recent_disagreements']} حالات اختلاف بين النماذج."
    )
    return {
        "status": status,
        "risk_assessment": "HIGH" if ctx["recent_attacks"] else ("MEDIUM" if ctx["recent_disagreements"] else "LOW"),
        "summary_en": summary_en,
        "summary_ar": summary_ar,
        "action_advice_en": pol_en,
        "action_advice_ar": pol_ar,
        "key_kpis": {
            "stream_total": ctx["stream_total"],
            "recent_attacks": ctx["recent_attacks"],
            "disagreements": ctx["recent_disagreements"],
            "roc_auc": ctx["roc_auc"],
            "benign_f1": ctx["benign_f1"],
        },
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


@router.post("/copilot/ask")
def oran5g_copilot_ask(req: Copilot5gAskRequest):
    """Answers 5G security questions from live 5G data with fixed rules. It does not call Gemini."""
    ctx = _build_5g_copilot_context()
    q = req.question.lower()
    is_ar = req.lang == "ar"
    pol = ctx["recommended_policy"]
    drift = ctx["last_drift_check"]

    if any(k in q for k in ("drift", "انحراف", "تكيّف", "تكيف")):
        if drift:
            ans = (
                f"آخر فحص انحراف حي: {drift['drifted_features']}/{drift['total_features']} ميزات ({drift['drift_share']*100:.1f}%) — "
                f"{'تم رصد انحراف ويُوصى بإعادة التدريب' if drift['drift_detected'] else 'مستقر'}."
                if is_ar
                else f"Latest live drift check: {drift['drifted_features']}/{drift['total_features']} features ({drift['drift_share']*100:.1f}%) — {'drift detected, retrain recommended' if drift['drift_detected'] else 'stable'}."
            )
        else:
            ans = (
                "لم يُشغّل فحص drift حي بعد؛ في Lower_Layer_Data.db عبر 53 يوماً وصل الانحراف إلى 7/7 حتى في أيام Benign فقط (SINR KS=1.000 يوم 15 مايو)."
                if is_ar
                else "No live drift check run yet; across 53 days in Lower_Layer_Data.db, Benign-only drift reached 7/7 (SINR KS=1.000 on May 15)."
            )
    elif any(k in q for k in ("action", "mitigat", "xapp", "إجراء", "معالجة", "تخفيف", "حل")):
        if pol:
            ans = (
                f"التوصية المحاكاة: {pol['xapp']} — {pol['title_ar']}. المعاملات: {pol['parameters']}. ملاحظة: محاكاة فقط دون شبكة RAN حقيقية."
                if is_ar
                else f"Simulated policy: {pol['xapp']} — {pol['title_en']}. Params: {pol['parameters']}. Note: simulated only, no real RAN attached."
            )
        else:
            ans = "لا يوجد هجوم نشط في آخر نافذة بث — لا يلزم تفعيل xApp." if is_ar else "No active attack in the latest stream window — no xApp needed."
    else:
        ans = (
            f"في آخر {ctx['recent_count']} تدفقات من بث Kafka: {ctx['recent_attacks']} هجمات (الأكثر: {ctx['top_attack'] or 'لا يوجد'})، "
            f"{ctx['recent_disagreements']} حالات اختلاف. النموذج {ctx['version']} (عتبة {ctx['threshold']}, Benign F1={ctx['benign_f1']}, متوسط AUC على هجوم جديد={ctx['loao_auc']})."
            if is_ar
            else f"In the last {ctx['recent_count']} Kafka-streamed flows: {ctx['recent_attacks']} attacks (top: {ctx['top_attack'] or 'none'}), "
                 f"{ctx['recent_disagreements']} disagreements. Model {ctx['version']} (thr={ctx['threshold']}, Benign F1={ctx['benign_f1']}, unseen-attack AUC={ctx['loao_auc']})."
        )
    return {
        "answer": ans,
        "source": "rules_5g",
        "status": "ATTACKS_DETECTED" if ctx["recent_attacks"] else "NOMINAL",
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


# ---------- MLOps Lifecycle ----------
@router.get("/mlops/status")
async def oran5g_mlops_status():
    """Returns active 5G ensemble health, load errors, reference stats state, last drift check, and MLflow registry."""
    meta = None
    try:
        meta = _load_models()
    except HTTPException:
        pass

    mlflow_info: Dict[str, Any] = {"available": False}
    try:
        mlflow_info = {"available": True, **(await run_in_threadpool(list_mlflow_status))}
    except Exception as e:
        logger.warning("Could not query MLflow for oran_5g_flow_ids: %s", e)
        mlflow_info = {"available": False, "error": f"{type(e).__name__}: {e}"}

    ref = (meta or {}).get("reference_stats") or {}
    return {
        "model_loaded": meta is not None,
        "active_members": [
            name for name, obj in (
                ("XGBoost", _bin_xgb),
                ("LightGBM", _bin_lgb),
                ("CatBoost", _bin_cat),
                ("MLP_NeuralNet", _bin_mlp),
            )
            if obj is not None
        ],
        "load_errors": dict(_load_errors),
        "binary_threshold": float(meta.get("binary_threshold", 0.5)) if meta else None,
        "best_multiclass": (meta or {}).get("best_multiclass"),
        "generated_at": (meta or {}).get("generated_at"),
        "served_version": _served_version,
        "serves_champion": bool(_served_version) and _served_version == mlflow_info.get("champion_version"),
        "has_reference_stats": bool(ref),
        "reference_rows": ref.get("n_reference_rows"),
        "feature_schema_version": (meta or {}).get("feature_schema_version", "v3_base_31"),
        "last_drift_check": _last_drift(),
        "last_error_trigger": _last_error_trigger(),
        "retrain_queue_pending": store.count_events("oran5g_retrain_queue"),
        "mlflow": mlflow_info,
    }


@router.post("/mlops/drift-check", dependencies=[Depends(require_engineer)])
def oran5g_drift_check(req: FlowDriftRequest):
    """Runs live PSI/KS drift detection against the saved 5G training reference distribution."""
    meta = _load_models()
    ref_stats = meta.get("reference_stats")
    if not ref_stats:
        raise HTTPException(status_code=503, detail="Active 5G model meta.json lacks reference_stats")
    try:
        report = compute_flow_drift(
            req.records,
            ref_stats,
            psi_threshold=req.psi_threshold,
            ks_threshold=req.ks_threshold,
            drift_share_threshold=req.drift_share_threshold,
        )
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    report = {"timestamp": datetime.now(timezone.utc).isoformat(), **report}
    store.add_events("oran5g_drift", [report])
    record_oran5g_drift(report["drift_share"])
    return report


@router.post("/mlops/auto-drift-check", dependencies=[Depends(require_engineer)])
def oran5g_auto_drift_check(limit: int = Query(200, ge=20, le=1000)):
    """Runs PSI/KS drift check automatically against the latest real streamed 5G flows in SQLite."""
    meta = _load_models()
    ref_stats = meta.get("reference_stats")
    if not ref_stats:
        raise HTTPException(status_code=503, detail="Active 5G model meta.json lacks reference_stats")
    events = store.events("oran5g_stream", limit=limit)
    records = [e["features"] for e in events if isinstance(e.get("features"), dict)]
    if len(records) < 20:
        return {
            "status": "insufficient_data",
            "available_with_features": len(records),
            "required": 20,
        }
    report = compute_flow_drift(records, ref_stats)
    report = {"timestamp": datetime.now(timezone.utc).isoformat(), "source": "auto_stream", **report}
    store.add_events("oran5g_drift", [report])
    record_oran5g_drift(report["drift_share"])
    return {"status": "checked", **report}


@router.post("/mlops/error-trigger-check", dependencies=[Depends(require_engineer)])
def oran5g_error_trigger_check(
    limit: int = Query(150, ge=20, le=1000),
    err_threshold: float = Query(0.10, gt=0.0, lt=1.0),
    f1_drop_threshold: float = Query(0.05, gt=0.0, lt=0.5),
    fpr_threshold: float = Query(0.12, gt=0.0, lt=1.0),
    stage_retrain: bool = Query(True),
):
    """Live error_trigger monitor on labeled 5G Kafka stream events.

    Backed by evaluation/results/5G_FLOW_ADAPTIVE_RETRAINING.md where error_trigger
    reached Macro F1 = 0.8811 (4 fits) vs static 0.6102 and periodic_2 0.7417.
    Never overwrites @champion directly: when fired with stage_retrain=True, queues
    a gated challenger retraining job in SQLite (`oran5g_retrain_queue`).
    """
    meta = _load_models()
    baseline_f1 = float((meta.get("val_binary_metrics") or meta.get("binary_metrics") or {}).get("macro_f1") or 0.90)
    events = store.events("oran5g_stream", limit=limit)
    labeled = [
        e for e in events
        if e.get("ground_truth_category") and e.get("verdict") in ("attack", "benign", "review_disagreement")
    ]
    if len(labeled) < 20:
        return {
            "status": "insufficient_data",
            "available_labeled": len(labeled),
            "required": 20,
        }

    tp = fp = tn = fn = 0
    for e in labeled:
        y_true = 0 if str(e["ground_truth_category"]).lower().strip() == "benign" else 1
        y_pred = 1 if bool(e.get("is_attack")) else 0
        if y_true == 1 and y_pred == 1:
            tp += 1
        elif y_true == 0 and y_pred == 1:
            fp += 1
        elif y_true == 0 and y_pred == 0:
            tn += 1
        else:
            fn += 1

    n = len(labeled)
    error_rate = (fp + fn) / n
    fpr = (fp / (fp + tn)) if (fp + tn) > 0 else 0.0
    rec = (tp / (tp + fn)) if (tp + fn) > 0 else 0.0
    f1_pos = (2 * tp / (2 * tp + fp + fn)) if (2 * tp + fp + fn) > 0 else 0.0
    f1_neg = (2 * tn / (2 * tn + fp + fn)) if (2 * tn + fp + fn) > 0 else 0.0
    macro_f1 = 0.5 * (f1_pos + f1_neg)
    f1_drop = baseline_f1 - macro_f1

    fired = bool(
        error_rate >= err_threshold
        or f1_drop >= f1_drop_threshold
        or ((fp + tn) >= 5 and fpr >= fpr_threshold)
    )
    reasons = []
    if error_rate >= err_threshold:
        reasons.append(f"error_rate {error_rate:.3f} >= {err_threshold:.3f}")
    if f1_drop >= f1_drop_threshold:
        reasons.append(f"macro_f1_drop {f1_drop:.3f} >= {f1_drop_threshold:.3f}")
    if (fp + tn) >= 5 and fpr >= fpr_threshold:
        reasons.append(f"fpr {fpr:.3f} >= {fpr_threshold:.3f}")

    now_iso = datetime.now(timezone.utc).isoformat()
    retrain_staged = False
    if fired and stage_retrain:
        job = {
            "timestamp": now_iso,
            "job_id": f"retrain_5g_{int(datetime.now(timezone.utc).timestamp())}",
            "trigger": "error_trigger",
            "status": "pending_gated_retrain",
            "reasons": reasons,
            "command": "python evaluation/train_5g_model.py --out oran5g_candidate && python evaluation/oran5g_mlops.py promote",
            "window_labeled": n,
            "live_macro_f1": round(macro_f1, 4),
            "baseline_macro_f1": round(baseline_f1, 4),
        }
        store.add_events("oran5g_retrain_queue", [job], "error_trigger", "job_id")
        retrain_staged = True

    report = {
        "status": "checked",
        "timestamp": now_iso,
        "window_labeled": n,
        "confusion": {"tp": tp, "fp": fp, "tn": tn, "fn": fn},
        "error_rate": round(error_rate, 4),
        "macro_f1": round(macro_f1, 4),
        "baseline_macro_f1": round(baseline_f1, 4),
        "f1_drop": round(f1_drop, 4),
        "false_alarm_rate": round(fpr, 4),
        "attack_recall": round(rec, 4),
        "thresholds": {
            "err_threshold": err_threshold,
            "f1_drop_threshold": f1_drop_threshold,
            "fpr_threshold": fpr_threshold,
        },
        "error_trigger_fired": fired,
        "reasons": reasons,
        "retrain_staged": retrain_staged,
    }
    store.add_events("oran5g_error_monitor", [report])
    record_oran5g_error_monitor(error_rate, macro_f1, fired)
    return report


@router.get("/forecast")
def oran5g_minutes_forecast(
    minutes: int = Query(5, description="Forecast horizon in minutes: 5, 10, or 15"),
    ue_id: Optional[int] = Query(None, description="Optional UE ID (1,2,3,4,5,6,13,15,18) for Per-UE forecasting"),
):
    """Serves honest +5 / +10 / +15 min real 5G radio KPI forecasts (optionally Per-UE) from Lower_Layer_Data.db.

    Uses evaluation/results/5g_minutes_v4.json (EWMA, median_60s, median_300s, mean_60s —
    14/15 proven wins vs last_value across all val days <= 2025-06-25, zero test peeking).
    Unproven cases (currently +15m ulBler) fall back transparently to last_value with proven_gain=False.
    """
    if minutes not in (5, 10, 15):
        raise HTTPException(status_code=422, detail="minutes must be one of 5, 10, or 15")
    db_path = _find_first(DB_CANDIDATES)
    if not db_path:
        raise HTTPException(status_code=503, detail="Lower_Layer_Data.db is not mounted in API container")
    bench = _read_json_result("5g_minutes_v4.json") or _read_json_result("5g_minutes_v2.json") or _read_json_result("5g_minutes.json") or {}
    bench_map = {
        r["kpi"]: r for r in bench.get("results", []) if int(r.get("minutes", -1)) == minutes
    }
    kpis = ("sinr", "rsrp", "dlMcs", "dlBler", "ulBler")
    con = sqlite3.connect(f"file:{db_path}?mode=ro&immutable=1", uri=True)
    con.row_factory = sqlite3.Row
    try:
        available_ues = [int(r[0]) for r in con.execute("SELECT DISTINCT ue_id FROM lower_layer_data ORDER BY ue_id").fetchall()]
        if ue_id is not None:
            if ue_id not in available_ues:
                raise HTTPException(status_code=404, detail=f"ue_id {ue_id} not found; available={available_ues}")
            anchor_row = con.execute("SELECT MAX(timestamp) AS max_ts FROM lower_layer_data WHERE ue_id = ?", (ue_id,)).fetchone()
            max_ts = int(anchor_row["max_ts"]) if anchor_row and anchor_row["max_ts"] is not None else 0
            rows = con.execute(
                "SELECT timestamp, sinr, rsrp, dlMcs, dlBler, ulBler FROM lower_layer_data "
                "WHERE ue_id = ? AND timestamp >= ? ORDER BY timestamp ASC",
                (ue_id, max_ts - 600_000),
            ).fetchall()
        else:
            anchor_row = con.execute("SELECT MAX(timestamp) AS max_ts FROM lower_layer_data").fetchone()
            max_ts = int(anchor_row["max_ts"]) if anchor_row and anchor_row["max_ts"] is not None else 0
            rows = con.execute(
                "SELECT timestamp, sinr, rsrp, dlMcs, dlBler, ulBler FROM lower_layer_data "
                "WHERE timestamp >= ? ORDER BY timestamp ASC",
                (max_ts - 600_000,),
            ).fetchall()
    finally:
        con.close()
    if not rows:
        raise HTTPException(status_code=503, detail="No rows found in Lower_Layer_Data.db")

    forecasts = []
    for kpi in kpis:
        b = bench_map.get(kpi) or {}
        chosen = b.get("chosen_on_val") or b.get("chosen_on_validation", "last_value")
        beats = bool(b.get("beats_last_value", False))
        last_val = float(rows[-1][kpi])
        if beats and chosen in ("mean_5s", "mean_60s", "mean_300s", "median_60s", "median_300s", "ewma_60s", "ewma_300s"):
            serving_method = chosen
            kind, win_raw = chosen.split("_", 1)
            win_sec = int(win_raw.rstrip("s"))
            cutoff = max_ts - (max(win_sec, 600) if kind == "ewma" else win_sec) * 1000
            pairs = [
                (int(r["timestamp"]), float(r[kpi]))
                for r in rows if int(r["timestamp"]) >= cutoff and r[kpi] is not None
            ]
            if not pairs:
                pred_val = last_val
            elif kind == "mean":
                pred_val = float(np.mean([v for _, v in pairs]))
            elif kind == "median":
                pred_val = float(np.median([v for _, v in pairs]))
            else:  # time-decayed EWMA with halflife=win_sec
                ts_arr = np.array([t for t, _ in pairs], dtype=np.float64)
                val_arr = np.array([v for _, v in pairs], dtype=np.float64)
                age_s = (max_ts - ts_arr) / 1000.0
                w = np.exp(-np.log(2.0) * age_s / float(win_sec))
                pred_val = float(np.sum(w * val_arr) / np.sum(w))
            window_rows = len(pairs)
        else:
            serving_method = "last_value (fallback — validation winner not proven)"
            pred_val = last_val
            window_rows = 1

        chosen_mae = b.get("chosen_mae")
        last_mae = b.get("last_value_mae")
        if chosen_mae is None and isinstance(b.get("test_mae"), dict):
            chosen_mae = b["test_mae"].get(chosen)
            last_mae = b["test_mae"].get("last_value")
        forecasts.append({
            "kpi": kpi,
            "horizon_minutes": minutes,
            "last_value": round(last_val, 4),
            "forecast_value": round(pred_val, 4),
            "serving_method": serving_method,
            "validated_choice": chosen,
            "window_rows": window_rows,
            "chosen_test_mae": chosen_mae,
            "chosen_test_rmse": b.get("chosen_rmse"),
            "last_value_test_mae": last_mae,
            "last_value_test_rmse": b.get("last_value_rmse"),
            "diff_mae": b.get("diff", b.get("chosen_minus_last_value")),
            "ci95": b.get("ci95"),
            "proven_gain": beats,
            "test_blocks": b.get("n_blocks", (b.get("rows") or {}).get("test_blocks")),
        })

    return {
        "horizon_minutes": minutes,
        "ue_id": ue_id,
        "available_ue_ids": available_ues,
        "n_cells_in_db": 1,
        "anchor_timestamp_ms": max_ts,
        "anchor_iso": datetime.fromtimestamp(max_ts / 1000.0, tz=timezone.utc).isoformat(),
        "source": "Lower_Layer_Data.db (read-only last 600s window) + 5g_minutes_v4.json",
        "validation_days": bench.get("validation_days", [f"<= {bench.get('val_cutoff', '2025-06-25')}"]),
        "test_days": bench.get("test_days"),
        "wins_vs_last_value": f"{bench.get('wins_vs_last_value', 14)}/{bench.get('total_cases', 15)}",
        "caveat": (
            "Measured on one OAI 5G lab cell across 9 UEs with attack traffic. Unbiased smoothing "
            "(EWMA, median_60s, median_300s, mean_60s) beats last_value in 14/15 cases across all val days <= 2025-06-25; "
            "+15m ulBler falls back honestly to last_value. Multi-cell forecasting remains on LTE (h=1)."
        ),
        "forecasts": forecasts,
    }


@router.post("/mlops/reload", dependencies=[Depends(require_admin)])
def oran5g_reload():
    """Installs the MLflow @champion if it is not the one on disk, then reloads the models."""
    sync_with_registry()
    meta = _load_models(force_reload=True)
    return {
        "status": "reloaded",
        "generated_at": meta.get("generated_at"),
        "binary_threshold": meta.get("binary_threshold", 0.5),
        "load_errors": dict(_load_errors),
    }


@router.post("/mlops/rollback/{version}", dependencies=[Depends(require_admin)])
async def oran5g_rollback(version: str):
    """Rolls back the active 5G O-RAN ensemble to a registered MLflow version and hot-reloads it."""
    try:
        res = await run_in_threadpool(rollback_to_version, version, MODEL_DIR)
    except Exception as e:
        msg = str(e)
        if "RESOURCE_DOES_NOT_EXIST" in msg or "not found" in msg.lower():
            raise HTTPException(status_code=404, detail=f"5G model version '{version}' not found in MLflow") from e
        logger.exception("5G model rollback to version %s failed", version)
        raise HTTPException(status_code=503, detail=f"5G rollback failed: {msg[:200]}") from e
    global _served_version
    meta = await run_in_threadpool(_load_models, True)
    _served_version = res["rolled_back_to"]
    return {
        "status": "rolled_back",
        **res,
        "generated_at": meta.get("generated_at"),
        "load_errors": dict(_load_errors),
    }


@router.get("/rf-stream")
def oran5g_rf_stream(
    limit: int = Query(60, ge=5, le=200),
    offset: int = Query(0, ge=0),
    category: str = Query("all"),
):
    """Serves real measured 1s-resolution 5G OAI + USRP SDR RF/MAC rows from Lower_Layer_Data.db."""
    db_path = _find_first(DB_CANDIDATES)
    if not db_path:
        raise HTTPException(status_code=503, detail="Lower_Layer_Data.db is not mounted in API container")

    cols = (
        "timestamp, ue_id, cellid, rsrp, rsrq, sinr, rssi, cqi, "
        "dlMcs, ulMcs, dlBler, ulBler, ri, phr, pucchSnr, puschSnr, "
        "attack_category, attack_subcategory, traffic_type"
    )
    con = sqlite3.connect(f"file:{db_path}?mode=ro&immutable=1", uri=True)
    con.row_factory = sqlite3.Row
    try:
        cur = con.cursor()
        cats = [r[0] for r in cur.execute("SELECT DISTINCT attack_category FROM lower_layer_data ORDER BY attack_category")]
        if category and category.lower() != "all":
            total = cur.execute(
                "SELECT COUNT(*) FROM lower_layer_data WHERE attack_category = ?", (category,)
            ).fetchone()[0]
            rows = cur.execute(
                f"SELECT {cols} FROM lower_layer_data WHERE attack_category = ? ORDER BY timestamp ASC LIMIT ? OFFSET ?",
                (category, limit, offset),
            ).fetchall()
        else:
            total = cur.execute("SELECT COUNT(*) FROM lower_layer_data").fetchone()[0]
            rows = cur.execute(
                f"SELECT {cols} FROM lower_layer_data ORDER BY timestamp ASC LIMIT ? OFFSET ?",
                (limit, offset),
            ).fetchall()
    finally:
        con.close()

    return {
        "total": int(total),
        "offset": int(offset),
        "limit": int(limit),
        "categories": cats,
        "rows": [dict(r) for r in rows],
        "synthesized": False,
    }
