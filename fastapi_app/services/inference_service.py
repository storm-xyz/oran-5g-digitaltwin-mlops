"""
Inference service orchestrating ML model predictions, fallback heuristic rules,
and SHAP root cause explanations.
"""

import logging
import os
from datetime import datetime, timezone
from typing import List, Optional, Tuple, Dict, Any
import pandas as pd
from fastapi import HTTPException

from schemas import CellMetricsInput, PredictionResponse, BatchPredictionResponse, RootCauseAnalysis
from core.prometheus_metrics import record_prediction
from core.state import model_manager, shap_explainer
from services.alert_notifier import notify_alert

logger = logging.getLogger(__name__)


def pick_metric(metrics: dict, primary: str, fallback: str, default: Optional[float] = None) -> Optional[float]:
    """
    Reads a metric preferring `primary` then `fallback`.
    Only `None` counts as missing, so a legitimate 0.0 is preserved.
    """
    for key in (primary, fallback):
        value = metrics.get(key)
        if value is not None:
            return value
    return default


def value_or(value: Optional[float], default: float) -> float:
    """Returns `value` unless it is None — a real 0.0 reading is not 'missing'."""
    return default if value is None else value


def metrics_to_dataframe(metrics_list: List[CellMetricsInput]) -> pd.DataFrame:
    """Converts a list of CellMetricsInput into a pandas DataFrame."""
    records = [m.model_dump() for m in metrics_list]
    return pd.DataFrame(records)


def run_rule_based_check(metrics: CellMetricsInput) -> Tuple[bool, float]:
    """Evaluates 3GPP telecom KPI thresholds for heuristic anomaly detection."""
    is_anomaly = bool(
        value_or(metrics.kpi_dcr, 0.0) > 0.05 or
        value_or(metrics.kpi_rrc_sr, 100.0) < 99.0 or
        value_or(metrics.cell_availability, 100.0) < 99.0 or
        value_or(metrics.handover_success_rate, 100.0) < 95.0
    )
    anomaly_prob = 0.95 if is_anomaly else 0.05
    return is_anomaly, anomaly_prob


