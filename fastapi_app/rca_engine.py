"""
O-RAN 5G Root Cause Analysis (RCA) & Closed-Loop RIC Mitigation Engine
======================================================================
Provides intelligent telecom failure mode classification, O-RAN Near-RT RIC
self-healing actions, and AI copilot natural language explanations.
"""

import logging
from typing import Dict, Any, List, Optional
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

# -------------------------------------------------------------------
# Telecom Failure Modes Classification
# -------------------------------------------------------------------
FAILURE_MODES = {
    "congestion": {
        "id": "congestion",
        "name_en": "Network Congestion (PRB Overload)",
        "name_ar": "ازدحام في موارد الشبكة (استنزاف PRB)",
        "severity": "HIGH",
        "category": "Capacity / Traffic",
        "description_en": "Downlink or Uplink PRB utilization exceeded critical capacity threshold (>80%). High traffic density is degrading quality of service.",
        "description_ar": "تجاوز استخدام قنوات الراديو (PRB) الحد الحرج (أكثر من 80%)، مما يسبب بطء وازدحام في الخدمة.",
        "mitigation_action": {
            "xapp": "Traffic-Steering-xApp",
            "action_type": "Inter-Frequency Load Balancing",
            "title_en": "Steer 30% Active UEs to Neighboring Cell",
            "title_ar": "تحويل 30% من المستخدمين النشطين إلى الخلية المجاورة",
            "command": "TRIGGER_HANDOVER_POLICY_LOAD_BALANCE",
            "estimated_impact": "Reduce PRB utilization by ~32%, recover DL throughput to >30 Mbps",
            "parameters": {"target_cell": "POUT02_e11_a", "offload_ratio": 0.30, "priority_qos": "non-GBR"}
        }
    },
    "interference": {
        "id": "interference",
        "name_en": "Severe Radio Interference (Low SINR / CQI)",
        "name_ar": "تشويش راديوي حاد (انخفاض SINR و CQI)",
        "severity": "CRITICAL",
        "category": "Radio Frequency (RF)",
        "description_en": "Signal-to-Interference-plus-Noise Ratio (SINR < 5dB) dropped significantly, causing packet drops and modulation degradation.",
        "description_ar": "انخفاض شديد في جودة الإشارة الراديوية وارتفاع التشويش، مما يسبب فقدان حزم البيانات وهبوط سرعة الاتصال.",
        "mitigation_action": {
            "xapp": "Interference-Mitigation-xApp",
            "action_type": "Dynamic Beamforming & ICIC",
            "title_en": "Apply Inter-Cell Interference Coordination (ICIC)",
            "title_ar": "تطبيق التنسيق الراديوي الديناميكي لمنع التداخل (ICIC)",
            "command": "APPLY_ICIC_BEAMFORMING_TILT",
            "estimated_impact": "Improve SINR by +8.5 dB, restore CQI to average > 11",
            "parameters": {"subband_notching": True, "tilt_adjustment_deg": -1.5, "tx_power_backoff_db": 2.0}
        }
    },
    "coverage_hole": {
        "id": "coverage_hole",
        "name_en": "Coverage Hole / Weak Signal (Low RSRP)",
        "name_ar": "فجوة تغطية / إشارة ضعيفة (RSRP منخفض)",
        "severity": "MEDIUM",
        "category": "RF Coverage",
        "description_en": "Reference Signal Received Power (RSRP < -110 dBm) indicates cell edge degradation or physical propagation obstacle.",
        "description_ar": "مستوى قدرة الإشارة المستقبلة ضعيف جداً، مما يشير إلى وجود المستخدمين في أطراف الخلية أو وجود عائق انتشار.",
        "mitigation_action": {
            "xapp": "Coverage-Optimization-xApp",
            "action_type": "Dynamic Tx Power Scaling",
            "title_en": "Boost Sector Tx Power (+3 dB) & Downlink Tilt",
            "title_ar": "زيادة قدرة بث البرج (+3 dB) وضبط زاوية الهوائي",
            "command": "BOOST_SECTOR_TX_POWER",
            "estimated_impact": "Expand effective coverage area by 18%, lift RSRP above -95 dBm",
            "parameters": {"power_boost_db": 3.0, "ret_tilt_deg": 1.0}
        }
    },
    "latency_storm": {
        "id": "latency_storm",
        "name_en": "Transport / Core Latency Spike",
        "name_ar": "ارتفاع حاد في زمن الاستجابة (Latency Storm)",
        "severity": "HIGH",
        "category": "Fronthaul / Transport",
        "description_en": "Round-trip latency exceeded 70ms. Likely caused by transport jitter, packet buffering, or fronthaul Open Fronthaul 7.2x synchronization drift.",
        "description_ar": "زمن التأخير تجاوز المعدل الطبيعي بشكل حاد، غالباً بسبب بطء شبكة النقل أو تزامن واجهة O-RAN Fronthaul.",
        "mitigation_action": {
            "xapp": "QoS-Scheduler-xApp",
            "action_type": "URLLC Priority Queuing",
            "title_en": "Activate URLLC Low-Latency Priority Slice",
            "title_ar": "تفعيل شريحة الأولوية الفائقة منخفضة التأخير (URLLC Slice)",
            "command": "ALLOCATE_URLLC_PRIORITY_BUFFER",
            "estimated_impact": "Cut queuing latency from ~85ms down to <12ms",
            "parameters": {"slice_id": "URLLC_01", "preemption": True, "buffer_limit_kb": 256}
        }
    },
    "call_drop_wave": {
        "id": "call_drop_wave",
        "name_en": "Cell Degradation / Drop Call Spike",
        "name_ar": "انخفاض استقرار المكالمات والاتصال (ارتفاع DCR)",
        "severity": "CRITICAL",
        "category": "Service Reliability",
        "description_en": "Drop Call Rate (DCR) spiked while RRC Setup Success Rate dropped below 98%. Handover ping-pong or radio link failure detected.",
        "description_ar": "ارتفاع معدل انقطاع المكالمات والخدمة وهبوط نسبة نجاح تهيئة RRC، نتيجة فشل الربط الراديوي.",
        "mitigation_action": {
            "xapp": "Handover-Optimization-xApp",
            "action_type": "Handover Margin & TTT Tuning",
            "title_en": "Optimize Handover A3 Event Offset & TTT",
            "title_ar": "إعادة ضبط معايير تسليم المكالمات (Handover Thresholds)",
            "command": "UPDATE_HANDOVER_PARAMETERS",
            "estimated_impact": "Reduce DCR to <0.02%, restore RRC success rate to >99.8%",
            "parameters": {"a3_offset_db": 3.0, "time_to_trigger_ms": 160, "hysteresis_db": 1.5}
        }
    }
}


