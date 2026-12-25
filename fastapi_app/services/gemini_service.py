"""
Google Gemini backend for the AI Telecom Copilot.

Two entry points, one HTTP path:
  ask_gemini()      -> free-text answer for the Copilot chat
  suggest_actions() -> Near-RT RIC optimisation suggestions for the HITL console

The model never sees the network: it is handed the live KPIs and the
deterministic rca_engine diagnosis as context and is told to answer from those
numbers only. When GEMINI_API_KEY is unset, or the call fails/times out/returns
unparseable JSON, the caller gets the rca_engine-derived answer instead
(source="rules") so the dashboard still works on a machine with no key and no
internet.
"""

import json
import logging
from typing import Any, Dict, List, Optional, Tuple

import requests

from core.config import GEMINI_API_KEY, GEMINI_MODEL, GEMINI_TIMEOUT_SEC

logger = logging.getLogger(__name__)

GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

SYSTEM_INSTRUCTION = (
    "You are a senior RAN/telecom engineer operating the Near-RT RIC of an O-RAN 5G "
    "digital-twin platform. You are talking to other network engineers.\n"
    "GROUNDING: use ONLY the KPI values and the diagnosis in the context. Never invent "
    "cell ids, vendors or numbers, and never contradict the given KPIs. If the context "
    "does not answer the question, say so in one line and name the KPI you need.\n"
    "STYLE — the shortest technically complete answer wins:\n"
    "- 60 words max, or up to 3 short bullets. Never more.\n"
    "- No preamble, no restating the question, no pleasantries, no closing offers, "
    "no disclaimers.\n"
    "- PLAIN TEXT ONLY. The client renders raw text, so never emit markdown: no **bold**, "
    "no backticks, no headings. Start a bullet with '- ' and nothing else.\n"
    "- Lead with the verdict, then the KPI evidence, then the action. Cite numbers with units.\n"
    "- 3GPP/O-RAN terminology, no marketing words.\n"
    "LANGUAGE: answer in Arabic when asked in Arabic, English otherwise."
)

SUGGESTION_KEYS = (
    "id", "target", "action", "severity", "confidence",
    "reason", "impact", "beforeConfig", "proposedConfig",
)
VALID_SEVERITIES = ("High Priority", "Medium Priority", "Advisory")


# -------------------------------------------------------------------
# Shared context rendering + HTTP
# -------------------------------------------------------------------
def _render_context(
    metrics: Dict[str, Any],
    explanation: Dict[str, Any],
    rca: Optional[Dict[str, Any]] = None,
) -> str:
    """The live network state both prompts are grounded on."""
    kpis = ", ".join(f"{k}={v}" for k, v in (explanation.get("key_kpis") or {}).items())
    raw = {k: v for k, v in metrics.items() if isinstance(v, (int, float))}

    diagnosis = "none (network nominal)"
    if rca:
        action = rca.get("mitigation_action") or {}
        diagnosis = (
            f"{rca.get('name_en')} | severity={rca.get('severity')} "
            f"| confidence={rca.get('confidence')} "
            f"| xApp={action.get('xapp', 'n/a')} "
            f"| recommended action={action.get('title_en', 'n/a')} "
            f"| parameters={action.get('parameters', {})} "
            f"| design target, not measured={action.get('estimated_impact', 'n/a')}"
        )

    return (
        f"cell_id: {metrics.get('cell_id', 'unknown')}\n"
        f"status: {explanation.get('status')}\n"
        f"key KPIs: {kpis}\n"
        f"raw KPIs: {raw}\n"
        f"RCA diagnosis: {diagnosis}\n"
        f"rule-engine summary: {explanation.get('summary_en')}\n"
        f"rule-engine advice: {explanation.get('action_advice_en')}\n"
        f"risk: {explanation.get('risk_assessment')}"
    )


def _post(
    prompt: str,
    json_mode: bool = False,
    max_tokens: int = 2000,
    timeout_sec: Optional[float] = None,
) -> str:
    """One POST to Gemini. Returns the candidate text, raises on any failure.

    maxOutputTokens is generous because gemini-3.x spends part of the budget on
    internal thinking before emitting a token of the answer — at 500 the 60-word
    answer came back cut mid-sentence, and the suggestions JSON came back
    unterminated. The SYSTEM_INSTRUCTION word cap, not this number, keeps
    answers short.
    """
    generation: Dict[str, Any] = {"temperature": 0.3, "maxOutputTokens": max_tokens}
    if json_mode:
        generation["responseMimeType"] = "application/json"

    resp = requests.post(
        GEMINI_ENDPOINT.format(model=GEMINI_MODEL),
        json={
            "systemInstruction": {"parts": [{"text": SYSTEM_INSTRUCTION}]},
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": generation,
        },
        # Header, not ?key= — query strings end up in proxy and access logs.
        headers={"x-goog-api-key": GEMINI_API_KEY, "Content-Type": "application/json"},
        timeout=timeout_sec if timeout_sec is not None else GEMINI_TIMEOUT_SEC,
    )
    if resp.status_code >= 400:
        # A wrong/retired GEMINI_MODEL is the most common 404 here, and the bare
        # HTTPError does not name it — so say which model was rejected.
        raise RuntimeError(f"HTTP {resp.status_code} for model '{GEMINI_MODEL}': {resp.text[:300]}")
    parts = resp.json()["candidates"][0]["content"]["parts"]
    text = "".join(p.get("text", "") for p in parts).strip()
    if not text:
        raise ValueError("empty candidate (safety block or truncated response)")
    return text


