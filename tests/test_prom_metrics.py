"""Unit test for zero-dependency Prometheus exposition collector."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "fastapi_app"))

from core import prom_metrics  # noqa: E402


def test_prometheus_render_contains_expected_metrics():
    prom_metrics.record_http_request("GET", "/health", 200, 0.012)
    prom_metrics.record_http_request("POST", "/predict", 200, 0.025)
    prom_metrics.record_prediction(is_anomaly=True, latency_sec=0.025)
    prom_metrics.record_prediction(is_anomaly=False, latency_sec=0.010)
    # /metrics itself must be excluded from request counters
    prom_metrics.record_http_request("GET", "/metrics", 200, 0.001)

    text = prom_metrics.render_prometheus_metrics(
        model_loaded=True,
        model_version="22",
        model_type="CatBoost",
        ws_connections=3,
        uptime_seconds=120.5,
    )
    assert 'oran_http_requests_total{method="GET",path="/health",status="200"}' in text
    assert 'path="/metrics"' not in text
    assert 'oran_predictions_total{outcome="anomaly"}' in text
    assert 'oran_predictions_total{outcome="normal"}' in text
    assert "oran_prediction_latency_seconds_count" in text
    assert "oran_model_loaded 1" in text
    assert 'oran_model_info{version="22",model_type="CatBoost"} 1' in text
    assert "oran_ws_active_connections 3" in text
    assert "oran_uptime_seconds 120.50" in text


if __name__ == "__main__":
    test_prometheus_render_contains_expected_metrics()
    print("ok  test_prometheus_render_contains_expected_metrics")
