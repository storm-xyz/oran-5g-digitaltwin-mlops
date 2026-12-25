"""
Explainability, SHAP attribution, and AI Telecom Copilot insights endpoints.
"""

import logging
import os
import threading
import time
from collections import deque
from datetime import datetime, timezone
import pandas as pd
from fastapi import APIRouter, HTTPException, Depends

from core.security import require_api_key

from schemas import (
    CopilotExplanationResponse,
    CopilotAskRequest,
    CopilotAskResponse,
    CopilotSuggestionsResponse,
)
from core.state import model_manager, shap_explainer, latest_metrics_store, latest_metrics_global, state_lock
from core.config import GEMINI_MAX_CALLS_PER_MIN
from rca_engine import classify_telecom_anomaly, generate_copilot_explanation
from services.gemini_service import ask_gemini, suggest_actions

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Explainability & Copilot"])

DEFAULT_CELL_ID = "POUT02_e11_b"

# ponytail: in-process sliding window, so it resets on restart and is per-worker.
# Enough to stop a hammering browser tab from burning the Gemini quota; move to
# Redis if the API ever runs more than one replica.
_gemini_calls = deque(maxlen=1000)

# Short TTL cache for /api/copilot/suggestions so repeated dashboard loads
# return in milliseconds instead of waiting ~20s for Gemini and burning quota.
_SUGGESTIONS_CACHE_TTL_SEC = float(os.getenv("SUGGESTIONS_CACHE_TTL_SEC", "60"))
_suggestions_cache_lock = threading.Lock()
_suggestions_cache: dict = {}


def _rate_limit():
    now = time.monotonic()
    while _gemini_calls and now - _gemini_calls[0] > 60:
        _gemini_calls.popleft()
    if len(_gemini_calls) >= GEMINI_MAX_CALLS_PER_MIN:
        raise HTTPException(
            status_code=429,
            detail=f"Copilot rate limit reached ({GEMINI_MAX_CALLS_PER_MIN}/min). Try again shortly.",
        )
    _gemini_calls.append(now)


def _current_context():
    """Latest global live cell metrics + deterministic RCA diagnosis."""
    with state_lock:
        latest = dict(latest_metrics_global) if latest_metrics_global else dict(latest_metrics_store.get(DEFAULT_CELL_ID, {}))
    if not latest:
        latest = {
            "cell_id": DEFAULT_CELL_ID,
            "prb_util_dl": 45.0,
            "sinr_avg": 18.0,
            "latency_ms": 11.0,
            "connected_ues": 120,
            "dl_throughput_mbps": 48.0
        }

    is_anom = (
        float(latest.get("prb_util_dl", 0) or 0) > 80 or
        float(latest.get("sinr_avg", 18) or 18) < 8 or
        float(latest.get("latency_ms", 10) or 10) > 50 or
        float(latest.get("kpi_dcr", 0) or 0) > 0.05 or
        float(latest.get("kpi_rrc_sr", 100) or 100) < 99.0 or
        float(latest.get("cell_availability", 100) or 100) < 99.0 or
        float(latest.get("handover_success_rate", 100) or 100) < 95.0
    )

    rca = classify_telecom_anomaly(latest) if is_anom else None
    return latest, rca, generate_copilot_explanation(latest, is_anom, rca)


@router.get('/api/explain/{cell_id}')
async def api_explain(cell_id: str):
    """Returns SHAP root cause analysis for a specific cell's latest prediction."""
    if not model_manager.is_loaded:
        raise HTTPException(status_code=503, detail="Model not loaded")

    if not shap_explainer.is_ready:
        raise HTTPException(status_code=503, detail="SHAP explainer not initialized")

    cell_metrics = latest_metrics_store.get(cell_id)
    if not cell_metrics:
        raise HTTPException(status_code=404, detail=f"No metrics found for cell '{cell_id}'")

    try:
        df = pd.DataFrame([cell_metrics])
        # cached=True: reuse the window features computed when this reading was
        # predicted, instead of counting the latest reading twice.
        X_prepared = model_manager.get_prepared_features(df, cached=True)
        explanation = shap_explainer.explain(X_prepared, top_k=6)

        if explanation:
            return {
                "cell_id": cell_id,
                "explanation": explanation,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        else:
            raise HTTPException(status_code=500, detail="SHAP explanation returned empty result")
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"SHAP explanation failed for cell {cell_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get('/api/copilot/explain', response_model=CopilotExplanationResponse)
async def get_copilot_explanation():
    """Generates intelligent bilingual AI Telecom Copilot summaries based on real-time network conditions."""
    latest, rca, explanation = _current_context()

    return CopilotExplanationResponse(
        status=explanation["status"],
        summary_en=explanation["summary_en"],
        summary_ar=explanation["summary_ar"],
        action_advice_en=explanation["action_advice_en"],
        action_advice_ar=explanation["action_advice_ar"],
        risk_assessment=explanation["risk_assessment"],
        key_kpis=explanation["key_kpis"],
        generated_at=datetime.now(timezone.utc).isoformat()
    )


# Both routes below are sync `def` on purpose: the Gemini call is blocking I/O,
# so FastAPI runs them in its threadpool instead of stalling the event loop.
@router.post('/api/copilot/ask', response_model=CopilotAskResponse, dependencies=[Depends(require_api_key)])
def ask_copilot(payload: CopilotAskRequest):
    """Answers a free-text engineer question, grounded on the live KPIs + RCA diagnosis."""
    _rate_limit()
    latest, rca, explanation = _current_context()
    answer, source = ask_gemini(payload.question, payload.lang, latest, explanation, rca)

    return CopilotAskResponse(
        answer=answer,
        source=source,
        status=explanation["status"],
        generated_at=datetime.now(timezone.utc).isoformat()
    )


@router.get('/api/copilot/suggestions', response_model=CopilotSuggestionsResponse)
def get_copilot_suggestions(count: int = 3):
    """Near-RT RIC optimisation suggestions for the HITL console, generated from the live KPIs."""
    bounded_count = max(1, min(count, 5))
    latest, rca, explanation = _current_context()
    cache_key = (
        explanation.get("status"),
        latest.get("cell_id"),
        rca.get("failure_mode_id") if rca else None,
        bounded_count,
    )
    now = time.monotonic()
    if _SUGGESTIONS_CACHE_TTL_SEC > 0:
        with _suggestions_cache_lock:
            cached = _suggestions_cache.get(cache_key)
            if cached and (now - cached[0]) < _SUGGESTIONS_CACHE_TTL_SEC:
                suggestions, source, generated_at = cached[1]
                return CopilotSuggestionsResponse(
                    suggestions=suggestions,
                    source=source,
                    status=explanation["status"],
                    generated_at=generated_at,
                )

    _rate_limit()
    suggestions, source = suggest_actions(latest, explanation, rca, count=bounded_count)
    generated_at = datetime.now(timezone.utc).isoformat()
    if _SUGGESTIONS_CACHE_TTL_SEC > 0:
        with _suggestions_cache_lock:
            _suggestions_cache[cache_key] = (now, (suggestions, source, generated_at))
            if len(_suggestions_cache) > 64:
                oldest_key = min(_suggestions_cache, key=lambda k: _suggestions_cache[k][0])
                _suggestions_cache.pop(oldest_key, None)

    return CopilotSuggestionsResponse(
        suggestions=suggestions,
        source=source,
        status=explanation["status"],
        generated_at=generated_at
    )
