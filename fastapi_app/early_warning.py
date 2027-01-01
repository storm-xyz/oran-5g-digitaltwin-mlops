"""
Early warning: will this cell be in fault 3 or 6 hourly readings from now?

Trained by evaluation/early_warning_train.py on the measured KPIs only (none of
the synthesised radio KPIs). "Fault" is the project's threshold rule, not
confirmed trouble tickets. The twin replays one hourly reading every couple of
seconds, so horizons are counted in readings.

Every warning raised on a cell that is healthy now is followed until its horizon
and marked as a hit or a false alarm, so live precision is measured, not assumed.
"""

import json
import logging
import math
import threading
from collections import OrderedDict, deque
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np

logger = logging.getLogger(__name__)

KPIS = ['kpi_rrc_sr', 'kpi_dcr', 'kpi_erab_sr', 'dl_throughput_mbps', 'ul_throughput_mbps',
        'handover_success_rate', 'kpi_hosr_inter_freq', 'kpi_hosr_inter_rat', 'cell_availability', 'csfb_sr']
LONG = ['kpi_dcr', 'kpi_rrc_sr', 'cell_availability', 'handover_success_rate', 'dl_throughput_mbps']
HORIZONS = (3, 6)
HISTORY = 24
MIN_HISTORY = 6
MAX_CELLS = 5000
MODEL_DIR = Path(__file__).resolve().parent / "early_warning_model"

FEATURES = (KPIS + [f"{k}_roll5" for k in KPIS] + [f"{k}_lag1" for k in KPIS] + ['hour_sin', 'hour_cos']
            + [f"{k}_mean24" for k in LONG] + [f"{k}_worst24" for k in LONG]
            + ['fault_rate6', 'fault_rate24'] + [f"fault_yday_{h}" for h in HORIZONS])
_LONG_IDX = [KPIS.index(k) for k in LONG]
_DCR, _RRC, _AVAIL, _HOSR = (KPIS.index(k) for k in
                             ('kpi_dcr', 'kpi_rrc_sr', 'cell_availability', 'handover_success_rate'))


def in_fault(row) -> bool:
    """The label rule of the project, on one row ordered like KPIS."""
    return bool(row[_DCR] > 0.05 or row[_RRC] < 99.0 or row[_AVAIL] < 99.0 or row[_HOSR] < 95.0)


def feature_row(rows: np.ndarray, faults: np.ndarray, hour: float) -> np.ndarray:
    """Features for the newest of up to HISTORY rows (oldest first, columns = KPIS)."""
    current = rows[-1]
    recent = rows[-HISTORY:, _LONG_IDX]
    worst = recent.min(axis=0)
    worst[0] = recent[:, 0].max()  # for the drop-call rate, high is bad
    angle = 2 * math.pi * hour / 24
    yesterday = [faults[-1 - (24 - h)] if len(faults) > 24 - h else np.nan for h in HORIZONS]
    return np.concatenate([current, rows[-5:].mean(axis=0), rows[-2] if len(rows) > 1 else current,
                           [math.sin(angle), math.cos(angle)], recent.mean(axis=0), worst,
                           [faults[-6:].mean(), faults[-HISTORY:].mean()], yesterday])


class EarlyWarning:
    def __init__(self, model_dir: Path = MODEL_DIR):
        self._lock = threading.Lock()
        self._cells: "OrderedDict[str, Dict[str, Any]]" = OrderedDict()
        self._models: Dict[int, Any] = {}
        self.meta: Dict[str, Any] = {}
        self.live = {h: {"hits": 0, "false_alarms": 0} for h in HORIZONS}
        try:
            import xgboost
            meta = json.loads((model_dir / "meta.json").read_text(encoding="utf-8"))
            if meta["features"] != FEATURES:
                raise ValueError("feature list differs from the trained model")
            for h in HORIZONS:
                booster = xgboost.Booster()
                booster.load_model(str(model_dir / f"horizon_{h}.json"))
                self._models[h] = booster
            self.meta = meta
        except Exception as e:  # the rest of the API must run without it
            self._models = {}
            logger.warning(f"Early warning is off: {type(e).__name__}: {e}")

    @property
    def ready(self) -> bool:
        return bool(self._models)

    def update(self, readings: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Adds readings (arrival order) and returns the warnings that started with them."""
        if not self.ready or not readings:
            return []
        started = []
        with self._lock:
            matrix, owners = [], []
            for r in readings:
                cell = self._cells.setdefault(r["cell_id"], {
                    "rows": deque(maxlen=HISTORY), "faults": deque(maxlen=HISTORY), "seq": 0,
                    "pending": [], "warnings": {}, "risk": {}})
                self._cells.move_to_end(r["cell_id"])
                row = np.array([_number(r.get(k), 0.0 if k == 'kpi_dcr' else 100.0) for k in KPIS])
                fault = in_fault(row)
                cell["rows"].append(row)
                cell["faults"].append(float(fault))
                cell["seq"] += 1
                cell["fault"], cell["hour"] = fault, r.get("source_hour")
                for w in [w for w in cell["pending"] if w["due"] <= cell["seq"]]:
                    self.live[w["horizon"]]["hits" if fault else "false_alarms"] += 1
                    cell["pending"].remove(w)
                if len(cell["rows"]) >= MIN_HISTORY and cell["hour"] is not None:
                    matrix.append(feature_row(np.array(cell["rows"]), np.array(cell["faults"]), int(cell["hour"])))
                    owners.append((r["cell_id"], cell, fault, cell["seq"], r.get("timestamp")))
            while len(self._cells) > MAX_CELLS:
                self._cells.popitem(last=False)
            if not matrix:
                return []

            import xgboost
            data = xgboost.DMatrix(np.array(matrix), feature_names=FEATURES)
            for h, booster in self._models.items():
                limits = self.meta["horizons"][str(h)]
                for risk, (cell_id, cell, fault, seq, ts) in zip(booster.predict(data).tolist(), owners):
                    threshold = limits["threshold" if fault else "threshold_healthy"]
                    warn = risk >= threshold
                    # One warning per approaching fault, not one per reading.
                    was = cell["warnings"].get(h, False) or any(w["horizon"] == h for w in cell["pending"])
                    cell["risk"][h], cell["warnings"][h] = risk, warn
                    if warn and not fault and not was:
                        cell["pending"].append({"horizon": h, "due": seq + h})
                        started.append({"cell_id": cell_id, "horizon_readings": h, "risk": round(risk, 3),
                                        "threshold": threshold, "timestamp": ts})
        return started

    def status(self) -> Dict[str, Any]:
        with self._lock:
            cells = [{"cell_id": c, "in_fault_now": s["fault"], "readings": s["seq"],
                      "risk": {str(h): round(v, 3) for h, v in s["risk"].items()},
                      "warning": {str(h): v for h, v in s["warnings"].items()}}
                     for c, s in reversed(self._cells.items()) if s["risk"]]
            live = {str(h): dict(v) for h, v in self.live.items()}
        for v in live.values():
            n = v["hits"] + v["false_alarms"]
            v["precision"] = round(v["hits"] / n, 3) if n else None
        return {"ready": self.ready, "horizon_unit": "hourly readings", "cells": cells[:200],
                "live_since_start": live, "model": self.meta.get("horizons", {}),
                "label": "threshold rule, not confirmed trouble tickets"}


def _number(value: Optional[float], default: float) -> float:
    return float(default if value is None else value)
