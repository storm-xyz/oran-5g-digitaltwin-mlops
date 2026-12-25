"""
Online (serving-side) window features.

Training (mlops_pipeline/utils/feature_engineering.py) computes seven features
over each cell's own time series:

    *_roll5  = rolling(5, min_periods=1).mean()
    *_std5   = rolling(5, min_periods=1).std()   (ddof=1, first row -> 0)
    *_lag1   = shift(1), first row -> current value

Serving used to fake them (roll5 = lag1 = current value, std5 = 0), so the
model saw a different distribution in production than in training. This
module keeps a short per-cell history and reproduces the exact same math, row
by row. tests/test_train_serve_parity.py checks it numerically against
engineer_features().

Modes
-----
commit=True   real inference: the rows become part of the cell's history.
commit=False  "what-if" calls (forecaster, peeks): history is read, not changed.
cached        SHAP on the latest committed row: returns the window values that
              were computed for it, instead of counting it twice.
"""

import json
import logging
import math
import os
import threading
import time
from collections import deque
from typing import Dict, List, Optional

import pandas as pd

logger = logging.getLogger(__name__)

WINDOW = 5
SNAPSHOT_MAX_AGE_SEC = 900  # older history no longer describes the current series

# Raw KPI each window feature is computed from.
ROLL_COLS = {
    'kpi_dcr_roll5': 'kpi_dcr',
    'kpi_rrc_sr_roll5': 'kpi_rrc_sr',
    'dl_throughput_mbps_roll5': 'dl_throughput_mbps',
    'prb_util_dl_roll5': 'prb_util_dl',
}
STD_COLS = {'dl_throughput_mbps_std5': 'dl_throughput_mbps'}
LAG_COLS = {
    'dl_throughput_mbps_lag1': 'dl_throughput_mbps',
    'kpi_dcr_lag1': 'kpi_dcr',
}
WINDOW_FEATURES: List[str] = list(ROLL_COLS) + list(STD_COLS) + list(LAG_COLS)
TRACKED_KPIS = sorted(set(ROLL_COLS.values()) | set(STD_COLS.values()) | set(LAG_COLS.values()))

# Same fill values as feature_engineering.defaults (pinned by test_feature_contract).
KPI_DEFAULTS = {
    'kpi_dcr': 0.0,
    'kpi_rrc_sr': 99.9,
    'dl_throughput_mbps': 15.0,
    'prb_util_dl': 40.0,
}


def _mean(values: List[float]) -> float:
    return sum(values) / len(values)


def _sample_std(values: List[float]) -> float:
    """pandas rolling().std(): ddof=1, NaN for a single value (filled with 0 in training)."""
    n = len(values)
    if n < 2:
        return 0.0
    m = _mean(values)
    return math.sqrt(sum((v - m) ** 2 for v in values) / (n - 1))


def window_features(history: List[Dict[str, float]], current: Dict[str, float]) -> Dict[str, float]:
    """Window features for `current`, given up to WINDOW-1 earlier rows of the same cell."""
    rows = (history + [current])[-WINDOW:]
    out: Dict[str, float] = {}
    for feat, kpi in ROLL_COLS.items():
        out[feat] = _mean([r[kpi] for r in rows])
    for feat, kpi in STD_COLS.items():
        out[feat] = _sample_std([r[kpi] for r in rows])
    for feat, kpi in LAG_COLS.items():
        out[feat] = history[-1][kpi] if history else current[kpi]
    return out