# -------------------------------------------------------------------
# 1. Copilot chat
# -------------------------------------------------------------------
def build_prompt(
    question: str,
    lang: str,
    metrics: Dict[str, Any],
    explanation: Dict[str, Any],
    rca: Optional[Dict[str, Any]] = None,
) -> str:
    return (
        "CONTEXT — live cell telemetry\n"
        f"{_render_context(metrics, explanation, rca)}\n\n"
        f"ENGINEER QUESTION (answer in {'Arabic' if lang == 'ar' else 'English'}, "
        f"60 words max):\n{question}"
    )


def _fallback_answer(lang: str, explanation: Dict[str, Any]) -> str:
    if lang == "ar":
        return f"{explanation.get('summary_ar', '')} {explanation.get('action_advice_ar', '')}".strip()
    return f"{explanation.get('summary_en', '')} {explanation.get('action_advice_en', '')}".strip()


def ask_gemini(
    question: str,
    lang: str,
    metrics: Dict[str, Any],
    explanation: Dict[str, Any],
    rca: Optional[Dict[str, Any]] = None,
) -> Tuple[str, str]:
    """
    Returns (answer, source) where source is "gemini" or "rules".
    Never raises: every failure path degrades to the rule-engine answer.
    """
    if not GEMINI_API_KEY:
        return _fallback_answer(lang, explanation), "rules"
    try:
        # Cap chat latency well below the UI's 45s request timeout so slow
        # upstream calls degrade cleanly to the rule-engine fallback.
        return _post(build_prompt(question, lang, metrics, explanation, rca), timeout_sec=min(GEMINI_TIMEOUT_SEC, 25.0)), "gemini"
    except Exception as e:
        logger.warning(f"Gemini answer failed ({type(e).__name__}: {e}) — serving rule-engine answer")
        return _fallback_answer(lang, explanation), "rules"


# -------------------------------------------------------------------
# 2. HITL optimisation suggestions
# -------------------------------------------------------------------
def build_suggestions_prompt(
    metrics: Dict[str, Any],
    explanation: Dict[str, Any],
    rca: Optional[Dict[str, Any]] = None,
    count: int = 3,
) -> str:
    return (
        "CONTEXT — live cell telemetry\n"
        f"{_render_context(metrics, explanation, rca)}\n\n"
        f"TASK: propose the {count} highest-value Near-RT RIC / xApp configuration changes "
        "for this cell, ordered by priority. Ground every number in the KPIs above: "
        "beforeConfig must reflect the CURRENT state, proposedConfig the change you propose "
        "(same keys as beforeConfig), and impact must be realistic signed deltas.\n\n"
        'Return ONLY a JSON array of objects with exactly these keys: '
        '"id" (e.g. "sug-01"), "target" (cell/slice/sector + the problem in brackets), '
        '"action" (short title, 6 words max), "severity" (one of "High Priority", "Medium Priority", '
        '"Advisory"), "confidence" (e.g. "94.5%"), "reason" (25 words max, cite the KPIs), '
        '"impact" ({"throughput": "+24.5 Mbps", "latency": "-12.8 ms", "dropRate": "-0.04%"}), '
        '"beforeConfig" (flat object of 3-7 real 3GPP/O-RAN parameters), '
        '"proposedConfig" (same keys, new values).'
    )


