"""
Closed-loop self-healing RIC actions, Chaos anomaly injection, and Incident reporting endpoints.
"""

from datetime import datetime, timezone
from fastapi import APIRouter, Depends

from core.security import Caller, require_engineer, require_service
from schemas import (
    ChaosInjectionRequest, ChaosInjectionResponse,
    RemediationRequest, RemediationResponse, IncidentReportResponse
)
from rca_engine import CHAOS_PRESETS
from core.state import (
    recent_remediations, anomaly_history, recent_verdicts, model_manager
)
from services.ran_control import commands_after
from services.remediation_service import (
    execute_chaos_injection, execute_ric_remediation_action
)

router = APIRouter(tags=["Closed-Loop RIC & Chaos"])


@router.get('/api/chaos/presets')
async def get_chaos_presets():
    """Returns available telecom chaos/anomaly injection scenario presets."""
    return {"presets": CHAOS_PRESETS}


@router.post('/api/chaos/inject', response_model=ChaosInjectionResponse)
async def inject_chaos_anomaly(request: ChaosInjectionRequest, caller: Caller = Depends(require_engineer)):
    """
    Injects a live simulated telecom anomaly scenario for interactive demonstration.
    Updates telemetry, evaluates ML inference, runs RCA, and broadcasts via WebSocket.
    """
    return await execute_chaos_injection(request, caller.name)


@router.post('/api/ric/remediate', response_model=RemediationResponse)
async def execute_ric_remediation(request: RemediationRequest, caller: Caller = Depends(require_engineer)):
    """
    Sends the RIC action for a diagnosed fault to the simulated RAN, waits for the
    readings that follow it, and reports whether the cell really recovered.
    """
    return await execute_ric_remediation_action(request, caller.name)


@router.get('/api/ran/commands', dependencies=[Depends(require_service)])
async def ran_commands(after: int = -1):
    """Commands the simulated RAN has not executed yet (polled by the digital twin)."""
    return commands_after(after)


@router.get('/api/ric/remediations')
async def get_recent_remediations():
    """Returns the history of executed closed-loop RIC actions."""
    return {"remediations": recent_remediations}


@router.get('/api/reports/incident', response_model=IncidentReportResponse)
async def generate_incident_report():
    """Compiles a complete audit report dataset for executive/PDF presentation."""
    active_incidents = [a for a in anomaly_history[:10]]
    total_anomalies = len(anomaly_history)
    # Share of the last 500 predictions that were normal (100 before any prediction).
    verdicts = list(recent_verdicts)
    health_score = round(100.0 * (1 - sum(verdicts) / len(verdicts)), 1) if verdicts else 100.0

    return IncidentReportResponse(
        report_id=f"ORAN-REP-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}",
        network_health_score=health_score,
        total_anomalies_detected=total_anomalies,
        active_incidents=active_incidents,
        recent_remediations=recent_remediations[:10],
        model_summary={
            "model_version": model_manager.model_version or "v1.0.0",
            "model_type": model_manager.model_type or "CatBoost",
            "run_id": model_manager.run_id or "latest",
            "is_loaded": model_manager.is_loaded
        },
        generated_at=datetime.now(timezone.utc).isoformat()
    )
