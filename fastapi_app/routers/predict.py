"""
Prediction and cell telemetry endpoints.
"""

import logging
from typing import Any, List

from fastapi import APIRouter, Body, Depends
from starlette.concurrency import run_in_threadpool

from core.security import require_engineer, require_service
from core.state import (
    anomaly_history, early_warning, latest_metrics_global, latest_metrics_store, recent_warnings
)
from schemas import (
    CellMetricsInput, PredictionResponse,
    BatchPredictionRequest, BatchPredictionResponse
)
from services.inference_service import run_batch_prediction
from services.telemetry_service import ingest, process_readings

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Inference & Telemetry"])


@router.post('/predict', response_model=PredictionResponse, dependencies=[Depends(require_engineer)])
async def predict(metrics: CellMetricsInput):
    """Predicts whether a single cell telemetry record indicates an anomaly."""
    return (await process_readings([metrics]))[0]


@router.post('/api/ingest', dependencies=[Depends(require_service)])
async def ingest_readings(records: List[Any] = Body(max_length=2000)):
    """Live readings from the data pipeline, many at a time. Bad records are reported, not fatal."""
    return await ingest(records)


@router.post('/predict/batch', response_model=BatchPredictionResponse, dependencies=[Depends(require_engineer)])
async def predict_batch(request: BatchPredictionRequest):
    """Scores many records without touching the live dashboard."""
    return await run_in_threadpool(run_batch_prediction, request.records)


@router.get('/api/early-warning')
async def api_early_warning():
    """Cells likely to be in fault 3 or 6 readings from now, with the measured live precision."""
    return {**early_warning.status(), "recent_warnings": recent_warnings}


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
