"""
Command channel between the RIC side (this API) and the simulated RAN in the twin,
and the measurement of what a command did to the readings that follow it.
"""

import statistics
import threading
import time
from collections import OrderedDict, deque
from typing import Any, Dict, List, Optional

from rca_engine import reading

KPIS = ("sinr_avg", "prb_util_dl", "dl_throughput_mbps", "latency_ms", "rsrp_avg", "packet_loss_rate",
        "handover_success_rate", "kpi_dcr", "kpi_rrc_sr", "cell_availability")
CELLS, PER_CELL = 2000, 12

_lock = threading.Lock()
_commands: deque = deque(maxlen=200)
_last_id = 0
_last_poll = 0.0
_readings: "OrderedDict[str, deque]" = OrderedDict()  # cell -> (last command id seen by the RAN, reading)


def send_command(kind: str, cell_id: str, mode: Optional[str] = None, gnb_id: Optional[str] = None,
                 parameters: Optional[Dict[str, Any]] = None) -> int:
    global _last_id
    with _lock:
        _last_id = max(_last_id + 1, time.time_ns() // 1_000_000)  # keeps growing across restarts
        _commands.append({"id": _last_id, "type": kind, "cell_id": cell_id, "mode": mode, "gnb_id": gnb_id,
                          "parameters": parameters or {}})
        return _last_id


def commands_after(after: int) -> Dict[str, Any]:
    global _last_poll
    with _lock:
        _last_poll = time.monotonic()
        commands = [] if after < 0 else [c for c in _commands if c["id"] > after]
        return {"commands": commands, "last_id": max(_last_id, after, 0)}


def ran_attached() -> bool:
    return _last_poll > 0 and time.monotonic() - _last_poll < 10


def note_reading(metrics: Dict[str, Any], command_id: Optional[int]) -> None:
    with _lock:
        _readings.setdefault(metrics["cell_id"], deque(maxlen=PER_CELL)).append((command_id or 0, metrics))
        _readings.move_to_end(metrics["cell_id"])
        while len(_readings) > CELLS:
            _readings.popitem(last=False)


def readings_around(cell_id: str, command_id: int) -> tuple:
    """(readings before the command took effect, readings after)."""
    with _lock:
        rows = list(_readings.get(cell_id, ()))
    return [m for c, m in rows if c < command_id], [m for c, m in rows if c >= command_id]


def summary(rows: List[Dict[str, Any]]) -> Dict[str, float]:
    return {k: round(statistics.median(float(r[k]) for r in rows), 2) for k in KPIS if rows and all(r.get(k) is not None for r in rows)}


def problems(m: Dict[str, float]) -> List[str]:
    """KPIs still outside the operating limits; empty means the cell recovered."""
    limits = (("prb_util_dl", 85, 1, 0), ("latency_ms", 50, 1, 0), ("kpi_dcr", 0.05, 1, 0), ("sinr_avg", 5, -1, 18),
              ("rsrp_avg", -110, -1, -85), ("handover_success_rate", 95, -1, 100), ("kpi_rrc_sr", 99, -1, 100),
              ("cell_availability", 99, -1, 100))
    return [k for k, limit, sign, default in limits if sign * (reading(m, k, default) - limit) > 0]
