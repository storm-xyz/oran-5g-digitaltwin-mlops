"""
Model management, registry, versioning, rollback, benchmarks, and MLOps sync endpoints.
"""

import logging
from datetime import datetime, timezone
from fastapi import APIRouter, HTTPException, Depends
from starlette.concurrency import run_in_threadpool

from schemas import (
    ModelInfoResponse, ReloadResponse, RollbackResponse,
    ModelBenchmarkItem, ModelBenchmarkResponse
)
from core.security import require_api_key
from core.state import model_manager, shap_explainer, startup_time
from services.alert_notifier import notify_alert
from services.inference_service import pick_metric

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Model Management"])


@router.post('/reload', response_model=ReloadResponse, dependencies=[Depends(require_api_key)])
async def reload_model():
    """Reloads the latest model version from MLflow."""
    old_version = model_manager.model_version
    success = await run_in_threadpool(model_manager.load_model)

    if success:
        raw_model = model_manager.get_raw_model()
        if raw_model:
            shap_explainer.update_model(raw_model, model_manager.model_version or "")

        if model_manager.model_version and model_manager.model_version != old_version:
            notify_alert(
                key=f"model_reload:{model_manager.model_version}",
                text=(
                    f"✅ O-RAN Model Hot-Reloaded: v{old_version or 'none'} → "
                    f"v{model_manager.model_version} ({model_manager.model_type or 'MLflow'})"
                ),
                metadata={
                    "previous_version": old_version,
                    "new_version": model_manager.model_version,
                    "model_type": model_manager.model_type,
                },
            )

        return ReloadResponse(
            status="success",
            previous_version=old_version,
            new_version=model_manager.model_version
        )
    else:
        raise HTTPException(status_code=503, detail=(
            f"Could not load the champion from MLflow; still serving {old_version or 'the rule-based fallback'}."))


@router.get('/model/info', response_model=ModelInfoResponse)
async def get_model_info():
    """Returns detailed metadata about the currently loaded model."""
    info = model_manager.get_info()
    return ModelInfoResponse(**info)


@router.get('/api/models/status')
async def api_models_status():
    """Returns model status information used by the UI Dashboard."""
    info = model_manager.get_info()
    version = info.get("model_version") or "v1.0.0-heuristic"
    run_id = info.get("run_id") or "run-oran-fallback"
    metrics = info.get("metrics") or {}
    acc = pick_metric(metrics, "accuracy", "best_accuracy", None)
    drift_status = model_manager.get_drift_status()

    return {
        "version": version,
        "model_version": version,
        "model_type": info.get("model_type", "XGBoost"),
        "run_id": run_id,
        "accuracy": acc,
        "f1_score": pick_metric(metrics, "f1_score", "best_f1_score", None),
        "precision": pick_metric(metrics, "precision", "best_precision", None),
        "recall": pick_metric(metrics, "recall", "best_recall", None),
        "last_retrain": info.get("last_reload_time") or startup_time.isoformat(),
        "stage": info.get("stage", "Production"),
        "model_name": info.get("model_name", "oran_5g_anomaly_detector"),
        "is_loaded": model_manager.is_loaded,
        "drift_score": drift_status.get("drift_share"),  # null until a drift check has run
        "drift_detected": drift_status.get("drift_detected", False),
    }


@router.get('/api/models/history')
async def api_models_history():
    """Returns full model version history from MLflow."""
    versions = model_manager.get_all_registered_versions()
    local_history = model_manager.get_version_history()
    return {
        "registered_versions": versions,
        "local_history": local_history,
        "current_version": model_manager.model_version,
        "current_model_type": model_manager.model_type,
    }


@router.post('/api/models/rollback/{version}', dependencies=[Depends(require_api_key)])
async def api_rollback(version: str):
    """Rollback to a specific model version."""
    old_version = model_manager.model_version
    try:
        exists = await run_in_threadpool(model_manager.version_exists, version)
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"MLflow unavailable; still serving v{old_version}.") from e
    if not exists:
        raise HTTPException(status_code=404, detail=f"Version {version} is not in the registry; still serving v{old_version}.")
    success = await run_in_threadpool(model_manager.rollback, version)

    if success:
        raw_model = model_manager.get_raw_model()
        if raw_model:
            shap_explainer.update_model(raw_model, model_manager.model_version or "")

        notify_alert(
            key=f"model_rollback:{version}",
            text=f"⚠️ O-RAN Model Rollback: v{old_version or 'none'} → v{version} ({model_manager.model_type or 'MLflow'})",
            metadata={"previous_version": old_version, "rollback_version": version},
        )

        return RollbackResponse(
            status="success",
            previous_version=old_version,
            rollback_version=version,
            model_type=model_manager.model_type,
        )
    else:
        raise HTTPException(status_code=500, detail=f"Failed to rollback to version {version}")


