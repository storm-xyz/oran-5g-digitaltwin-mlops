"""
Prediction and cell telemetry endpoints.
"""

import time
import logging
from typing import List, Dict, Any
from fastapi import APIRouter, Depends
from starlette.concurrency import run_in_threadpool

from schemas import (
    CellMetricsInput, PredictionResponse,
    BatchPredictionRequest, BatchPredictionResponse
)
from core.security import require_api_key
from core.state import (
    latest_metrics_store, latest_metrics_global,
    anomaly_history, request_latencies, recent_verdicts, forecaster, state_lock, store_reading
)
from core.websocket_manager import ws_manager
from rca_engine import classify_telecom_anomaly
from services.inference_service import run_prediction, run_batch_prediction

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Inference & Telemetry"])


@router.post('/predict', response_model=PredictionResponse, dependencies=[Depends(require_api_key)])
async def predict(metrics: CellMetricsInput):
    """Predicts whether a single cell telemetry record indicates an anomaly."""
    t0 = time.time()
    result = await run_in_threadpool(run_prediction, metrics)

    # Track API latency
    latency_ms = (time.time() - t0) * 1000
    cell_data = metrics.model_dump()
    cell_id = cell_data.get("cell_id", "unknown")

    with state_lock:
        request_latencies.append(latency_ms)
        if len(request_latencies) > 1000:
            request_latencies.pop(0)
        store_reading(cell_id, cell_data)
        recent_verdicts.append(bool(result.is_anomaly))

    # Feed into forecaster
    forecaster.add_metrics(cell_data)

    # Broadcast anomalies with RCA info so Closed-Loop RIC updates live
    if result.is_anomaly:
        entry = result.model_dump()
        shap_contribs = result.root_cause.contributions if result.root_cause else []
        shap_dicts = [c.model_dump() for c in shap_contribs] if shap_contribs else []
        entry["rca_info"] = classify_telecom_anomaly(cell_data, shap_dicts)
        with state_lock:
            anomaly_history.insert(0, entry)
            if len(anomaly_history) > 100:
                anomaly_history.pop()
        await ws_manager.broadcast(entry)

    return result


@router.post('/predict/batch', response_model=BatchPredictionResponse, dependencies=[Depends(require_api_key)])
async def predict_batch(request: BatchPredictionRequest):
    """Batch prediction for multi-cell telemetry records."""
    return await run_in_threadpool(run_batch_prediction, request.records)


@router.get('/api/anomalies')
async def api_anomalies():
    """Returns the recent anomaly history (last 100 events)."""
    return anomaly_history


@router.get('/api/metrics/latest')
async def api_metrics_latest():
    """Returns the latest known cell metrics."""
    if latest_metrics_global:
        return latest_metrics_global
    if latest_metrics_store:
        last_cell = list(latest_metrics_store.values())[-1]
        return last_cell
    # Default nominal fallback metrics
    return {
        "cell_id": "N/A",
        "gnb_id": "gnb_oran_01",
        "prb_util_dl": 0.0, "prb_util_ul": 0.0,
        "cqi_avg": 0.0, "rsrp_avg": -85.0, "rsrq_avg": -9.0,
        "sinr_avg": 0.0, "connected_ues": 0,
        "dl_throughput_mbps": 0.0, "ul_throughput_mbps": 0.0,
        "latency_ms": 0.0, "packet_loss_rate": 0.0,
        "handover_success_rate": 0.0,
        "kpi_rrc_sr": 0.0, "kpi_dcr": 0.0, "kpi_erab_sr": 0.0,
        "cell_availability": 0.0,
    }


@router.get('/api/metrics/cells')
async def api_metrics_cells():
    """Returns the latest metrics for each individual cell."""
    return latest_metrics_store
