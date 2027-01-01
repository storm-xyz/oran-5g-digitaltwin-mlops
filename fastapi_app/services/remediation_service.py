"""
Closed-loop remediation and chaos injection service for O-RAN Near-RT RIC.
"""

import asyncio
import time
import uuid
import logging
from datetime import datetime, timezone
from fastapi import HTTPException
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from schemas import (
    ChaosInjectionRequest, ChaosInjectionResponse,
    RemediationRequest, RemediationResponse, CellMetricsInput
)
from rca_engine import CHAOS_PRESETS, FAILURE_MODES, classify_telecom_anomaly
from core.state import (
    latest_metrics_store, anomaly_history, recent_remediations,
    recent_chaos_events, forecaster, remember, state_lock, store_reading
)
from core.store import store
from core.websocket_manager import ws_manager
from services.escalation_policy import ESCALATED_PARAMETERS
from services.inference_service import run_prediction
from services.ran_control import (
    note_reading, problems, ran_attached, readings_around, send_command, summary
)

logger = logging.getLogger(__name__)

FEEDBACK_READINGS = 3
FEEDBACK_TIMEOUT_SEC = 12  # the dashboard gives up after 15 s


async def execute_chaos_injection(request: ChaosInjectionRequest, actor: str) -> ChaosInjectionResponse:
    """
    Injects a live simulated telecom anomaly scenario for interactive demonstration.
    Updates telemetry, evaluates ML inference, runs RCA, and broadcasts via WebSocket.
    """
    cell_id = request.cell_id or "POUT02_e11_b"
    gnb_id = request.gnb_id or "POUT02"

    # Find preset or custom overrides
    preset = next((p for p in CHAOS_PRESETS if p["id"] == request.scenario_id), None)
    if preset is None and not request.custom_overrides:
        raise HTTPException(status_code=422, detail=(
            f"Unknown scenario '{request.scenario_id}'. Use one of {[p['id'] for p in CHAOS_PRESETS]} or send custom_overrides."))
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
    base_metrics.update(cell_id=cell_id, gnb_id=gnb_id)
    try:
        input_schema = CellMetricsInput(**base_metrics)
    except ValidationError as e:
        raise HTTPException(status_code=422, detail="; ".join(
            f"{'.'.join(map(str, err['loc']))}: {err['msg']}" for err in e.errors())) from e
    base_metrics = input_schema.model_dump()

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
    note_reading(base_metrics, None)
    # The twin keeps the fault alive in the readings that follow, until the right action or its natural end.
    if preset:
        send_command("fault", cell_id, preset["id"], gnb_id)

    # Broadcast through WebSocket
    ws_payload = prediction.model_dump()
    ws_payload["rca_info"] = rca_result
    ws_payload["scenario_injected"] = request.scenario_id
    if prediction.is_anomaly:
        with state_lock:
            remember(anomaly_history, [ws_payload], 100)
        await run_in_threadpool(store.add_events, "incident", [ws_payload], actor)

    await ws_manager.broadcast(ws_payload)

    # Record event
    event_entry = {
        "event_id": f"chaos_{int(time.time())}_{uuid.uuid4().hex[:6]}",
        "scenario_id": request.scenario_id,
        "cell_id": cell_id,
        "metrics": base_metrics,
        "rca": rca_result,
        "actor": actor,
        "timestamp": datetime.now(timezone.utc).isoformat()
    }
    with state_lock:
        remember(recent_chaos_events, [event_entry], 50)
    await run_in_threadpool(store.add_events, "chaos", [event_entry], actor)

    return ChaosInjectionResponse(
        status="injected_and_broadcast",
        scenario_id=request.scenario_id,
        cell_id=cell_id,
        injected_metrics=base_metrics,
        prediction_result=prediction.model_dump(),
        rca_analysis=rca_result,
        timestamp=datetime.now(timezone.utc).isoformat()
    )