class OnlineFeatureStore:
    """Per-cell ring buffer of the last WINDOW-1 raw KPI rows."""

    def __init__(self, max_cells: int = 5000):
        self._hist: Dict[str, deque] = {}
        self._last: Dict[str, Dict[str, float]] = {}
        self._lock = threading.Lock()
        self._max_cells = max_cells

    def reset(self) -> None:
        with self._lock:
            self._hist.clear()
            self._last.clear()

    def save(self, path: str) -> None:
        """Written on graceful shutdown so a restart does not start every window from zero."""
        with self._lock:
            data = {"saved_at": time.time(), "window": WINDOW,
                    "hist": {c: list(h) for c, h in self._hist.items()}, "last": self._last}
            text = json.dumps(data)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = f"{path}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)

    def restore(self, path: str) -> int:
        """Returns the number of cells restored (0 when there is no recent snapshot)."""
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            if data["window"] != WINDOW or time.time() - data["saved_at"] > SNAPSHOT_MAX_AGE_SEC:
                return 0
            hist = {c: deque(rows, maxlen=WINDOW - 1) for c, rows in data["hist"].items()}
            last = dict(data["last"])
        except FileNotFoundError:
            return 0
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            logger.warning(f"Ignoring unreadable feature-history snapshot: {e}")
            return 0
        with self._lock:
            self._hist, self._last = hist, last
        return len(hist)

    def history_len(self, cell_id: str) -> int:
        with self._lock:
            return len(self._hist.get(cell_id, ()))

    def transform(self, df: pd.DataFrame, commit: bool = False, cached: bool = False) -> pd.DataFrame:
        """
        Adds the seven window columns to df (rows in arrival order per cell).
        Columns already present in df are overwritten — callers cannot inject them.
        """
        df = df.copy()
        cells = df['cell_id'].astype(str).tolist() if 'cell_id' in df.columns else ['__unknown__'] * len(df)
        # Column-wise (vectorised) cleaning, then one dict per row.
        cols = {}
        for k in TRACKED_KPIS:
            if k in df.columns:
                cols[k] = pd.to_numeric(df[k], errors='coerce').fillna(KPI_DEFAULTS[k]).astype(float).tolist()
            else:
                cols[k] = [KPI_DEFAULTS[k]] * len(df)
        raw_rows = [{k: cols[k][i] for k in TRACKED_KPIS} for i in range(len(df))]

        results: List[Dict[str, float]] = []
        with self._lock:
            working: Dict[str, List[Dict[str, float]]] = {}
            for cell, raw in zip(cells, raw_rows):
                if cached and cell in self._last:
                    results.append(dict(self._last[cell]))
                    continue
                if cell not in working:
                    working[cell] = list(self._hist.get(cell, ()))
                hist = working[cell]
                feats = window_features(hist[-(WINDOW - 1):], raw)
                results.append(feats)
                hist.append(raw)
                if commit:
                    self._last[cell] = feats

            if commit:
                for cell, hist in working.items():
                    if cell not in self._hist and len(self._hist) >= self._max_cells:
                        # Drop the oldest-inserted cell to bound memory.
                        oldest = next(iter(self._hist))
                        self._hist.pop(oldest, None)
                        self._last.pop(oldest, None)
                    self._hist[cell] = deque(hist[-(WINDOW - 1):], maxlen=WINDOW - 1)

        for feat in WINDOW_FEATURES:
            df[feat] = [r[feat] for r in results]
        return df


def offline_transform(df: pd.DataFrame) -> pd.DataFrame:
    """
    Window features for a whole historical table (e.g. an uploaded CSV):
    sorted per cell by time, computed on a FRESH store so the live per-cell
    history is neither read nor changed. Row order/index of df is preserved.
    """
    work = df.copy()
    order_cols = [c for c in ('cell_id', 'timestamp') if c in work.columns]
    if 'timestamp' in work.columns:
        work['__ts'] = pd.to_datetime(work['timestamp'], errors='coerce')
        order_cols = [c if c != 'timestamp' else '__ts' for c in order_cols]
    if order_cols:
        work = work.sort_values(order_cols, kind='mergesort')
    out = OnlineFeatureStore(max_cells=10**9).transform(work, commit=True)
    return out.drop(columns=['__ts'], errors='ignore').loc[df.index]


online_feature_store = OnlineFeatureStore()
