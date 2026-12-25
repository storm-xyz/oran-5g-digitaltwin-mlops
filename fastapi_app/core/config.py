"""
Configuration settings for FastAPI application.
"""

import os
from typing import List

# API Security
API_KEY_NAME = "X-API-Key"
API_KEY = os.getenv("API_KEY", "")

# MLflow Settings
MLFLOW_TRACKING_URI = os.getenv("MLFLOW_TRACKING_URI", "http://mlflow:5000")
MODEL_NAME = os.getenv("MODEL_NAME", "oran_5g_anomaly_detector")
EXPERIMENT_NAME = os.getenv("MLFLOW_EXPERIMENT_NAME", "oran_5g_anomaly_detection")

# CORS Settings
_cors_origins_env = os.getenv("CORS_ALLOW_ORIGINS", "http://localhost:3000,http://localhost:5173")
CORS_ORIGINS: List[str] = [o.strip() for o in _cors_origins_env.split(",") if o.strip()]
if not CORS_ORIGINS:
    CORS_ORIGINS = ["http://localhost:3000", "http://localhost:5173"]
CORS_ALLOW_CREDENTIALS = "*" not in CORS_ORIGINS

# File Upload Settings
UPLOAD_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "uploaded_data")
os.makedirs(UPLOAD_DIR, exist_ok=True)
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", str(100 * 1024 * 1024)))  # 100 MB
UPLOAD_CHUNK_SIZE = 1024 * 1024  # 1 MB chunk
MIN_TRAINING_ROWS = 20

# InfluxDB Settings
INFLUXDB_URL = os.getenv("INFLUXDB_URL", "http://influxdb:8086")
INFLUXDB_TOKEN = os.getenv("INFLUXDB_TOKEN", "")
INFLUXDB_ORG = os.getenv("INFLUXDB_ORG", "oran_lab")
INFLUXDB_BUCKET = os.getenv("INFLUXDB_BUCKET", "five_g_metrics")

# Kafka Settings
KAFKA_BROKER = os.getenv("KAFKA_BROKER", "kafka:9092")

# Google Gemini — powers the AI Copilot free-text answers (/api/copilot/ask).
# Optional by design: with no key the endpoint answers from rca_engine instead,
# so the dashboard still works offline.
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.6-flash")
GEMINI_TIMEOUT_SEC = float(os.getenv("GEMINI_TIMEOUT_SEC", "60"))
# Cheap abuse cap: the route is unauthenticated (like the other UI-facing POSTs)
# but each call costs money upstream.
GEMINI_MAX_CALLS_PER_MIN = int(os.getenv("GEMINI_MAX_CALLS_PER_MIN", "20"))
