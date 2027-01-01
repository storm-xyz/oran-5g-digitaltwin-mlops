"""Simulated 5G O-RAN Security xApp Policy Engine.

Maps verified 5G flow attack categories (from NetsLab-5GORAN-IDD) to realistic
Near-RT RIC mitigation policies (rate-limit, quarantine, watchlist, auth backoff,
WAF/slice isolation, or human-in-the-loop triage on model disagreement).

HONESTY GUARANTEE:
  NO real 5G RAN, srsRAN, NS-3, or commercial firewall is attached.
  Every executed action records simulated=True, no_real_ran=True, and
  real_network_effect="not_measured_no_ran_attached". Actions persist in SQLite.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

DISCLAIMER = (
    "SIMULATED xApp POLICY ENGINE: no NS-3, srsRAN, or real 5G RAN firewall is attached. "
    "Actions track simulated policy state only and do NOT drop real network packets."
)

SECURITY_POLICIES: Dict[str, Dict[str, Any]] = {
    "ddos": {
        "attack_category": "ddos",
        "xapp": "Traffic-Guard-xApp",
        "title_en": "DDoS Rate-Limit & Flow Quarantine",
        "title_ar": "تقييد معدل DDoS وعزل التدفق",
        "action_type": "RATE_LIMIT_QUARANTINE",
        "severity": "CRITICAL",
        "parameters": {
            "max_pps": 500,
            "quarantine_ttl_sec": 300,
            "slice_policy": "throttle_suspect_flow",
        },
        "design_intent_en": "Cap burst packet rate and isolate suspected volumetric flood flow to protect shared PRBs.",
        "design_intent_ar": "تحديد سقف معدل الحزم وعزل التدفق المشبوه لحماية موارد الراديو المشتركة.",
    },
    "dos": {
        "attack_category": "dos",
        "xapp": "Traffic-Guard-xApp",
        "title_en": "DoS Connection Cap & SYN Flood Guard",
        "title_ar": "تحديد اتصالات DoS وحماية SYN Flood",
        "action_type": "CONNECTION_CAP_DROP",
        "severity": "HIGH",
        "parameters": {
            "syn_backlog_cap": 128,
            "drop_ttl_sec": 180,
            "slice_policy": "rate_limit_ue_flow",
        },
        "design_intent_en": "Limit half-open sessions and enforce short backoff for single-source resource exhaustion.",
        "design_intent_ar": "الحد من الجلسات نصف المفتوحة وتطبيق تباطؤ مؤقت لمنع استنزاف الموارد.",
    },
    "probe": {
        "attack_category": "probe",
        "xapp": "Recon-Shield-xApp",
        "title_en": "Port/UE Watchlist & Telemetry Throttling",
        "title_ar": "إدراج في قائمة المراقبة وتقييد الاستطلاع",
        "action_type": "WATCHLIST_THROTTLE",
        "severity": "MEDIUM",
        "parameters": {
            "watchlist_ttl_sec": 600,
            "sampling_ratio": 0.25,
            "alert_on_repeat": True,
        },
        "design_intent_en": "Monitor reconnaissance source closely and throttle repeated probing responses without disrupting benign traffic.",
        "design_intent_ar": "مراقبة مصدر الاستطلاع وتخفيف الاستجابة للطلبات المتكررة دون قطع الخدمة الطبيعية.",
    },
    "bruteforce": {
        "attack_category": "bruteforce",
        "xapp": "Auth-Guard-xApp",
        "title_en": "Temporary Auth Backoff & Session Lock",
        "title_ar": "تباطؤ مؤقت للمصادقة وقفل الجلسة",
        "action_type": "AUTH_BACKOFF_LOCK",
        "severity": "HIGH",
        "parameters": {
            "backoff_sec": 300,
            "max_failed_attempts": 5,
            "lock_scope": "ue_session",
        },
        "design_intent_en": "Apply exponential authentication backoff and short session lock after repeated login failures.",
        "design_intent_ar": "تطبيق تباطؤ أُسّي وقفل مؤقت للجلسة بعد محاولات دخول متكررة فاشلة.",
    },
    "web": {
        "attack_category": "web",
        "xapp": "App-Filter-xApp",
        "title_en": "WAF Signature Rule & Slice Isolation",
        "title_ar": "تفعيل قاعدة WAF وعزل الشريحة",
        "action_type": "WAF_SLICE_ISOLATE",
        "severity": "HIGH",
        "parameters": {
            "waf_mode": "block_signature",
            "isolate_slice": True,
            "rule_ttl_sec": 600,
        },
        "design_intent_en": "Block offending HTTP payload pattern at application edge and isolate affected slice context.",
        "design_intent_ar": "حجب نمط طلبات HTTP الضارة عند طبقة التطبيق وعزل الشريحة المتأثرة.",
    },
    "review_disagreement": {
        "attack_category": "review_disagreement",
        "xapp": "HITL-Triage-xApp",
        "title_en": "Advisory Hold — Engineer Review Required",
        "title_ar": "تعليق استشاري — يتطلب مراجعة المهندس",
        "action_type": "HITL_ADVISORY_HOLD",
        "severity": "MEDIUM",
        "parameters": {
            "auto_block": False,
            "escalate_to": "engineer",
            "capture_pcap_metadata": True,
        },
        "design_intent_en": "Avoid automatic blocking when the binary ensemble and 6-class model disagree; queue for engineer triage.",
        "design_intent_ar": "تجنّب الحجب التلقائي عند اختلاف النموذج الثنائي عن المصنّف متعدد الفئات وتحويل الحالة للمهندس.",
    },
}


def recommend_policy(attack_category: str, model_disagreement: bool = False) -> Optional[Dict[str, Any]]:
    if model_disagreement:
        return dict(SECURITY_POLICIES["review_disagreement"])
    key = str(attack_category or "").lower().strip()
    if key == "benign":
        return None
    pol = SECURITY_POLICIES.get(key)
    return dict(pol) if pol else None


def with_current_status(action: Dict[str, Any]) -> Dict[str, Any]:
    """A policy stops being active when its time to live ends."""
    expires = action.get("expires_at")
    if action.get("status") == "simulated_active" and expires and expires <= datetime.now(timezone.utc).isoformat():
        return {**action, "status": "simulated_expired"}
    return action


def active_action(history: List[Dict[str, Any]], attack_category: str) -> Optional[Dict[str, Any]]:
    """The policy now in force for this category. `history` is newest first."""
    for a in history:
        if a.get("attack_category") == attack_category:
            return a if with_current_status(a)["status"] == "simulated_active" else None
    return None


def _checked_parameters(policy: Dict[str, Any], custom: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Only the policy's own parameters, with a value of the same kind."""
    params = dict(policy["parameters"])
    for k, v in (custom or {}).items():
        if k not in params:
            raise ValueError(f"Unknown parameter '{k}'. Allowed: {sorted(params)}")
        old = params[k]
        number = isinstance(old, (int, float)) and not isinstance(old, bool)
        ok = isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1e6 if number else type(v) is type(old)
        if not ok or (isinstance(v, str) and len(v) > 64):
            raise ValueError(f"Parameter '{k}' must be like {old!r}")
        params[k] = v
    return params


