"""
Network topology built from the cells that are actually reporting.
"""

from fastapi import APIRouter
from core.state import latest_metrics_store, state_lock
from rca_engine import reading

router = APIRouter(tags=["Topology & Visualizations"])


def _is_degraded(m: dict) -> bool:
    return (
        reading(m, "prb_util_dl", 0) > 85 or
        reading(m, "sinr_avg", 18) < 8 or
        reading(m, "latency_ms", 10) > 50 or
        reading(m, "kpi_dcr", 0) > 0.05
    )


@router.get('/api/network/topology')
async def get_topology():
    """
    Sites and cells seen in the last 10 minutes, grouped by base station.
    The dataset has no coordinates, bands or antenna data, so none are returned;
    azimuths only spread the cells of a site evenly for drawing.
    """
    with state_lock:
        readings = dict(latest_metrics_store)
    sites = {}
    for cell_id, m in readings.items():
        sites.setdefault(m.get("gnb_id") or "unknown", []).append((cell_id, m))

    gnbs = []
    for gnb_id, cells in sites.items():
        gnbs.append({
            "gnb_id": gnb_id,
            "cells": [{
                "cell_id": cell_id,
                "azimuth_deg": round(360 * i / len(cells)),
                "status": "anomaly_critical" if _is_degraded(m) else "optimal",
                "live_metrics": m,
            } for i, (cell_id, m) in enumerate(cells)],
        })
    return {"gnbs": gnbs, "total_gnbs": len(gnbs), "total_cells": len(readings),
            "source": "live_readings", "layout": "schematic"}