@router.get('/api/models/retraining-history')
async def api_retraining_history():
    """Returns retraining history and decision engine stats."""
    return {
        "history": model_manager.get_retraining_history(),
        "engine_stats": model_manager.get_engine_stats(),
    }


def _benchmark_from_mlflow() -> ModelBenchmarkResponse:
    """
    Real numbers only: the candidates of the latest successful AutoML run
    (held-out *test* metrics, as logged by mlops_pipeline/train.py).
    The old hardcoded table (rca_engine.get_model_benchmarks) is no longer served.
    """
    import mlflow
    now = datetime.now(timezone.utc).isoformat()
    empty = ModelBenchmarkResponse(dataset_name="No evaluation run found in MLflow",
                                   evaluated_records=0, models=[], generated_at=now, source="none")
    exp = mlflow.get_experiment_by_name("oran_5g_anomaly_detection")
    if exp is None:
        return empty
    parents = mlflow.search_runs(
        experiment_ids=[exp.experiment_id],
        filter_string="tags.status = 'success' and attributes.run_name = 'automl_comparison'",
        order_by=["attributes.start_time DESC"], max_results=1,
    )
    if parents.empty:
        return empty
    parent = parents.iloc[0]
    parent_id = parent["run_id"]
    children = mlflow.search_runs(
        experiment_ids=[exp.experiment_id],
        filter_string=f"tags.mlflow.parentRunId = '{parent_id}'",
    )
    live_run = model_manager.run_id
    winner = parent.get("tags.champion_model")
    items = []
    for _, c in children.iterrows():
        f1 = c.get("metrics.f1_score")
        if f1 is None or f1 != f1:  # failed candidate (NaN)
            continue
        name = c.get("tags.model_type") or c.get("tags.mlflow.runName") or "model"
        is_live = bool(live_run) and c["run_id"] == live_run
        g = lambda k: float(c.get(f"metrics.{k}") or 0.0)
        items.append(ModelBenchmarkItem(
            name=name,
            tag="Serving Champion" if is_live else ("Run winner (val F1)" if name == winner else "Candidate"),
            accuracy=round(g("accuracy"), 4), f1_score=round(g("f1_score"), 4),
            precision=round(g("precision"), 4), recall=round(g("recall"), 4),
            auc_roc=round(g("roc_auc"), 4),
            training_time_sec=round(g("training_time_sec"), 2) or None,
            inference_latency_ms=round(g("inference_latency_ms"), 3) or None,
            is_current_champion=is_live,
            advantages="Held-out chronological test slice; winner picked on validation F1.",
            run_id=c["run_id"],
        ))
    items.sort(key=lambda i: i.f1_score, reverse=True)
    test_rows = parent.get("params.test_rows")
    return ModelBenchmarkResponse(
        dataset_name=(f"Latest AutoML run {parent_id[:8]} — "
                      f"{parent.get('params.supplement_rows', '?')} CSV + {parent.get('params.influx_rows', '?')} InfluxDB rows"),
        evaluated_records=int(test_rows) if test_rows and str(test_rows).isdigit() else 0,
        models=items, generated_at=now, source="mlflow",
        parent_run_id=parent_id, split=parent.get("params.split"),
    )


@router.get('/api/models/benchmark', response_model=ModelBenchmarkResponse)
async def get_model_benchmarks_endpoint():
    """Comparative metrics of the latest real AutoML run (from MLflow) — never static numbers."""
    try:
        return await run_in_threadpool(_benchmark_from_mlflow)
    except Exception as e:
        logger.warning(f"Benchmark lookup in MLflow failed: {e}")
        raise HTTPException(status_code=503, detail=f"MLflow unavailable: {str(e)[:150]}")


@router.post('/api/mlops/sync', dependencies=[Depends(require_api_key)])
async def api_mlops_sync(data: dict):
    """Receives retraining history and engine stats from the MLOps pipeline."""
    model_manager.sync_retraining_data(
        retraining_history=data.get("retraining_history", []),
        engine_stats=data.get("engine_stats", {}),
    )
    return {"status": "synced"}


@router.post('/api/drift/sync', dependencies=[Depends(require_api_key)])
async def api_drift_sync(data: dict):
    """Receives drift status from the MLOps pipeline."""
    model_manager.set_drift_status(data)
    return {"status": "synced"}


@router.get('/api/drift/status')
async def api_drift_status():
    """Returns current drift detection status."""
    drift = model_manager.get_drift_status()
    if not drift:
        return {
            "drift_detected": False,
            "drift_share": None,  # unknown, not "no drift"
            "n_drifted_features": 0,
            "total_features": 0,
            "details": {},
            "last_check": None,
            "message": "No drift check has been performed yet"
        }
    return drift
