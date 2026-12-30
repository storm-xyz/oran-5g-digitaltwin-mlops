"""
Network State Forecaster
=========================
Per-cell estimate of the next reading: the mean of that cell's last 6 readings.

Chosen on measurement, not taste: in evaluation/results/FORECAST.md (real hourly
KPIs) the 6-reading mean or persistence beat a linear trend for every KPI and
horizon. Horizons are counted in readings, not minutes: minute-level accuracy
cannot be validated on hourly data.
"""

import logging
import threading
import numpy as np
import pandas as pd
from collections import OrderedDict, deque
from datetime import datetime, timezone
from typing import Optional, Dict, Any

logger = logging.getLogger(__name__)

# KPIs to forecast
FORECAST_KPIS = [
    'prb_util_dl', 'prb_util_ul', 'cqi_avg', 'rsrp_avg', 'sinr_avg',
    'connected_ues', 'dl_throughput_mbps', 'ul_throughput_mbps',
    'latency_ms', 'packet_loss_rate', 'kpi_dcr', 'kpi_rrc_sr',
]

# Physical bounds for each KPI (to clip extrapolations)
KPI_BOUNDS = {
    'prb_util_dl':        (0, 100),
    'prb_util_ul':        (0, 100),
    'cqi_avg':            (1, 15),
    'rsrp_avg':           (-140, -44),
    'sinr_avg':           (-10, 35),
    'connected_ues':      (0, 1000),
    'dl_throughput_mbps': (0, 500),
    'ul_throughput_mbps': (0, 100),
    'latency_ms':         (0, 500),
    'packet_loss_rate':   (0, 100),
    'kpi_dcr':            (0, 100),
    'kpi_rrc_sr':         (0, 100),
}

WINDOW = 6
MAX_CELLS = 2000


