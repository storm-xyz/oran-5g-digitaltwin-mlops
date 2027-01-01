"""
API Schemas — Pydantic Models
===============================
Request and response schemas for the O-RAN 5G Anomaly Detection API.
Includes schemas for predictions, SHAP explanations, forecasting,
model management, and system metrics.
"""

from pydantic import BaseModel, Field, ConfigDict
from typing import List, Optional, Dict, Any

class CellMetricsInput(BaseModel):
    cell_id: str = Field(min_length=1, max_length=128)
    gnb_id: str = 'gnb_oran_01'
    prb_util_dl: float = Field(default=40.0, ge=0, le=100, description='DL PRB Utilization %')
    prb_util_ul: float = Field(default=25.0, ge=0, le=100, description='UL PRB Utilization %')
    cqi_avg: float = Field(default=11.0, ge=1, le=15, description='Channel Quality Indicator')
    rsrp_avg: float = Field(default=-85.0, ge=-140, le=-44, description='RSRP in dBm')
    rsrq_avg: float = Field(default=-9.0, ge=-20, le=-3, description='RSRQ in dB')
    sinr_avg: float = Field(default=18.0, ge=-10, le=35, description='SINR in dB')
    connected_ues: int = Field(default=50, ge=0, le=1000, description='Connected UEs count')
    dl_throughput_mbps: float = Field(default=15.0, ge=0, description='DL Throughput Mbps')
    ul_throughput_mbps: float = Field(default=2.0, ge=0, description='UL Throughput Mbps')
    latency_ms: float = Field(default=10.0, ge=0, description='Latency ms')
    packet_loss_rate: float = Field(default=0.0, ge=0, le=100, description='Packet Loss %')
    handover_success_rate: float = Field(default=99.0, ge=0, le=100, description='HO Success %')

    # Telecom Dataset KPIs
    kpi_rrc_sr: Optional[float] = Field(default=99.9, ge=0, le=100, description='RRC Setup Success Rate %')
    kpi_dcr: Optional[float] = Field(default=0.0, ge=0, le=100, description='Drop Call Rate %')
    kpi_erab_sr: Optional[float] = Field(default=99.9, ge=0, le=100, description='E-RAB Setup Success Rate %')
    cell_availability: Optional[float] = Field(default=100.0, ge=0, le=100, description='Cell Availability %')
    csfb_sr: Optional[float] = Field(default=100.0, ge=0, le=100, description='CSFB Success Rate %')
    kpi_hosr_inter_freq: Optional[float] = Field(default=100.0, ge=0, le=100, description='Inter-Freq Handover SR %')
    kpi_hosr_inter_rat: Optional[float] = Field(default=100.0, ge=0, le=100, description='Inter-RAT Handover SR %')
    timestamp: Optional[str] = Field(default=None, description='Measurement time (ISO-8601). Drives hour_sin/hour_cos like in training; arrival time is used when absent.')
    source_hour: Optional[float] = Field(default=None, ge=0, lt=24, description='Hour of day of the original measurement, for replayed data; overrides the timestamp for the time features.')

    model_config = ConfigDict(
        allow_inf_nan=False,
        json_schema_extra={
            "example": {
                "cell_id": "ABECOUTA_e1",
                "gnb_id": "ABECOUTA",
                "kpi_rrc_sr": 99.96,
                "kpi_dcr": 0.0,
                "kpi_erab_sr": 99.96,
                "dl_throughput_mbps": 11.79,
                "ul_throughput_mbps": 1.32,
                "handover_success_rate": 100.0,
                "cell_availability": 100.0,
                "csfb_sr": 100.0
            }
        }
    )


# ===================================================================
# Prediction Responses
# ===================================================================

class RootCauseContribution(BaseModel):
    """Single feature contribution from SHAP analysis."""
    feature: str
    label: str
    shap_value: float
    percentage: float
    direction: str  # 'increases_risk' or 'decreases_risk'

class RootCauseAnalysis(BaseModel):
    """SHAP root cause analysis for anomaly explanation."""
    contributions: List[RootCauseContribution] = []
    base_value: float = 0.0
    total_features_analyzed: int = 0

class PredictionResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    cell_id: str
    is_anomaly: bool
    anomaly_probability: float
    model_version: Optional[str] = "v1.0.0-heuristic"
    model_type: Optional[str] = "XGBoost"
    run_id: Optional[str] = "run-oran-fallback"
    timestamp: str
    root_cause: Optional[RootCauseAnalysis] = None

class BatchPredictionRequest(BaseModel):
    records: List[CellMetricsInput] = Field(max_length=10000)

class BatchPredictionResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    predictions: List[PredictionResponse]
    model_version: Optional[str] = "v1.0.0-heuristic"
    run_id: Optional[str] = "run-oran-fallback"


# ===================================================================
# Forecasting Responses
# ===================================================================

class ForecastHorizon(BaseModel):
    """Prediction for a single time horizon."""
    horizon_minutes: int
    projected_kpis: Dict[str, float] = {}
    trends_per_minute: Dict[str, float] = {}
    risk_level: str = "normal"  # normal / low / medium / high / critical
    risk_reasons: List[str] = []
    anomaly_prediction: Optional[Dict[str, Any]] = None