# -------------------------------------------------------------------
# Chaos Scenario Presets for Live Demonstrations
# -------------------------------------------------------------------
CHAOS_PRESETS = [
    {
        "id": "interference",
        "title": "Severe Radio Interference",
        "title_ar": "تشويش راديوي حاد",
        "icon": "Radio",
        "severity": "CRITICAL",
        "description": "Simulates heavy co-channel RF interference dropping SINR to 2.1 dB and CQI to 2.0.",
        "overrides": {
            "sinr_avg": 2.1,
            "cqi_avg": 2.0,
            "rsrp_avg": -108.0,
            "dl_throughput_mbps": 4.2,
            "packet_loss_rate": 8.5,
            "handover_success_rate": 88.0
        }
    },
    {
        "id": "congestion",
        "title": "Massive Traffic Congestion",
        "title_ar": "ازدحام خانق في الشبكة",
        "icon": "Users",
        "severity": "HIGH",
        "description": "Simulates stadium/concert surge: PRB DL hits 96.5%, Connected UEs jump to 650.",
        "overrides": {
            "prb_util_dl": 96.5,
            "prb_util_ul": 88.2,
            "connected_ues": 650,
            "latency_ms": 78.0,
            "dl_throughput_mbps": 6.8
        }
    },
    {
        "id": "coverage_hole",
        "title": "Coverage Hole / Shadowing",
        "title_ar": "فجوة تغطية وإشارة ضعيفة",
        "icon": "SignalZero",
        "severity": "MEDIUM",
        "description": "Simulates building shadowing: RSRP drops to -118 dBm, RSRQ hits -18 dB.",
        "overrides": {
            "rsrp_avg": -118.0,
            "rsrq_avg": -18.5,
            "cqi_avg": 4.0,
            "sinr_avg": 4.5,
            "dl_throughput_mbps": 7.5
        }
    },
    {
        "id": "latency_storm",
        "title": "Fronthaul Latency Storm",
        "title_ar": "تأخير حاد في شبكة النقل",
        "icon": "ZapOff",
        "severity": "HIGH",
        "description": "Simulates transport jitter & sync drift: Latency explodes to 125 ms, packet loss 6.2%.",
        "overrides": {
            "latency_ms": 125.0,
            "packet_loss_rate": 6.2,
            "prb_util_dl": 74.0,
            "dl_throughput_mbps": 12.0
        }
    },
    {
        "id": "call_drop_wave",
        "title": "Radio Link Drop Spike",
        "title_ar": "انقطاع حاد في المكالمات",
        "icon": "PhoneOff",
        "severity": "CRITICAL",
        "description": "Simulates cell failure / ping-pong: Drop Call Rate spikes to 4.8%, RRC SR drops to 91.2%.",
        "overrides": {
            "kpi_dcr": 4.8,
            "kpi_rrc_sr": 91.2,
            "handover_success_rate": 78.5,
            "cell_availability": 94.0,
            "latency_ms": 65.0
        }
    }
]


