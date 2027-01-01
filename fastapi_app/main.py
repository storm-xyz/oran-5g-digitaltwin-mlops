"""
O-RAN 5G Anomaly Detection API
================================
Modular FastAPI application providing 5G telemetry inference, SHAP explanations,
forecasting, Near-RT RIC closed-loop decision simulation, model registry management,
and real-time WebSocket streaming.
"""

import logging
import os
import time
import psutil
from contextlib import asynccontextmanager

os.environ.setdefault("GIT_PYTHON_REFRESH", "quiet")  # no git in the image; MLflow only warns about it

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from starlette.concurrency import run_in_threadpool

from core.config import CORS_ORIGINS, CORS_ALLOW_CREDENTIALS
from core.prom_metrics import record_http_request
from core.security import OPEN_PATHS, identify
from core.state import load_history, model_manager, shap_explainer
from core.store import store
from core.websocket_manager import ws_manager
from online_features import online_feature_store

from routers import (
    accounts,
    health,
    predict,
    models,
    explain,
    forecast,
    closed_loop,
    metrics,
    oran5g,
    upload,
    ws,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


FEATURE_SNAPSHOT = os.getenv("FEATURE_SNAPSHOT", "/mlflow/artifacts/.state_api/feature_history.json")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan context for startup and graceful shutdown tasks."""
    logger.info("Starting up O-RAN 5G FastAPI Application (v2.5 Modular)...")
    
    # Prime the non-blocking CPU sampler so the first metrics call has a baseline
    try:
        psutil.cpu_percent(interval=None)
    except Exception as e:
        logger.warning(f"Could not prime CPU sampler: {e}")

    restored = online_feature_store.restore(FEATURE_SNAPSHOT)
    logger.info(f"Per-cell feature history restored for {restored} cells.")

    load_history()

    # Load initial ML model
    success = model_manager.load_model()
    if success:
        raw_model = model_manager.get_raw_model()
        if raw_model:
            shap_explainer.update_model(raw_model, model_manager.model_version or "")
            logger.info("Model and SHAP explainer initialized successfully.")
    else:
        logger.warning("Initial model loading failed. Using fallback rule-based inference until model is trained.")

    await run_in_threadpool(oran5g.sync_with_registry)

    yield

    # Graceful shutdown: close all active WebSocket connections
    logger.info("Shutting down FastAPI application...")
    await ws_manager.close_all()
    try:
        online_feature_store.save(FEATURE_SNAPSHOT)
    except OSError as e:
        logger.warning(f"Could not save the feature history: {e}")
    logger.info("Shutdown complete.")


app = FastAPI(
    title='O-RAN 5G Anomaly Detection API',
    version='2.5.0',
    description='Modular Inference & Digital Twin API for O-RAN 5G MLOps Platform with Closed-Loop Decision Simulation, AutoML, SHAP, and Hourly Next-Reading Forecasting.',
    lifespan=lifespan,
)

# Configure CORS Middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=CORS_ALLOW_CREDENTIALS,
    allow_methods=["*"],
    allow_headers=["*"],
)


# High-volume machine traffic; what it finds is in the incident log.
NOT_AUDITED = {"/predict", "/predict/batch", "/api/ingest", "/api/auth/login", "/api/5g/predict", "/api/5g/stream/ingest"}


@app.middleware("http")
async def require_sign_in(request: Request, call_next):
    """Refuses anonymous requests and records who changed what."""
    path = request.url.path
    caller = await run_in_threadpool(identify, request)
    if caller is None and path not in OPEN_PATHS and request.method != "OPTIONS":
        return JSONResponse(status_code=401, content={"detail": "Sign in, or send a valid X-API-Key header"})
    request.state.caller = caller
    response = await call_next(request)
    if caller and request.method not in ("GET", "HEAD", "OPTIONS") and path not in NOT_AUDITED:
        client = request.headers.get("x-real-ip") or (request.client.host if request.client else None)
        await run_in_threadpool(store.audit, caller.name, caller.role, f"{request.method} {path}",
                                request.query_params.get("cell_id"), response.status_code, client)
    return response


@app.middleware("http")
async def prometheus_http_middleware(request: Request, call_next):
    t0 = time.monotonic()
    response = await call_next(request)
    route = request.scope.get("route")
    path_label = route.path if route is not None and hasattr(route, "path") else "unmatched"
    record_http_request(request.method, path_label, response.status_code, time.monotonic() - t0)
    return response

@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, exc: RequestValidationError):
    """422 without echoing the input: a NaN in it cannot be written as JSON and became a 500."""
    return JSONResponse(status_code=422, content={"detail": [
        {"type": e["type"], "loc": list(e["loc"]), "msg": e["msg"]} for e in exc.errors()]})


# Register Routers
app.mount("/pages", StaticFiles(directory=accounts.PAGES), name="pages")
app.include_router(accounts.router)
app.include_router(health.router)
app.include_router(predict.router)
app.include_router(models.router)
app.include_router(explain.router)
app.include_router(forecast.router)
app.include_router(closed_loop.router)
app.include_router(metrics.router)
app.include_router(oran5g.router)
app.include_router(upload.router)
app.include_router(ws.router)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
