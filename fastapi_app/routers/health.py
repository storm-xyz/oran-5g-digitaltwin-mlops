"""
Health check and system metrics endpoints.
"""

import logging
import socket
import psutil
import requests
from datetime import datetime, timezone
from fastapi import APIRouter
from fastapi.responses import PlainTextResponse
from starlette.concurrency import run_in_threadpool
from schemas import HealthResponse, SystemMetricsResponse
from core.config import INFLUXDB_URL, KAFKA_BROKER, MLFLOW_TRACKING_URI
from core.prom_metrics import render_prometheus_metrics
from core.state import model_manager, startup_time, request_latencies, recent_verdicts, state_lock
from core.websocket_manager import ws_manager

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Health & System"])


def _probe_services() -> dict:
    """Performs fast non-blocking connectivity probes for MLflow, InfluxDB, and Kafka."""
    mlflow_ok = model_manager.is_loaded
    if not mlflow_ok:
        try:
            r = requests.get(f"{MLFLOW_TRACKING_URI}/health", timeout=1.5)
            mlflow_ok = r.status_code == 200
        except Exception:
            mlflow_ok = False

    influx_ok = False
    try:
        r = requests.get(f"{INFLUXDB_URL}/health", timeout=1.5)
        influx_ok = r.status_code == 200
    except Exception:
        influx_ok = False

    kafka_ok = False
    try:
        broker = KAFKA_BROKER.split(",")[0].strip()
        host, port_str = broker.rsplit(":", 1)
        with socket.create_connection((host, int(port_str)), timeout=1.5):
            kafka_ok = True
    except Exception:
        kafka_ok = False

    return {
        "fastapi": "healthy",
        "mlflow": "healthy" if (mlflow_ok and model_manager.is_loaded) else ("reachable" if mlflow_ok else "degraded"),
        "kafka": "healthy" if kafka_ok else "degraded",
        "influxdb": "healthy" if influx_ok else "degraded",
    }


@router.get('/health', response_model=HealthResponse)
async def health():
    """Standard container and service liveness/readiness probe."""
    uptime_seconds = (datetime.now(timezone.utc) - startup_time).total_seconds()
    return HealthResponse(
        status="ok",
        model_loaded=model_manager.is_loaded,
        model_version=model_manager.model_version or "v1.0.0-heuristic",
        run_id=model_manager.run_id or "run-oran-fallback",
        uptime_seconds=uptime_seconds
    )


@router.get('/api/health')
async def api_health():
    """Health endpoint with /api prefix used by UI dashboards."""
    uptime_seconds = (datetime.now(timezone.utc) - startup_time).total_seconds()
    services = await run_in_threadpool(_probe_services)
    return {
        "status": "ok",
        "model_loaded": model_manager.is_loaded,
        "model_version": model_manager.model_version or "v1.0.0-heuristic",
        "model_type": model_manager.model_type or "Rule-Based",
        "run_id": model_manager.run_id or "run-oran-fallback",
        "uptime_seconds": uptime_seconds,
        "services": services,
    }


@router.get('/api/system/metrics')
async def api_system_metrics():
    """Returns system resource utilization metrics for monitoring dashboards."""
    try:
        cpu = psutil.cpu_percent(interval=None)
        mem = psutil.virtual_memory()
        uptime = (datetime.now(timezone.utc) - startup_time).total_seconds()

        with state_lock:
            recent_latencies = list(request_latencies[-100:])
            verdicts = list(recent_verdicts)
        avg_latency = sum(recent_latencies) / len(recent_latencies) if recent_latencies else 0.0

        return {
            "cpu_percent": round(cpu, 1),
            "memory_percent": round(mem.percent, 1),
            "memory_used_mb": round(mem.used / (1024 * 1024), 1),
            "memory_total_mb": round(mem.total / (1024 * 1024), 1),
            "api_latency_ms": round(avg_latency, 2),
            "uptime_seconds": round(uptime, 1),
            "active_connections": len(ws_manager.active_connections),
            # Measured over the last predictions; null until the first one.
            "anomaly_rate_pct": round(100.0 * sum(verdicts) / len(verdicts), 1) if verdicts else None,
            "predictions_in_window": len(verdicts),
        }
    except Exception as e:
        logger.error(f"System metrics collection failed: {e}")
        return {
            "cpu_percent": None, "memory_percent": None,
            "memory_used_mb": None, "memory_total_mb": None,
            "api_latency_ms": None, "uptime_seconds": None,
            "active_connections": None,
            "anomaly_rate_pct": None, "predictions_in_window": 0,
        }


@router.get('/metrics', include_in_schema=False)
async def prometheus_metrics():
    """Prometheus text-format scrape endpoint (internal monitoring only)."""
    uptime_seconds = (datetime.now(timezone.utc) - startup_time).total_seconds()
    body = render_prometheus_metrics(
        model_loaded=model_manager.is_loaded,
        model_version=str(model_manager.model_version or "none"),
        model_type=str(model_manager.model_type or "Rule-Based"),
        ws_connections=len(ws_manager.active_connections),
        uptime_seconds=uptime_seconds,
    )
    return PlainTextResponse(content=body, media_type="text/plain; version=0.0.4; charset=utf-8")


@router.get('/')
async def root():
    """Root info endpoint."""
    return {
        "message": "Welcome to O-RAN 5G Anomaly Detection API v2.5 (Modular Architecture)",
        "features": [
            "AutoML (XGBoost + LightGBM + CatBoost)",
            "SHAP Root Cause Analysis",
            "Closed-Loop Decision Simulation (no RAN attached)",
            "Chaos Anomaly Injection Simulator",
            "AI Telecom Copilot Bilingual Insights",
            "Schematic Live Cell Topology",
            "Executive Incident Report Generation",
            "Hourly Next-Reading Forecast per Cell",
            "Prometheus /metrics & Grafana Alerting"
        ],
        "docs_url": "/docs"
    }
