"""
O-RAN 5G Anomaly Detection API
================================
Modular FastAPI application providing 5G telemetry inference, SHAP explanations,
forecasting, Near-RT RIC closed-loop self-healing, model registry management,
and real-time WebSocket streaming.
"""

import logging
import os
import psutil
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from core.config import CORS_ORIGINS, CORS_ALLOW_CREDENTIALS
from core.prometheus_metrics import setup_prometheus_metrics
from core.state import model_manager, shap_explainer
from core.websocket_manager import ws_manager
from online_features import online_feature_store

from routers import (
    health,
    predict,
    models,
    explain,
    forecast,
    closed_loop,
    metrics,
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

    # Load initial ML model
    success = model_manager.load_model()
    if success:
        raw_model = model_manager.get_raw_model()
        if raw_model:
            shap_explainer.update_model(raw_model, model_manager.model_version or "")
            logger.info("Model and SHAP explainer initialized successfully.")
    else:
        logger.warning("Initial model loading failed. Using fallback rule-based inference until model is trained.")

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
    description='Modular Inference & Digital Twin API for O-RAN 5G MLOps Platform with Closed-Loop RIC, AutoML, SHAP, and Forecasting.',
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

# Expose Prometheus metrics at /metrics (kept out of OpenAPI JSON schema so
# JSON-only OpenAPI route crawlers remain unaffected).
setup_prometheus_metrics(app)

# Register Routers
app.include_router(health.router)
app.include_router(predict.router)
app.include_router(models.router)
app.include_router(explain.router)
app.include_router(forecast.router)
app.include_router(closed_loop.router)
app.include_router(metrics.router)
app.include_router(upload.router)
app.include_router(ws.router)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