def build_action_record(
    attack_category: str,
    command: str,
    actor: str,
    flow_ref: str = "",
    attack_probability: Optional[float] = None,
    custom_parameters: Optional[Dict[str, Any]] = None,
    model_disagreement: bool = False,
) -> Dict[str, Any]:
    cmd = str(command or "APPLY").upper().strip()
    if cmd not in ("APPLY", "ROLLBACK"):
        raise ValueError("command must be APPLY or ROLLBACK")

    key = str(attack_category or "").lower().strip()
    if key not in SECURITY_POLICIES:
        raise ValueError(f"Unknown attack_category '{attack_category}'. Allowed: {sorted(SECURITY_POLICIES.keys())}")

    if cmd == "APPLY" and model_disagreement:
        key = "review_disagreement"  # never block a flow the two models disagree about
        custom_parameters = None

    pol = SECURITY_POLICIES[key]
    params = _checked_parameters(pol, custom_parameters)
    ttl = next((v for k, v in params.items() if k.endswith("ttl_sec") or k == "backoff_sec"), None)
    now = datetime.now(timezone.utc)
    status = "simulated_rolled_back" if cmd == "ROLLBACK" else "simulated_active"
    return {
        "action_id": f"xapp5g_{uuid.uuid4().hex[:10]}",
        "timestamp": now.isoformat(),
        "expires_at": (now + timedelta(seconds=ttl)).isoformat() if ttl is not None and cmd == "APPLY" else None,
        "actor": actor,
        "command": cmd,
        "status": status,
        "simulated": True,
        "no_real_ran": True,
        "real_network_effect": "not_measured_no_ran_attached",
        "disclaimer": DISCLAIMER,
        "attack_category": key,
        "xapp": pol["xapp"],
        "action_type": "POLICY_ROLLBACK" if cmd == "ROLLBACK" else pol["action_type"],
        "title_en": f"Rollback: {pol['title_en']}" if cmd == "ROLLBACK" else pol["title_en"],
        "title_ar": f"تراجع: {pol['title_ar']}" if cmd == "ROLLBACK" else pol["title_ar"],
        "severity": pol["severity"],
        "applied_parameters": params,
        "flow_ref": flow_ref or "manual",
        "attack_probability": round(float(attack_probability), 4) if attack_probability is not None else None,
        "cell_id": "5G_OAI_CELL_1",
    }


def list_policies() -> List[Dict[str, Any]]:
    return list(SECURITY_POLICIES.values())
