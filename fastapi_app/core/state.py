"""
Shared application state, in-memory caches, and singleton engine instances.
"""

import threading
import time
from collections import deque
from datetime import datetime, timezone
from typing import List, Dict, Any

from model_loader import ModelManager
from shap_explainer import SHAPExplainer
from forecaster import NetworkForecaster
from core.store import store
from early_warning import EarlyWarning

# Core engines
model_manager = ModelManager()
shap_explainer = SHAPExplainer()
forecaster = NetworkForecaster()
early_warning = EarlyWarning()
startup_time = datetime.now(timezone.utc)

# Thread lock guarding shared in-memory stores mutated across async & worker threads
state_lock = threading.Lock()

# In-memory metric caches
latest_metrics_store: Dict[str, Dict[str, Any]] = {}   # cell_id -> latest metrics dict
latest_metrics_global: Dict[str, Any] = {}              # latest single record across all cells
cell_last_seen: Dict[str, float] = {}                  # cell_id -> time of its last reading
anomaly_history: List[Dict[str, Any]] = []              # last 100 anomaly predictions
request_latencies: List[float] = []                     # last 1000 request latencies in ms
recent_verdicts: deque = deque(maxlen=500)              # anomaly verdict of the last /predict calls

CELL_TTL_SEC = 600  # a cell with no reading for 10 minutes leaves the dashboard


def store_reading(cell_id: str, reading: Dict[str, Any]) -> None:
    """Keep the latest reading of a cell and drop cells that went silent. Call with state_lock held."""
    now = time.time()
    latest_metrics_store[cell_id] = reading
    latest_metrics_global.clear()
    latest_metrics_global.update(reading)
    cell_last_seen[cell_id] = now
    for cell in [c for c, seen in cell_last_seen.items() if now - seen > CELL_TTL_SEC]:
        cell_last_seen.pop(cell)
        latest_metrics_store.pop(cell, None)


# Tracking stores for closed-loop, chaos scenarios, and uploads
recent_remediations: List[Dict[str, Any]] = []
recent_chaos_events: List[Dict[str, Any]] = []

recent_warnings: List[Dict[str, Any]] = []


def remember(entries: List[Dict[str, Any]], new: List[Dict[str, Any]], keep: int) -> None:
    """Puts new entries first and keeps the list short. Call with state_lock held."""
    entries[:0] = new
    del entries[keep:]


def load_history() -> None:
    """Fills the in-memory lists from the database, so a restart does not empty the dashboard."""
    with state_lock:
        anomaly_history[:] = store.events("incident", 100)
        recent_remediations[:] = store.events("remediation", 50)
        recent_chaos_events[:] = store.events("chaos", 50)
        recent_warnings[:] = store.events("warning", 50)


upload_status: Dict[str, Any] = {
    "last_upload": None,
    "filename": None,
    "rows": 0,
    "columns": 0,
    "column_names": [],
    "status": "idle",        # idle | processing | training | ready | error
    "message": "",
    "training_result": None,
    "uploaded_at": None,
}