class ForecastResponse(BaseModel):
    """Forecast response with multiple time horizons."""
    status: str
    generated_at: Optional[str] = None
    data_points_used: int = 0
    horizons: List[ForecastHorizon] = []
    message: Optional[str] = None


# ===================================================================
# Model & System Responses
# ===================================================================

class HealthResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    status: str
    model_loaded: bool
    model_version: Optional[str] = "v1.0.0-heuristic"
    run_id: Optional[str] = "run-oran-fallback"
    uptime_seconds: float

class ModelInfoResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    model_name: str
    model_version: Optional[str] = "v1.0.0-heuristic"
    model_type: Optional[str] = "XGBoost"
    run_id: Optional[str] = "run-oran-fallback"
    stage: Optional[str] = "Production"
    last_reload_time: Optional[str] = None
    metrics: Optional[dict] = None
    is_loaded: Optional[bool] = False

class ReloadResponse(BaseModel):
    status: str
    previous_version: Optional[str] = None
    new_version: Optional[str] = None

class RollbackResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    status: str
    previous_version: Optional[str] = None
    rollback_version: str
    model_type: Optional[str] = None

class ModelVersionInfo(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    version: str
    run_id: Optional[str] = None
    stage: Optional[str] = None
    model_type: Optional[str] = None
    retrain_reason: Optional[str] = None
    created_at: Optional[Any] = None
    is_current: bool = False
    aliases: List[str] = []
    metrics: Dict[str, Any] = {}

class SystemMetricsResponse(BaseModel):
    cpu_percent: float = 0.0
    memory_percent: float = 0.0
    memory_used_mb: float = 0.0
    memory_total_mb: float = 0.0
    api_latency_ms: float = 0.0
    uptime_seconds: float = 0.0
    active_connections: int = 0


# ===================================================================
# Advanced Demo, Chaos, RCA & Closed-Loop RIC Schemas
# ===================================================================

class ChaosInjectionRequest(BaseModel):
    scenario_id: str = Field(default="interference", description="Preset ID or custom")
    cell_id: Optional[str] = Field(default="POUT02_e11_b", description="Target 5G Cell")
    gnb_id: Optional[str] = Field(default="POUT02", description="Target gNodeB")
    custom_overrides: Optional[Dict[str, Any]] = None

class ChaosInjectionResponse(BaseModel):
    status: str
    scenario_id: str
    cell_id: str
    injected_metrics: Dict[str, Any]
    prediction_result: Dict[str, Any]
    rca_analysis: Dict[str, Any]
    timestamp: str

class RemediationRequest(BaseModel):
    cell_id: str = Field(default="POUT02_e11_b")
    failure_mode_id: str = Field(default="congestion")
    command: str = Field(default="TRIGGER_HANDOVER_POLICY_LOAD_BALANCE")
    parameters: Optional[Dict[str, Any]] = None

class RemediationResponse(BaseModel):
    status: str  # remediated_successfully | not_recovered | no_feedback
    actor: Optional[str] = None
    outcome: Optional[Dict[str, Any]] = None  # KPIs measured before and after the action
    cell_id: str
    remediation_id: str
    xapp_executed: str
    action_type: str
    applied_parameters: Dict[str, Any]
    recovered_metrics: Dict[str, Any]
    message_en: str
    message_ar: str
    timestamp: str

class CopilotExplanationResponse(BaseModel):
    status: str
    summary_en: str
    summary_ar: str
    action_advice_en: str
    action_advice_ar: str
    risk_assessment: str
    key_kpis: Dict[str, Any]
    generated_at: str

class CopilotAskRequest(BaseModel):
    question: str = Field(min_length=2, max_length=500, description='Engineer question about the live network')
    lang: str = Field(default='ar', pattern='^(ar|en)$', description='Answer language')

class CopilotAskResponse(BaseModel):
    answer: str
    source: str = Field(description='"gemini" when answered by the LLM, "rules" on fallback')
    status: str = Field(description='Network status the answer was grounded on')
    generated_at: str

class CopilotSuggestionsResponse(BaseModel):
    suggestions: List[Dict[str, Any]]
    source: str = Field(description='"gemini" when generated by the LLM, "rules" on fallback')
    status: str
    generated_at: str

class ModelBenchmarkItem(BaseModel):
    name: str
    tag: str
    accuracy: float
    f1_score: float
    precision: float
    recall: float
    auc_roc: float
    # Not measured by the training pipeline → None instead of invented numbers.
    inference_latency_ms: Optional[float] = None
    training_time_sec: Optional[float] = None
    model_size_mb: Optional[float] = None
    memory_usage_mb: Optional[float] = None
    is_current_champion: bool
    advantages: str = ""
    run_id: Optional[str] = None

class ModelBenchmarkResponse(BaseModel):
    dataset_name: str
    evaluated_records: int
    models: List[ModelBenchmarkItem]
    generated_at: str
    source: str = "mlflow"            # "mlflow" | "none"
    parent_run_id: Optional[str] = None
    split: Optional[str] = None

class IncidentReportResponse(BaseModel):
    report_id: str
    network_health_score: float
    total_anomalies_detected: int
    active_incidents: List[Dict[str, Any]]
    recent_remediations: List[Dict[str, Any]]
    model_summary: Dict[str, Any]
    generated_at: str