def run_prediction(metrics: CellMetricsInput) -> PredictionResponse:
    """Shared prediction logic with model inference and fallback rule-based engine."""
    if not model_manager.is_loaded:
        is_anomaly, anomaly_prob = run_rule_based_check(metrics)
        record_prediction(is_anomaly)
        return PredictionResponse(
            cell_id=metrics.cell_id,
            is_anomaly=is_anomaly,
            anomaly_probability=anomaly_prob,
            model_version="v1.0.0-heuristic",
            model_type="Rule-Based",
            timestamp=datetime.now(timezone.utc).isoformat()
        )

    df = metrics_to_dataframe([metrics])

    try:
        # update_state=True: this reading becomes part of the cell's window history.
        predictions, probabilities, X_prepared = model_manager.predict_df_with_features(df, update_state=True)
        is_anomaly = bool(predictions[0])
        record_prediction(is_anomaly)

        if probabilities.ndim == 2 and probabilities.shape[1] >= 2:
            anomaly_prob = float(probabilities[0][1])
        else:
            anomaly_prob = float(probabilities[0]) if is_anomaly else 0.0

        # SHAP root cause analysis for anomalies
        root_cause = None
        if is_anomaly and shap_explainer.is_ready:
            try:
                explanation = shap_explainer.explain(X_prepared, top_k=6)
                if explanation:
                    root_cause = RootCauseAnalysis(**explanation)
            except Exception as e:
                logger.debug(f"SHAP explanation failed for this prediction: {e}")

        # Background replay cycles through 20,250 distinct cell_ids every 2s, so
        # continuous stream alerts are opt-in (ALERT_STREAM_ENABLED=true) and
        # throttled globally across all cells (ALERT_STREAM_COOLDOWN_SEC, default 30m).
        stream_alerts_on = os.getenv("ALERT_STREAM_ENABLED", "false").strip().lower() in ("1", "true", "yes")
        if stream_alerts_on and is_anomaly:
            try:
                alert_threshold = float(os.getenv("ALERT_ANOMALY_THRESHOLD", "0.95"))
            except ValueError:
                alert_threshold = 0.95
            try:
                stream_cd = int(os.getenv("ALERT_STREAM_COOLDOWN_SEC", "1800"))
            except ValueError:
                stream_cd = 1800
            if anomaly_prob >= alert_threshold:
                contribs = getattr(root_cause, "contributions", None) or getattr(root_cause, "top_contributors", None)
                top_feat = contribs[0].feature if contribs else "n/a"
                notify_alert(
                    key="stream_anomaly_global",
                    text=(
                        f"🚨 O-RAN Stream Anomaly Summary | Cell: {metrics.cell_id} | "
                        f"Prob: {anomaly_prob:.2%} | Top KPI: {top_feat} | "
                        f"Model: v{model_manager.model_version or 'heuristic'}"
                    ),
                    metadata={
                        "cell_id": metrics.cell_id,
                        "anomaly_probability": round(anomaly_prob, 4),
                        "top_feature": top_feat,
                        "model_version": model_manager.model_version,
                    },
                    cooldown_sec=stream_cd,
                )

        return PredictionResponse(
            cell_id=metrics.cell_id,
            is_anomaly=is_anomaly,
            anomaly_probability=anomaly_prob,
            model_version=model_manager.model_version or "v1.0.0-heuristic",
            model_type=model_manager.model_type or "XGBoost",
            run_id=model_manager.run_id or "run-oran-fallback",
            timestamp=datetime.now(timezone.utc).isoformat(),
            root_cause=root_cause,
        )
    except Exception as e:
        logger.error(f"Prediction failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


def run_batch_prediction(records: List[CellMetricsInput]) -> BatchPredictionResponse:
    """Batch prediction logic supporting hundreds of cell metric inputs."""
    if not records:
        return BatchPredictionResponse(
            predictions=[],
            model_version=model_manager.model_version or "v1.0.0-heuristic",
            run_id=model_manager.run_id or "run-oran-fallback"
        )

    if not model_manager.is_loaded:
        response_preds = []
        for record in records:
            is_anomaly, anomaly_prob = run_rule_based_check(record)
            response_preds.append(
                PredictionResponse(
                    cell_id=record.cell_id,
                    is_anomaly=is_anomaly,
                    anomaly_probability=anomaly_prob,
                    model_version="v1.0.0-heuristic",
                    model_type="Rule-Based",
                    run_id="run-oran-fallback",
                    timestamp=datetime.now(timezone.utc).isoformat()
                )
            )
        return BatchPredictionResponse(
            predictions=response_preds,
            model_version="v1.0.0-heuristic",
            run_id="run-oran-fallback"
        )

    df = metrics_to_dataframe(records)

    try:
        predictions, probabilities = model_manager.predict_df(df, update_state=True)
        response_preds = []
        for i, record in enumerate(records):
            is_anomaly = bool(predictions[i])
            if probabilities.ndim == 2 and probabilities.shape[1] >= 2:
                anomaly_prob = float(probabilities[i][1])
            else:
                anomaly_prob = float(probabilities[i]) if is_anomaly else 0.0

            response_preds.append(
                PredictionResponse(
                    cell_id=record.cell_id,
                    is_anomaly=is_anomaly,
                    anomaly_probability=anomaly_prob,
                    model_version=model_manager.model_version or "v1.0.0-heuristic",
                    model_type=model_manager.model_type or "XGBoost",
                    run_id=model_manager.run_id or "run-oran-fallback",
                    timestamp=datetime.now(timezone.utc).isoformat()
                )
            )

        return BatchPredictionResponse(
            predictions=response_preds,
            model_version=model_manager.model_version or "v1.0.0-heuristic",
            run_id=model_manager.run_id or "run-oran-fallback"
        )
    except Exception as e:
        logger.error(f"Batch prediction failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))