class NetworkForecaster:
    """Keeps a short KPI history per cell and estimates each cell's next reading."""

    def __init__(self, window: int = WINDOW):
        self._window = window
        self._cells: "OrderedDict[str, deque]" = OrderedDict()  # least recently updated first
        self._lock = threading.Lock()

    def add_metrics(self, metrics: Dict[str, Any]) -> None:
        """Add one reading to its cell's history."""
        cell_id = str(metrics.get('cell_id', 'unknown'))
        entry = {k: float(metrics[k]) for k in FORECAST_KPIS if metrics.get(k) is not None}
        with self._lock:
            self._cells.setdefault(cell_id, deque(maxlen=self._window)).append(entry)
            self._cells.move_to_end(cell_id)
            while len(self._cells) > MAX_CELLS:
                self._cells.popitem(last=False)

    def forecast(self, model_manager: Any = None, cell_id: Optional[str] = None) -> Dict[str, Any]:
        """Forecast for `cell_id`, or for the most recently updated cell with a full window."""
        with self._lock:
            if cell_id is None:
                cell_id = next((c for c in reversed(self._cells) if len(self._cells[c]) >= self._window), None)
            history = list(self._cells.get(cell_id, ()))

        if len(history) < self._window:
            return {
                'status': 'insufficient_data',
                'objective': 'hourly_next_reading_forecast',
                'horizon_unit': 'hourly_reading',
                'message': f'Need {self._window} readings for one cell, have {len(history)}',
                'cell_id': cell_id,
                'horizons': [],
                'buffer_size': len(history),
            }

        df = pd.DataFrame(history)
        projected, trends = {}, {}
        for kpi in df.columns:
            values = df[kpi].dropna().to_numpy()
            if not len(values):
                continue
            lo, hi = KPI_BOUNDS.get(kpi, (-1e6, 1e6))
            projected[kpi] = round(float(np.clip(values.mean(), lo, hi)), 2)
            # informational only; the projection does not extrapolate it
            trends[kpi] = round(float(np.polyfit(np.arange(len(values)), values, 1)[0]), 4) if len(values) > 1 else 0.0

        risk_level, risk_reasons = self._assess_risk(projected)
        anomaly_prediction = None
        if model_manager is not None and model_manager.is_loaded:
            anomaly_prediction = self._predict_anomaly(model_manager, projected)
            if anomaly_prediction and anomaly_prediction.get('is_anomaly'):
                prob = anomaly_prediction.get('anomaly_probability', 0.0)
                if prob >= 0.90 and risk_level in ('normal', 'low', 'medium'):
                    risk_level = 'high'
                elif prob >= 0.70 and risk_level in ('normal', 'low'):
                    risk_level = 'medium'
                if risk_reasons == ['All KPIs projected within normal range']:
                    risk_reasons = [f"ML model projects {prob:.0%} anomaly probability"]
                else:
                    risk_reasons.append(f"ML model projects {prob:.0%} anomaly probability")

        return {
            'status': 'ok',
            'objective': 'hourly_next_reading_forecast',
            'horizon_unit': 'hourly_reading',
            'generated_at': datetime.now(timezone.utc).isoformat(),
            'cell_id': cell_id,
            'method': f'mean of last {self._window} hourly readings',
            'data_points_used': len(history),
            'horizons': [{
                'horizon_steps': 1,
                'horizon_hours': 1,
                'horizon_unit': 'hourly_reading',
                'projected_kpis': projected,
                'trends_per_reading': trends,
                'risk_level': risk_level,
                'risk_reasons': risk_reasons,
                'anomaly_prediction': anomaly_prediction,
            }],
        }

    # ------------------------------------------------------------------
    # Risk assessment based on projected KPI thresholds
    # ------------------------------------------------------------------

    @staticmethod
    def _assess_risk(projected: Dict[str, float]) -> tuple:
        """Assess risk level (low/medium/high/critical) from projected KPIs."""
        reasons = []

        prb = projected.get('prb_util_dl', 0)
        if prb > 90:
            reasons.append(f"PRB utilization projected at {prb:.1f}% (congestion)")
        elif prb > 75:
            reasons.append(f"PRB utilization trending high at {prb:.1f}%")

        sinr = projected.get('sinr_avg', 20)
        if sinr < 5:
            reasons.append(f"SINR projected to drop to {sinr:.1f} dB (poor quality)")
        elif sinr < 10:
            reasons.append(f"SINR trending low at {sinr:.1f} dB")

        latency = projected.get('latency_ms', 0)
        if latency > 80:
            reasons.append(f"Latency projected at {latency:.1f} ms (degraded)")
        elif latency > 40:
            reasons.append(f"Latency trending up to {latency:.1f} ms")

        dcr = projected.get('kpi_dcr', 0)
        if dcr > 0.05:
            reasons.append(f"Call drop rate projected at {dcr:.3f}%")

        packet_loss = projected.get('packet_loss_rate', 0)
        if packet_loss > 2:
            reasons.append(f"Packet loss projected at {packet_loss:.1f}%")

        # Determine overall risk
        critical_count = sum(1 for r in reasons if 'congestion' in r or 'poor' in r or 'degraded' in r)
        warning_count = len(reasons) - critical_count

        if critical_count >= 2:
            risk = 'critical'
        elif critical_count >= 1:
            risk = 'high'
        elif warning_count >= 2:
            risk = 'medium'
        elif warning_count >= 1:
            risk = 'low'
        else:
            risk = 'normal'
            reasons = ['All KPIs projected within normal range']

        return risk, reasons

    # ------------------------------------------------------------------
    # Anomaly prediction on projected features
    # ------------------------------------------------------------------

    @staticmethod
    def _predict_anomaly(model_manager: Any, projected: Dict[str, float]) -> Optional[Dict]:
        """Run the anomaly model on projected features."""
        try:
            from schemas import CellMetricsInput

            # Build a CellMetricsInput from projected KPIs
            input_data = CellMetricsInput(
                cell_id="forecast_projected",
                gnb_id="forecast",
                **{k: v for k, v in projected.items() if k != 'connected_ues'},
                connected_ues=int(projected.get('connected_ues', 50)),
            )

            df = pd.DataFrame([input_data.model_dump()])
            predictions, probabilities = model_manager.predict_df(df)

            is_anomaly = bool(predictions[0])
            if probabilities.ndim == 2 and probabilities.shape[1] >= 2:
                prob = float(probabilities[0][1])
            else:
                prob = float(probabilities[0])

            return {
                'is_anomaly': is_anomaly,
                'anomaly_probability': round(prob, 4),
            }
        except Exception as e:
            logger.debug(f"Forecast anomaly prediction failed: {e}")
            return None