# -------------------------------------------------------------------
# Core Classification Logic
# -------------------------------------------------------------------
def reading(metrics: Dict[str, Any], key: str, default: float) -> float:
    """KPI value, or the default when it was not sent. 0 is a real reading (a dead cell)."""
    value = metrics.get(key)
    return float(default if value is None else value)


def classify_telecom_anomaly(metrics: Dict[str, Any], shap_contributions: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """
    Classifies a detected anomaly into a standard O-RAN telecom failure mode.
    Combines direct KPI threshold checks with SHAP feature attribution weights.
    """
    prb_dl = reading(metrics, "prb_util_dl", 0)
    prb_ul = reading(metrics, "prb_util_ul", 0)
    ues = reading(metrics, "connected_ues", 0)
    sinr = reading(metrics, "sinr_avg", 18)
    cqi = reading(metrics, "cqi_avg", 11)
    rsrp = reading(metrics, "rsrp_avg", -85)
    latency = reading(metrics, "latency_ms", 10)
    dcr = reading(metrics, "kpi_dcr", 0)
    rrc_sr = reading(metrics, "kpi_rrc_sr", 100)

    scores = {
        "congestion": 0.0,
        "interference": 0.0,
        "coverage_hole": 0.0,
        "latency_storm": 0.0,
        "call_drop_wave": 0.0
    }

    # Direct KPI scoring
    if prb_dl > 80:
        scores["congestion"] += (prb_dl - 80) * 2.5
    if prb_ul > 75:
        scores["congestion"] += (prb_ul - 75) * 2.0
    if ues > 300:
        scores["congestion"] += (ues - 300) * 0.15
    if sinr < 8:
        scores["interference"] += (8 - sinr) * 8.0
    if cqi < 6:
        scores["interference"] += (6 - cqi) * 6.0
    if rsrp < -100:
        scores["coverage_hole"] += (-100 - rsrp) * 4.0
    if latency > 40:
        scores["latency_storm"] += (latency - 40) * 1.8
    if dcr > 0.05:
        scores["call_drop_wave"] += dcr * 400.0
    if rrc_sr < 98.0:
        scores["call_drop_wave"] += (98.0 - rrc_sr) * 20.0

    # Reinforce with normalized SHAP contribution share (capped so raw
    # log-odds magnitude cannot overwhelm explicit 3GPP radio KPI evidence).
    if shap_contributions:
        for item in shap_contributions[:3]:
            feat = str(item.get("feature", "")).lower()
            if item.get("percentage") is not None:
                weight = min(100.0, max(0.0, float(item["percentage"]))) * 0.4
            else:
                weight = min(40.0, abs(float(item.get("shap_value", 0.0))) * 10.0)
            if "prb" in feat or "ues" in feat:
                scores["congestion"] += weight
            elif "sinr" in feat or "cqi" in feat:
                scores["interference"] += weight
            elif "rsrp" in feat or "rsrq" in feat:
                scores["coverage_hole"] += weight
            elif "lat" in feat or "loss" in feat:
                scores["latency_storm"] += weight
            elif "dcr" in feat or "rrc" in feat or "handover" in feat:
                scores["call_drop_wave"] += weight

    # A saturated cell queues packets: latency and loss are then symptoms of the
    # congestion, not evidence of a transport fault.
    if prb_dl > 85:
        scores["latency_storm"] *= 0.25

    # Determine highest scoring mode
    best_mode_id = max(scores, key=scores.get)
    if scores[best_mode_id] <= 0:
        best_mode_id = "interference"  # default fallback

    mode_info = FAILURE_MODES[best_mode_id]
    total_score = sum(scores.values()) or 1.0
    confidence = min(0.99, scores[best_mode_id] / total_score)  # share of rule score, not a probability

    return {
        "failure_mode_id": mode_info["id"],
        "name_en": mode_info["name_en"],
        "name_ar": mode_info["name_ar"],
        "severity": mode_info["severity"],
        "category": mode_info["category"],
        "confidence": round(confidence, 3),
        "description_en": mode_info["description_en"],
        "description_ar": mode_info["description_ar"],
        "mitigation_action": mode_info["mitigation_action"],
        "kpi_scores": {k: round(v, 2) for k, v in scores.items()}
    }


# -------------------------------------------------------------------
# AI Telecom Copilot Explanations
# -------------------------------------------------------------------
def generate_copilot_explanation(metrics: Dict[str, Any], anomaly_status: bool, rca_info: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Generates rich, bilingual executive telecom insights for the AI Copilot.
    """
    cell_id = metrics.get("cell_id", "POUT02_e11_b")
    prb = round(reading(metrics, "prb_util_dl", 0), 1)
    latency = round(reading(metrics, "latency_ms", 10), 1)
    dl_mbps = round(reading(metrics, "dl_throughput_mbps", 0), 1)
    sinr = round(reading(metrics, "sinr_avg", 18), 1)
    ues = int(reading(metrics, "connected_ues", 0))

    if not anomaly_status:
        return {
            "status": "OPTIMAL",
            "summary_en": f"Cell {cell_id} is operating within nominal 3GPP parameters. Radio channel quality is stable (SINR {sinr} dB) with balanced load ({prb}% PRB DL) serving {ues} active UEs at {dl_mbps} Mbps.",
            "summary_ar": f"الخلية {cell_id} تعمل بكفاءة مثالية ضمن المعايير القياسية. جودة القناة الراديوية مستقرة (SINR {sinr} dB) مع حمل متوازن ({prb}%) وعدد {ues} مستخدمين نشطين بسرعة {dl_mbps} ميجابت/ثانية.",
            "action_advice_en": "No intervention required. AI closed-loop monitoring active in routine polling mode.",
            "action_advice_ar": "لا يلزم أي تدخل. نظام المراقبة الذكي يعمل في وضع الفحص الدوري المستمر.",
            "risk_assessment": "LOW (0.05)",
            "key_kpis": {"PRB": f"{prb}%", "SINR": f"{sinr} dB", "Latency": f"{latency} ms", "Users": ues}
        }

    failure_name_en = rca_info.get("name_en", "Unspecified Anomaly") if rca_info else "Radio Quality Degradation"
    failure_name_ar = rca_info.get("name_ar", "شذوذ في جودة الإشارة") if rca_info else "تراجع في الجودة الراديوية"
    action_info = rca_info.get("mitigation_action", {}) if rca_info else {}
    action_en = action_info.get("title_en", "Trigger RIC Anomaly Mitigation")
    action_ar = action_info.get("title_ar", "تفعيل المعالجة الذاتية عبر RIC")

    summary_en = (
        f"🚨 Critical Anomaly Detected on Cell {cell_id}: Identified as [{failure_name_en}]. "
        f"Key telemetry indicators: SINR dropped to {sinr} dB, Latency reached {latency} ms, and PRB DL utilization is {prb}%. "
        f"This condition threatens QoS for {ues} connected UEs."
    )
    summary_ar = (
        f"🚨 تم رصد خلل حرج في الخلية {cell_id}: التشخيص هو [{failure_name_ar}]. "
        f"المؤشرات الحيوية: هبوط SINR إلى {sinr} dB، ارتفاع زمن التأخير إلى {latency} ms، واستهلاك PRB وصل إلى {prb}%. "
        f"هذه الحالة تهدد جودة الخدمة لـ {ues} مستخدم متصل."
    )

    return {
        "status": "ANOMALY_ACTIVE",
        "summary_en": summary_en,
        "summary_ar": summary_ar,
        "action_advice_en": f"Recommended RIC Action: {action_en}. Design target (not measured): {action_info.get('estimated_impact', 'n/a')}",
        "action_advice_ar": f"الإجراء الموصى به: {action_ar}. الهدف التصميمي (غير مقاس): {action_info.get('estimated_impact', 'n/a')}",
        "risk_assessment": "CRITICAL (0.95)",
        "key_kpis": {"PRB": f"{prb}%", "SINR": f"{sinr} dB", "Latency": f"{latency} ms", "Users": ues}
    }