def _fallback_suggestions(
    metrics: Dict[str, Any],
    explanation: Dict[str, Any],
    rca: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """One suggestion straight out of the rca_engine playbook — no LLM involved."""
    if not rca:
        return []

    action = rca.get("mitigation_action") or {}
    severity_map = {"CRITICAL": "High Priority", "HIGH": "High Priority", "MEDIUM": "Medium Priority"}
    kpis = explanation.get("key_kpis") or {}

    return [{
        "id": "sug-rules-01",
        "target": f"{metrics.get('cell_id', 'unknown')} ({rca.get('name_en', 'Anomaly')})",
        "action": action.get("title_en", "Trigger RIC anomaly mitigation"),
        "severity": severity_map.get(str(rca.get("severity", "")).upper(), "Advisory"),
        "confidence": f"{float(rca.get('confidence', 0) or 0) * 100:.1f}%",
        "reason": f"{explanation.get('summary_en', '')} Design target (not measured): {action.get('estimated_impact', 'n/a')}.",
        # The rule engine states impact as prose, not per-KPI deltas.
        "impact": {"throughput": "—", "latency": "—", "dropRate": "—"},
        "beforeConfig": {"cell_id": metrics.get("cell_id", "unknown"), **kpis},
        "proposedConfig": {"xapp": action.get("xapp", "n/a"),
                           "command": action.get("command", "n/a"),
                           **(action.get("parameters") or {})},
    }]


def _is_valid(item: Any) -> bool:
    return (
        isinstance(item, dict)
        and all(k in item for k in SUGGESTION_KEYS)
        and item["severity"] in VALID_SEVERITIES
        and isinstance(item["impact"], dict)
        and isinstance(item["beforeConfig"], dict)
        and isinstance(item["proposedConfig"], dict)
    )


def suggest_actions(
    metrics: Dict[str, Any],
    explanation: Dict[str, Any],
    rca: Optional[Dict[str, Any]] = None,
    count: int = 3,
) -> Tuple[List[Dict[str, Any]], str]:
    """
    Returns (suggestions, source) with source "gemini" or "rules".
    Never raises. A partially valid batch keeps only the well-formed items.
    """
    if not GEMINI_API_KEY:
        return _fallback_suggestions(metrics, explanation, rca), "rules"

    try:
        raw = _post(
            build_suggestions_prompt(metrics, explanation, rca, count),
            json_mode=True,
            max_tokens=12000,
            timeout_sec=min(GEMINI_TIMEOUT_SEC, 35.0),
        )
        items = json.loads(raw)
        if isinstance(items, dict):  # model wrapped the array, e.g. {"suggestions": [...]}
            items = next((v for v in items.values() if isinstance(v, list)), [])
        valid = [i for i in items if _is_valid(i)][:count]
        if not valid:
            raise ValueError(f"no well-formed suggestion in {len(items) if isinstance(items, list) else 0} item(s)")
        return valid, "gemini"
    except Exception as e:
        logger.warning(f"Gemini suggestions failed ({type(e).__name__}: {e}) — serving rule-engine playbook")
        return _fallback_suggestions(metrics, explanation, rca), "rules"


# -------------------------------------------------------------------
# Self-check: `python -m services.gemini_service` from fastapi_app/
# Says whether the Copilot is really on Gemini and, if not, why.
# -------------------------------------------------------------------
def _selfcheck() -> None:
    metrics = {"cell_id": "POUT02_e11_b", "prb_util_dl": 91.4, "sinr_avg": 4.2,
               "latency_ms": 62.0, "connected_ues": 142, "dl_throughput_mbps": 8.5}
    explanation = {"status": "ANOMALY_ACTIVE", "risk_assessment": "HIGH RISK",
                   "key_kpis": {"prb_util_dl": 91.4, "sinr_avg": 4.2, "latency_ms": 62.0},
                   "summary_en": "PRB overload with SINR degradation.",
                   "summary_ar": "ازدحام في موارد الراديو مع تراجع جودة الإشارة.",
                   "action_advice_en": "Offload UEs to the neighbouring cell.",
                   "action_advice_ar": "حوّل جزءاً من المستخدمين للخلية المجاورة."}

    rca = {"name_en": "Network Congestion (PRB Overload)", "severity": "HIGH", "confidence": 0.88,
           "mitigation_action": {"xapp": "Traffic-Steering-xApp",
                                 "title_en": "Steer 30% of active UEs to the neighbouring cell",
                                 "command": "TRIGGER_HANDOVER_POLICY_LOAD_BALANCE",
                                 "parameters": {"target_cell": "POUT02_e11_a", "offload_ratio": 0.30},
                                 "estimated_impact": "PRB -32%, DL throughput >30 Mbps"}}

    # Never-raise contract holds with no key, and the answer differs per question.
    a1, src = ask_gemini("What is the root cause?", "en", metrics, explanation, rca)
    assert a1 and isinstance(a1, str), "ask_gemini returned no answer"
    assert src in ("gemini", "rules"), f"bad source {src!r}"
    sugs, ssrc = suggest_actions(metrics, explanation, rca)
    assert isinstance(sugs, list) and ssrc in ("gemini", "rules")
    assert sugs, "no suggestions on either path"
    assert all(_is_valid(s) for s in sugs), "malformed suggestion reached the caller"

    print(f"model         : {GEMINI_MODEL}")
    print(f"key configured: {'yes' if GEMINI_API_KEY else 'NO  <-- set GEMINI_API_KEY in .env'}")
    print(f"ask source    : {src}")
    print(f"suggest source: {ssrc}  ({len(sugs)} item(s))")
    print(f"\nanswer: {a1}")
    print(f"\nfirst suggestion: {sugs[0]['action']} | {sugs[0]['severity']} | {sugs[0]['impact']}")

    if src == "gemini":
        a2, _ = ask_gemini("Which KPI is worst?", "en", metrics, explanation, rca)
        assert a2 != a1, "same answer for two different questions — prompt not reaching the model"
        print("\nsecond answer differs -> grounded per-question. OK")
    else:
        print("\n-> Copilot is on the RULE ENGINE, not Gemini."
              "\n   Empty key above? add it. Key set but still 'rules'? the warning in the"
              "\n   API log names the cause (wrong model id, timeout, quota).")


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    _selfcheck()
