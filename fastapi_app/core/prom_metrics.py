"""
Zero-dependency Prometheus text-format metrics collector (version 0.0.4).

Avoids adding extra runtime dependencies while exposing real request,
prediction, latency, model, WebSocket, and process resource metrics at /metrics.
"""

import os
import threading
import time
from typing import Dict, Tuple

import psutil

_lock = threading.Lock()
_process = psutil.Process(os.getpid())

_http_requests: Dict[Tuple[str, str, str], int] = {}
_http_duration_sum: Dict[Tuple[str, str], float] = {}
_http_duration_count: Dict[Tuple[str, str], int] = {}

_predictions_total: Dict[str, int] = {"anomaly": 0, "normal": 0}
_prediction_latency_sum: float = 0.0
_prediction_latency_count: int = 0

_oran5g_predictions_total: Dict[Tuple[str, str], int] = {}
_oran5g_stream_ingested: Dict[str, int] = {}
_oran5g_security_actions: Dict[Tuple[str, str], int] = {}
_oran5g_last_attack_prob: float = -1.0
_oran5g_drift_share: float = -1.0
_oran5g_live_error_rate: float = -1.0
_oran5g_live_macro_f1: float = -1.0
_oran5g_error_trigger_fired: int = 0


def _esc(value: object) -> str:
    return str(value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def record_http_request(method: str, path: str, status_code: int, duration_sec: float) -> None:
    if path == "/metrics":
        return
    m = method.upper()
    s = str(status_code)
    with _lock:
        key = (m, path, s)
        _http_requests[key] = _http_requests.get(key, 0) + 1
        dkey = (m, path)
        _http_duration_sum[dkey] = _http_duration_sum.get(dkey, 0.0) + max(0.0, duration_sec)
        _http_duration_count[dkey] = _http_duration_count.get(dkey, 0) + 1


def record_prediction(is_anomaly: bool, latency_sec: float) -> None:
    global _prediction_latency_sum, _prediction_latency_count
    outcome = "anomaly" if is_anomaly else "normal"
    with _lock:
        _predictions_total[outcome] = _predictions_total.get(outcome, 0) + 1
        _prediction_latency_sum += max(0.0, latency_sec)
        _prediction_latency_count += 1


def record_oran5g_prediction(verdict: str, category: str, attack_prob: float) -> None:
    global _oran5g_last_attack_prob
    with _lock:
        k = (str(verdict), str(category))
        _oran5g_predictions_total[k] = _oran5g_predictions_total.get(k, 0) + 1
        _oran5g_last_attack_prob = float(attack_prob)


def record_oran5g_stream_ingest(source: str) -> None:
    with _lock:
        s = str(source)
        _oran5g_stream_ingested[s] = _oran5g_stream_ingested.get(s, 0) + 1


def record_oran5g_drift(drift_share: float) -> None:
    global _oran5g_drift_share
    with _lock:
        _oran5g_drift_share = float(drift_share)


def record_oran5g_error_monitor(error_rate: float, macro_f1: float, trigger_fired: bool) -> None:
    global _oran5g_live_error_rate, _oran5g_live_macro_f1, _oran5g_error_trigger_fired
    with _lock:
        _oran5g_live_error_rate = float(error_rate)
        _oran5g_live_macro_f1 = float(macro_f1)
        _oran5g_error_trigger_fired = 1 if trigger_fired else 0


def record_oran5g_security_action(attack_type: str, status: str) -> None:
    with _lock:
        k = (str(attack_type), str(status))
        _oran5g_security_actions[k] = _oran5g_security_actions.get(k, 0) + 1


def render_prometheus_metrics(
    model_loaded: bool,
    model_version: str,
    model_type: str,
    ws_connections: int,
    uptime_seconds: float,
) -> str:
    lines = []

    with _lock:
        http_req = dict(_http_requests)
        http_sum = dict(_http_duration_sum)
        http_cnt = dict(_http_duration_count)
        preds = dict(_predictions_total)
        pred_sum = _prediction_latency_sum
        pred_cnt = _prediction_latency_count
        o5g_preds = dict(_oran5g_predictions_total)
        o5g_ing = dict(_oran5g_stream_ingested)
        o5g_acts = dict(_oran5g_security_actions)
        o5g_prob = _oran5g_last_attack_prob
        o5g_drift = _oran5g_drift_share
        o5g_err = _oran5g_live_error_rate
        o5g_f1 = _oran5g_live_macro_f1
        o5g_trig = _oran5g_error_trigger_fired

    lines.append("# HELP oran_http_requests_total Total HTTP requests handled by FastAPI.")
    lines.append("# TYPE oran_http_requests_total counter")
    for (m, p, s), val in sorted(http_req.items()):
        lines.append(f'oran_http_requests_total{{method="{_esc(m)}",path="{_esc(p)}",status="{_esc(s)}"}} {val}')

    lines.append("# HELP oran_http_request_duration_seconds Total HTTP request latency.")
    lines.append("# TYPE oran_http_request_duration_seconds summary")
    for (m, p), val in sorted(http_sum.items()):
        cnt = http_cnt.get((m, p), 0)
        lines.append(f'oran_http_request_duration_seconds_sum{{method="{_esc(m)}",path="{_esc(p)}"}} {val:.6f}')
        lines.append(f'oran_http_request_duration_seconds_count{{method="{_esc(m)}",path="{_esc(p)}"}} {cnt}')

    lines.append("# HELP oran_predictions_total Total single-cell predictions served.")
    lines.append("# TYPE oran_predictions_total counter")
    for outcome, val in sorted(preds.items()):
        lines.append(f'oran_predictions_total{{outcome="{_esc(outcome)}"}} {val}')

    lines.append("# HELP oran_prediction_latency_seconds Total /predict latency.")
    lines.append("# TYPE oran_prediction_latency_seconds summary")
    lines.append(f"oran_prediction_latency_seconds_sum {pred_sum:.6f}")
    lines.append(f"oran_prediction_latency_seconds_count {pred_cnt}")

    lines.append("# HELP oran_model_loaded Whether an MLflow model is loaded (1=yes, 0=fallback).")
    lines.append("# TYPE oran_model_loaded gauge")
    lines.append(f"oran_model_loaded {1 if model_loaded else 0}")

    lines.append("# HELP oran_model_info Currently loaded model metadata.")
    lines.append("# TYPE oran_model_info gauge")
    lines.append(
        f'oran_model_info{{version="{_esc(model_version)}",model_type="{_esc(model_type)}"}} 1'
    )

    lines.append("# HELP oran_ws_active_connections Active WebSocket clients.")
    lines.append("# TYPE oran_ws_active_connections gauge")
    lines.append(f"oran_ws_active_connections {int(ws_connections)}")

    lines.append("# HELP oran_5g_predictions_total Total real 5G O-RAN flow predictions served.")
    lines.append("# TYPE oran_5g_predictions_total counter")
    for (verdict, cat), val in sorted(o5g_preds.items()):
        lines.append(f'oran_5g_predictions_total{{verdict="{_esc(verdict)}",category="{_esc(cat)}"}} {val}')

    lines.append("# HELP oran_5g_stream_ingested_total Total 5G flow records ingested from Kafka/API stream.")
    lines.append("# TYPE oran_5g_stream_ingested_total counter")
    for src, val in sorted(o5g_ing.items()):
        lines.append(f'oran_5g_stream_ingested_total{{source="{_esc(src)}"}} {val}')

    lines.append("# HELP oran_5g_security_actions_total Total simulated 5G Security xApp actions.")
    lines.append("# TYPE oran_5g_security_actions_total counter")
    for (atype, st), val in sorted(o5g_acts.items()):
        lines.append(f'oran_5g_security_actions_total{{attack_type="{_esc(atype)}",status="{_esc(st)}"}} {val}')

    if o5g_prob >= 0.0:
        lines.append("# HELP oran_5g_last_attack_probability Latest 5G ensemble attack probability.")
        lines.append("# TYPE oran_5g_last_attack_probability gauge")
        lines.append(f"oran_5g_last_attack_probability {o5g_prob:.4f}")

    if o5g_drift >= 0.0:
        lines.append("# HELP oran_5g_drift_share Latest measured 5G PSI/KS drifted feature share.")
        lines.append("# TYPE oran_5g_drift_share gauge")
        lines.append(f"oran_5g_drift_share {o5g_drift:.4f}")

    if o5g_err >= 0.0:
        lines.append("# HELP oran_5g_live_error_rate Latest rolling live 5G binary error rate on labeled stream flows.")
        lines.append("# TYPE oran_5g_live_error_rate gauge")
        lines.append(f"oran_5g_live_error_rate {o5g_err:.4f}")
        lines.append("# HELP oran_5g_live_macro_f1 Latest rolling live 5G binary Macro F1 on labeled stream flows.")
        lines.append("# TYPE oran_5g_live_macro_f1 gauge")
        lines.append(f"oran_5g_live_macro_f1 {o5g_f1:.4f}")
        lines.append("# HELP oran_5g_error_trigger_fired Whether 5G error-trigger retraining condition fired (1=yes, 0=no).")
        lines.append("# TYPE oran_5g_error_trigger_fired gauge")
        lines.append(f"oran_5g_error_trigger_fired {o5g_trig}")

    lines.append("# HELP oran_uptime_seconds FastAPI process uptime in seconds.")
    lines.append("# TYPE oran_uptime_seconds gauge")
    lines.append(f"oran_uptime_seconds {uptime_seconds:.2f}")

    try:
        cpu = psutil.cpu_percent(interval=None)
        mem = psutil.virtual_memory()
        rss = _process.memory_info().rss
        lines.append("# HELP oran_system_cpu_percent Host/container CPU utilization percent.")
        lines.append("# TYPE oran_system_cpu_percent gauge")
        lines.append(f"oran_system_cpu_percent {cpu:.2f}")
        lines.append("# HELP oran_system_memory_percent System memory utilization percent.")
        lines.append("# TYPE oran_system_memory_percent gauge")
        lines.append(f"oran_system_memory_percent {mem.percent:.2f}")
        lines.append("# HELP oran_process_memory_rss_bytes FastAPI process RSS memory in bytes.")
        lines.append("# TYPE oran_process_memory_rss_bytes gauge")
        lines.append(f"oran_process_memory_rss_bytes {rss}")
    except Exception:
        pass

    return "\n".join(lines) + "\n"
