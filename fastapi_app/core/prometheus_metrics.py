"""
Zero-dependency Prometheus text-format (0.0.4) exporter for O-RAN 5G FastAPI.

Exposes:
- Standard HTTP request counters and latency histograms (`http_requests_total`,
  `http_request_duration_seconds_*`) via Starlette middleware.
- Domain-specific MLOps gauges & counters (`oran_predictions_total`,
  `oran_alerts_dispatched_total`, `oran_model_loaded`, `oran_model_info`,
  `oran_drift_share`, `process_resident_memory_bytes`, `process_cpu_percent`).

Kept `include_in_schema=False` so OpenAPI JSON crawlers (`evaluation/routes_audit.py`)
do not attempt `json.loads()` on Prometheus text exposition output.
"""

import os
import threading
import time
from collections import defaultdict
from typing import Dict, Tuple

import psutil
from fastapi import FastAPI, Request, Response

from core.state import model_manager

_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0)
_LOCK = threading.Lock()

_REQ_TOTAL: Dict[Tuple[str, str, str], int] = defaultdict(int)
_DUR_BUCKET: Dict[Tuple[str, float], int] = defaultdict(int)
_DUR_INF: Dict[str, int] = defaultdict(int)
_DUR_SUM: Dict[str, float] = defaultdict(float)
_DUR_COUNT: Dict[str, int] = defaultdict(int)

_PRED_TOTAL: Dict[str, int] = {"normal": 0, "anomaly": 0}
_ALERTS_TOTAL: int = 0
_PROC = psutil.Process(os.getpid())


def record_prediction(is_anomaly: bool, count: int = 1) -> None:
    key = "anomaly" if is_anomaly else "normal"
    with _LOCK:
        _PRED_TOTAL[key] = _PRED_TOTAL.get(key, 0) + count


def record_alert_dispatched() -> None:
    global _ALERTS_TOTAL
    with _LOCK:
        _ALERTS_TOTAL += 1


def _esc(val: str) -> str:
    return str(val).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _route_template(request: Request) -> str:
    route = request.scope.get("route")
    path = getattr(route, "path", None)
    if path:
        return path
    raw = request.url.path
    # Collapse unmatched 404 paths to avoid unbounded label cardinality
    return raw if raw in ("/metrics", "/health") else "unmatched"


def render_prometheus_text() -> str:
    lines = []
    with _LOCK:
        req_snapshot = dict(_REQ_TOTAL)
        bkt_snapshot = dict(_DUR_BUCKET)
        inf_snapshot = dict(_DUR_INF)
        sum_snapshot = dict(_DUR_SUM)
        cnt_snapshot = dict(_DUR_COUNT)
        pred_snapshot = dict(_PRED_TOTAL)
        alerts_total = _ALERTS_TOTAL

    lines.append("# HELP http_requests_total Total HTTP requests handled by FastAPI.")
    lines.append("# TYPE http_requests_total counter")
    for (method, handler, status), val in sorted(req_snapshot.items()):
        lines.append(
            f'http_requests_total{{method="{_esc(method)}",handler="{_esc(handler)}",status="{_esc(status)}"}} {val}'
        )

    lines.append("# HELP http_request_duration_seconds HTTP request latency in seconds.")
    lines.append("# TYPE http_request_duration_seconds histogram")
    for handler in sorted(cnt_snapshot.keys()):
        h = _esc(handler)
        for b in _BUCKETS:
            c = bkt_snapshot.get((handler, b), 0)
            lines.append(f'http_request_duration_seconds_bucket{{handler="{h}",le="{b}"}} {c}')
        lines.append(f'http_request_duration_seconds_bucket{{handler="{h}",le="+Inf"}} {inf_snapshot.get(handler, 0)}')
        lines.append(f'http_request_duration_seconds_sum{{handler="{h}"}} {sum_snapshot.get(handler, 0.0):.6f}')
        lines.append(f'http_request_duration_seconds_count{{handler="{h}"}} {cnt_snapshot.get(handler, 0)}')

    lines.append("# HELP oran_predictions_total Total cell KPI predictions classified as normal or anomaly.")
    lines.append("# TYPE oran_predictions_total counter")
    for outcome in ("normal", "anomaly"):
        lines.append(f'oran_predictions_total{{outcome="{outcome}"}} {pred_snapshot.get(outcome, 0)}')

    lines.append("# HELP oran_alerts_dispatched_total Outbound alerts scheduled/sent via Telegram or Webhook.")
    lines.append("# TYPE oran_alerts_dispatched_total counter")
    lines.append(f"oran_alerts_dispatched_total {alerts_total}")

    is_loaded = 1 if model_manager.is_loaded else 0
    m_ver = _esc(model_manager.model_version or "v1.0.0-heuristic")
    m_type = _esc(model_manager.model_type or "Rule-Based")
    lines.append("# HELP oran_model_loaded 1 if an MLflow @champion model is loaded, 0 if serving fallback rules.")
    lines.append("# TYPE oran_model_loaded gauge")
    lines.append(f"oran_model_loaded {is_loaded}")
    lines.append("# HELP oran_model_info Active serving model version and algorithm label.")
    lines.append("# TYPE oran_model_info gauge")
    lines.append(f'oran_model_info{{model_version="{m_ver}",model_type="{m_type}"}} 1')

    drift = model_manager.get_drift_status() or {}
    drift_share = drift.get("drift_share")
    if isinstance(drift_share, (int, float)):
        lines.append("# HELP oran_drift_share Latest Evidently drifted feature share (0.0 to 1.0).")
        lines.append("# TYPE oran_drift_share gauge")
        lines.append(f"oran_drift_share {float(drift_share):.6f}")

    try:
        rss = _PROC.memory_info().rss
        cpu = _PROC.cpu_percent(interval=None)
        lines.append("# HELP process_resident_memory_bytes Resident memory size in bytes.")
        lines.append("# TYPE process_resident_memory_bytes gauge")
        lines.append(f"process_resident_memory_bytes {rss}")
        lines.append("# HELP process_cpu_percent Process CPU utilization percentage.")
        lines.append("# TYPE process_cpu_percent gauge")
        lines.append(f"process_cpu_percent {cpu:.2f}")
    except Exception:
        pass

    return "\n".join(lines) + "\n"


def setup_prometheus_metrics(app: FastAPI) -> None:
    @app.middleware("http")
    async def _prometheus_http_middleware(request: Request, call_next):
        start = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            return response
        finally:
            elapsed = max(0.0, time.perf_counter() - start)
            handler = _route_template(request)
            status_group = f"{status_code // 100}xx"
            with _LOCK:
                _REQ_TOTAL[(request.method, handler, status_group)] += 1
                _DUR_COUNT[handler] += 1
                _DUR_SUM[handler] += elapsed
                _DUR_INF[handler] += 1
                for b in _BUCKETS:
                    if elapsed <= b:
                        _DUR_BUCKET[(handler, b)] += 1

    @app.get("/metrics", include_in_schema=False)
    async def prometheus_metrics_endpoint() -> Response:
        return Response(
            content=render_prometheus_text(),
            media_type="text/plain; version=0.0.4; charset=utf-8",
        )
