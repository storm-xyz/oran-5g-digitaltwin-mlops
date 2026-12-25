"""
Closed-loop remediation and chaos injection service for O-RAN Near-RT RIC.
"""

import time
import uuid
import logging
from datetime import datetime, timezone
from typing import Dict, Any, Optional
from starlette.concurrency import run_in_threadpool

from schemas import (
    ChaosInjectionRequest, ChaosInjectionResponse,
    RemediationRequest, RemediationResponse, CellMetricsInput
)
from rca_engine import CHAOS_PRESETS, FAILURE_MODES, classify_telecom_anomaly
from core.state import (
    latest_metrics_store, anomaly_history, recent_remediations,
    recent_chaos_events, forecaster, state_lock, store_reading
)
from core.websocket_manager import ws_manager
from services.alert_notifier import notify_alert
from services.inference_service import run_prediction

logger = logging.getLogger(__name__)


async def execute_chaos_injection(request: ChaosInjectionRequest) -> ChaosInjectionResponse:
    """
    Injects a live simulated telecom anomaly scenario for interactive demonstration.
    Updates telemetry, evaluates ML inference, runs RCA, and broadcasts via WebSocket.
    """
    cell_id = request.cell_id or "POUT02_e11_b"
    gnb_id = request.gnb_id or "POUT02"

    # Find preset or custom overrides
    preset = next((p for p in CHAOS_PRESETS if p["id"] == request.scenario_id), None)
    overrides = dict(preset["overrides"]) if preset else {}
    if request.custom_overrides:
        overrides.update(request.custom_overrides)

    # Base nominal values
    base_metrics = {
        "cell_id": cell_id,
        "gnb_id": gnb_id,
        "prb_util_dl": 45.0,
        "prb_util_ul": 25.0,
        "cqi_avg": 12.0,
        "rsrp_avg": -85.0,
        "rsrq_avg": -9.0,
        "sinr_avg": 18.0,
        "connected_ues": 120,
        "dl_throughput_mbps": 48.0,
        "ul_throughput_mbps": 6.5,
        "latency_ms": 12.0,
        "packet_loss_rate": 0.0,
        "handover_success_rate": 99.5,
        "kpi_rrc_sr": 99.8,
        "kpi_dcr": 0.0,
        "kpi_erab_sr": 99.8,
        "cell_availability": 100.0,
        "csfb_sr": 100.0
    }
    base_metrics.update(overrides)

    input_schema = CellMetricsInput(**base_metrics)

    # Run ML prediction off the event loop
    prediction = await run_in_threadpool(run_prediction, input_schema)

    # RCA failure mode classification
    shap_contribs = prediction.root_cause.contributions if prediction.root_cause else []
    shap_dicts = [c.model_dump() for c in shap_contribs] if shap_contribs else []
    rca_result = classify_telecom_anomaly(base_metrics, shap_dicts)

    # Update telemetry state and forecaster
    with state_lock:
        store_reading(cell_id, base_metrics)
    forecaster.add_metrics(base_metrics)

    # Broadcast through WebSocket
    ws_payload = prediction.model_dump()
    ws_payload["rca_info"] = rca_result
    ws_payload["scenario_injected"] = request.scenario_id
    with state_lock:
        anomaly_history.insert(0, ws_payload)
        if len(anomaly_history) > 100:
            anomaly_history.pop()

    await ws_manager.broadcast(ws_payload)

    # Record event
    event_entry = {
        "event_id": f"chaos_{int(time.time())}_{uuid.uuid4().hex[:6]}",
        "scenario_id": request.scenario_id,
        "cell_id": cell_id,
        "metrics": base_metrics,
        "rca": rca_result,
        "timestamp": datetime.now(timezone.utc).isoformat()
    }
    recent_chaos_events.insert(0, event_entry)
    if len(recent_chaos_events) > 50:
        recent_chaos_events.pop()

    notify_alert(
        key=f"chaos:{request.scenario_id}:{cell_id}",
        text=(
            f"🚨 O-RAN Critical Fault Detected\n"
            f"• Cell: {cell_id} ({rca_result.get('severity', 'HIGH')})\n"
            f"• Diagnosis: {rca_result.get('title_en', request.scenario_id)}\n"
            f"• ML Confidence: {prediction.anomaly_probability:.1%} (v{prediction.model_version})\n"
            f"• Recommended RIC Policy: {rca_result.get('mitigation_action', {}).get('title_en', 'Closed-Loop xApp')}"
        ),
        metadata={"cell_id": cell_id, "scenario_id": request.scenario_id},
        cooldown_sec=10,
    )

    return ChaosInjectionResponse(
        status="injected_and_broadcast",
        scenario_id=request.scenario_id,
        cell_id=cell_id,
        injected_metrics=base_metrics,
        prediction_result=prediction.model_dump(),
        rca_analysis=rca_result,
        timestamp=datetime.now(timezone.utc).isoformat()
    )


