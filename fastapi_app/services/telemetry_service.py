"""
What happens to a live reading, for /predict (one) and /api/ingest (many):
prediction, dashboard state, forecaster, early warning, incident log, broadcast.
"""

import logging
import time
from collections import OrderedDict
from typing import Any, Dict, List, Optional, Tuple

from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from core.alerts import send_alert
from core.prom_metrics import record_prediction
from core.state import (
    anomaly_history, early_warning, forecaster, model_manager, recent_verdicts, recent_warnings,
    remember, request_latencies, shap_explainer, state_lock, store_reading
)
from core.store import now_iso, store
from core.websocket_manager import ws_manager
from rca_engine import classify_telecom_anomaly
from schemas import CellMetricsInput, PredictionResponse, RootCauseAnalysis
from services.inference_service import metrics_to_dataframe, run_prediction, run_rule_based_check
from services.ran_control import note_reading

logger = logging.getLogger(__name__)

MAX_EXPLAINED = 20    # SHAP costs ~10 ms a row; the rest of a big batch gets the rule-based diagnosis
MAX_REMEMBERED = 20000
_seen: "OrderedDict[Tuple[str, str], None]" = OrderedDict()


def _predict_many(records: List[CellMetricsInput]) -> List[PredictionResponse]:
    if len(records) == 1 or not model_manager.is_loaded:
        return [run_prediction(r) for r in records]
    predictions, probabilities, X = model_manager.predict_df_with_features(
        metrics_to_dataframe(records), update_state=True)
    common = dict(model_version=model_manager.model_version or "v1.0.0-heuristic",
                  model_type=model_manager.model_type or "XGBoost",
                  run_id=model_manager.run_id or "run-oran-fallback", timestamp=now_iso())
    results, explained = [], 0
    for i, record in enumerate(records):
        is_anomaly, root_cause = bool(predictions[i]), None
        if is_anomaly and shap_explainer.is_ready and explained < MAX_EXPLAINED:
            explained += 1
            explanation = shap_explainer.explain(X.iloc[[i]], top_k=6)
            root_cause = RootCauseAnalysis(**explanation) if explanation else None
        results.append(PredictionResponse(cell_id=record.cell_id, is_anomaly=is_anomaly,
                                          anomaly_probability=float(probabilities[i][1]), root_cause=root_cause, **common))
    return results


def _process(records: List[CellMetricsInput], commands: List[Optional[int]]):
    """Everything except the broadcast. Runs in a worker thread."""
    t0 = time.time()
    results = _predict_many(records)
    latency_ms = (time.time() - t0) * 1000 / len(records)
    readings = [r.model_dump() for r in records]

    incidents = []
    for reading, result in zip(readings, results):
        record_prediction(bool(result.is_anomaly), latency_ms / 1000.0)
        if result.is_anomaly:
            entry = result.model_dump()
            contributions = entry["root_cause"]["contributions"] if entry["root_cause"] else []
            entry["rca_info"] = classify_telecom_anomaly(reading, contributions)
            incidents.append(entry)
    warnings = early_warning.update(readings)
    for w in warnings:
        w["timestamp"] = w["timestamp"] or now_iso()

    with state_lock:
        request_latencies.append(latency_ms)
        del request_latencies[:-1000]
        for reading, result in zip(readings, results):
            store_reading(reading["cell_id"], reading)
            recent_verdicts.append(bool(result.is_anomaly))
        remember(anomaly_history, incidents[::-1], 100)
        remember(recent_warnings, warnings[::-1], 50)
    for reading, command_id in zip(readings, commands):
        forecaster.add_metrics(reading)
        note_reading(reading, command_id)
    try:
        if incidents:
            store.add_events("incident", incidents)
        if warnings:
            store.add_events("warning", warnings)
    except Exception as e:  # a full disk must not stop live predictions
        logger.error(f"Could not store incidents: {type(e).__name__}: {e}")
    for entry in incidents:
        rca = entry["rca_info"]
        send_alert(f"Anomaly on {entry['cell_id']}: {rca['name_en']}",
                   f"prob={entry['anomaly_probability']:.2f} model=v{entry['model_version']} severity={rca['severity']}",
                   str(rca["severity"]).lower(), f"anomaly:{entry['cell_id']}")
    return results, incidents


async def process_readings(records: List[CellMetricsInput],
                           commands: Optional[List[Optional[int]]] = None) -> List[PredictionResponse]:
    results, incidents = await run_in_threadpool(_process, records, commands or [None] * len(records))
    for entry in incidents:
        await ws_manager.broadcast(entry)
    return results


async def ingest(raw: List[Any]) -> Dict[str, Any]:
    """
    A batch from the pipeline. Each record stands alone: a bad one is reported and the
    rest are processed; one already processed (a retry after a timeout) is skipped.
    """
    records, commands, rejected, duplicates = [], [], [], 0
    keys = []
    for i, item in enumerate(raw):
        try:
            record = CellMetricsInput.model_validate(item)
        except ValidationError as e:
            first = e.errors()[0]
            rejected.append({"index": i, "error": f"{'.'.join(map(str, first['loc']))}: {first['msg']}"})
            continue
        key = (record.cell_id, record.timestamp)
        if record.timestamp and key in _seen:
            duplicates += 1
            continue
        if record.timestamp:
            _seen[key] = None
            keys.append(key)
        command = item.get("ran_command_id")
        records.append(record)
        commands.append(command if isinstance(command, int) else None)
    while len(_seen) > MAX_REMEMBERED:
        _seen.popitem(last=False)
    anomalies = 0
    if records:
        try:
            anomalies = sum(r.is_anomaly for r in await process_readings(records, commands))
        except Exception:
            for key in keys:  # not processed: the retry must go through
                _seen.pop(key, None)
            raise
    return {"processed": len(records), "anomalies": anomalies, "duplicates": duplicates, "rejected": rejected}