async def execute_ric_remediation_action(request: RemediationRequest, actor: str) -> RemediationResponse:
    """
    Sends the RIC action to the simulated RAN in the twin and measures its effect on
    the readings that follow. No real RAN is attached, but nothing is assumed either:
    a wrong or too weak action is reported as "not_recovered".
    """
    cell_id = request.cell_id
    failure_mode = FAILURE_MODES.get(request.failure_mode_id)
    if failure_mode is None:
        raise HTTPException(status_code=422, detail=(
            f"Unknown failure_mode_id '{request.failure_mode_id}'. Use one of {list(FAILURE_MODES)}."))
    action = failure_mode["mitigation_action"]
    undo = request.command.upper().startswith("ROLLBACK")
    parameters = {**action["parameters"], **(request.parameters or {})}
    escalated_keys = ESCALATED_PARAMETERS.get(request.failure_mode_id, {})
    for k, v in parameters.items():
        numeric = k in escalated_keys or isinstance(action["parameters"].get(k), (int, float))
        if numeric and not isinstance(action["parameters"].get(k), bool) and (
                isinstance(v, bool) or not isinstance(v, (int, float))):
            raise HTTPException(status_code=422, detail=f"Parameter '{k}' must be a number")
    with state_lock:
        latest = dict(latest_metrics_store.get(cell_id, {}))

    deadline = time.monotonic() + (FEEDBACK_TIMEOUT_SEC if ran_attached() else 0)
    command_id = send_command("reset" if undo else "action", cell_id, request.failure_mode_id,
                              latest.get("gnb_id"), parameters)
    before, after = readings_around(cell_id, command_id)
    first_deadline = min(deadline, time.monotonic() + 5.5) if (not undo and request.failure_mode_id in ESCALATED_PARAMETERS and ran_attached()) else deadline
    while len(after) < FEEDBACK_READINGS and time.monotonic() < first_deadline:
        await asyncio.sleep(0.25)
        now_before, after = readings_around(cell_id, command_id)
        before = now_before or before  # the ring buffer may have moved on

    kpis_before, kpis_after = summary(before[-FEEDBACK_READINGS:]), summary(after)
    left = problems(kpis_after) if after else problems(kpis_before)
    status = "no_feedback" if not after else "not_recovered" if left else "remediated_successfully"
    escalated = False
    attempts = 1
    attempt1_after = dict(kpis_after) if after else {}
    attempt1_status = status

    # Closed-loop stage-2 escalation: if the first policy did not clear the fault and
    # actuator headroom remains, escalate once and re-measure on subsequent readings.
    esc_override = None if undo else ESCALATED_PARAMETERS.get(request.failure_mode_id)
    if (
        status == "not_recovered"
        and esc_override
        and any(parameters.get(k, -1) < v for k, v in esc_override.items())
        and time.monotonic() < deadline - 0.5
    ):
        escalated = True
        attempts = 2
        parameters = {**parameters, **esc_override}
        command_id = send_command("action", cell_id, request.failure_mode_id,
                                  latest.get("gnb_id"), parameters)
        _, after2 = readings_around(cell_id, command_id)
        while len(after2) < FEEDBACK_READINGS and time.monotonic() < deadline:
            await asyncio.sleep(0.25)
            _, after2 = readings_around(cell_id, command_id)
        if after2:
            after = after2
            kpis_after = summary(after)
            left = problems(kpis_after)
            status = "not_recovered" if left else "remediated_successfully"
    title_en, title_ar = ("Return to the baseline policy", "الرجوع للإعدادات الأساسية") if undo else (action["title_en"], action["title_ar"])
    changes = ", ".join(f"{k} {kpis_before[k]:g} → {kpis_after[k]:g}" for k in ("sinr_avg", "prb_util_dl", "latency_ms", "rsrp_avg", "kpi_dcr")
                        if k in kpis_before and k in kpis_after and kpis_before[k] != kpis_after[k])
    esc_note_en = " after stage-2 escalation" if escalated else ""
    esc_note_ar = " بعد تصعيد المرحلة الثانية" if escalated else ""
    result_en = {"remediated_successfully": f"The cell recovered{esc_note_en}, measured over {len(after)} readings ({changes}).",
                 "not_recovered": f"The cell did NOT recover{esc_note_en} ({changes}). Still out of limits: {', '.join(left)}.",
                 "no_feedback": "No reading arrived from this cell afterwards, so the effect is unknown."}[status]
    result_ar = {"remediated_successfully": f"تعافت الخلية{esc_note_ar} حسب {len(after)} قراءات بعد الإجراء.",
                 "not_recovered": f"لم تتعافَ الخلية{esc_note_ar}. مؤشرات خارج الحدود: {', '.join(left)}.",
                 "no_feedback": "لم تصل قراءة من الخلية بعد الإجراء، فالأثر غير معروف."}[status]
    record = {
        "remediation_id": f"ric_act_{int(time.time())}_{uuid.uuid4().hex[:6]}",
        "status": status,
        "actor": actor,
        "cell_id": cell_id,
        "failure_mode_id": request.failure_mode_id,
        "xapp_executed": action["xapp"],
        "action_type": "Baseline rollback" if undo else action["action_type"],
        "applied_parameters": parameters,
        "recovered_metrics": after[-1] if after else latest,
        "outcome": {"before": kpis_before, "after": kpis_after, "readings_after": len(after),
                    "still_out_of_limits": left, "attempts": attempts, "escalated": escalated,
                    "attempt1_status": attempt1_status, "attempt1_after": attempt1_after},
        "message_en": f"Simulated RAN: {title_en} on cell {cell_id}. {result_en}",
        "message_ar": f"شبكة مُحاكاة: {title_ar} على الخلية {cell_id}. {result_ar}",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    with state_lock:
        remember(recent_remediations, [record], 50)
    await run_in_threadpool(store.add_events, "remediation", [record], actor, "remediation_id")

    if status == "remediated_successfully":
        # remediation_applied clears the incident banner, so it is sent only for a real recovery.
        await ws_manager.broadcast({"cell_id": cell_id, "is_anomaly": False, "remediation_applied": True,
                                    "xapp_executed": action["xapp"], "message": record["message_en"],
                                    "timestamp": record["timestamp"]})
    return RemediationResponse(**record)