async def execute_ric_remediation_action(request: RemediationRequest) -> RemediationResponse:
    """
    Simulates an automated O-RAN Near-RT RIC closed-loop self-healing action.
    Applies remediation parameters, recovers cell telemetry, and broadcasts resolution.
    """
    cell_id = request.cell_id
    failure_mode = FAILURE_MODES.get(request.failure_mode_id, FAILURE_MODES["congestion"])
    action_info = failure_mode["mitigation_action"]
    with state_lock:
        known_gnb = latest_metrics_store.get(cell_id, {}).get("gnb_id")
    if not known_gnb:
        known_gnb = "unknown"

    # Generate recovered nominal metrics
    recovered_metrics = {
        "cell_id": cell_id,
        "gnb_id": known_gnb,
        "prb_util_dl": 42.5,
        "prb_util_ul": 22.0,
        "cqi_avg": 13.0,
        "rsrp_avg": -82.0,
        "rsrq_avg": -8.0,
        "sinr_avg": 19.5,
        "connected_ues": 95,
        "dl_throughput_mbps": 54.0,
        "ul_throughput_mbps": 7.5,
        "latency_ms": 9.5,
        "packet_loss_rate": 0.0,
        "handover_success_rate": 99.9,
        "kpi_rrc_sr": 99.9,
        "kpi_dcr": 0.0,
        "kpi_erab_sr": 99.9,
        "cell_availability": 100.0,
        "csfb_sr": 100.0
    }

    with state_lock:
        store_reading(cell_id, recovered_metrics)
    forecaster.add_metrics(recovered_metrics)

    # Run clean prediction
    input_schema = CellMetricsInput(**recovered_metrics)
    clean_prediction = await run_in_threadpool(run_prediction, input_schema)

    # Broadcast recovery via WebSocket
    recovery_event = clean_prediction.model_dump()
    recovery_event["remediation_applied"] = True
    recovery_event["xapp_executed"] = action_info["xapp"]
    recovery_event["message"] = f"Simulated RIC action: {action_info['title_en']}"
    await ws_manager.broadcast(recovery_event)

    remediation_id = f"ric_act_{int(time.time())}_{uuid.uuid4().hex[:6]}"
    record = {
        "remediation_id": remediation_id,
        "cell_id": cell_id,
        "xapp_executed": action_info["xapp"],
        "action_type": action_info["action_type"],
        "applied_parameters": request.parameters or action_info["parameters"],
        "recovered_metrics": recovered_metrics,
        "message_en": f"Simulated: {action_info['title_en']} on cell {cell_id}. No RAN was changed; recovered KPIs are simulated values.",
        "message_ar": f"محاكاة: {action_info['title_ar']} على الخلية {cell_id}. لم يتغير أي شيء في شبكة حقيقية، وقيم التعافي مُحاكاة.",
        "timestamp": datetime.now(timezone.utc).isoformat()
    }
    with state_lock:
        recent_remediations.insert(0, record)
        if len(recent_remediations) > 50:
            recent_remediations.pop()

    notify_alert(
        key=f"remediate:{cell_id}:{request.failure_mode_id}",
        text=(
            f"🛠️ O-RAN Near-RT RIC Self-Healing Executed\n"
            f"• Cell: {cell_id}\n"
            f"• xApp: {action_info['xapp']}\n"
            f"• Action: {action_info['title_en']}\n"
            f"• Status: Cell KPIs restored to nominal"
        ),
        metadata={"cell_id": cell_id, "xapp": action_info["xapp"]},
        cooldown_sec=10,
    )

    return RemediationResponse(
        status="remediated_successfully",
        cell_id=cell_id,
        remediation_id=remediation_id,
        xapp_executed=action_info["xapp"],
        action_type=action_info["action_type"],
        applied_parameters=record["applied_parameters"],
        recovered_metrics=recovered_metrics,
        message_en=record["message_en"],
        message_ar=record["message_ar"],
        timestamp=record["timestamp"]
    )
