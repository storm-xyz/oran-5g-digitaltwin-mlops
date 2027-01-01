"""
A small radio-access model that executes the RIC's actions inside the twin.

A fault changes physical causes (offered load, interference, path loss,
transport delay, handover offset), an action changes controls (offload, ICIC,
transmit power, priority queue, handover margin), and the KPIs are computed from
both through link adaptation and queueing. So a wrong action does not help, and
the right one can be too weak for a severe fault.

This is a simulation: the fault severities and control gains are engineering
assumptions, not measurements from a real network.
"""

import math
import random
import time
from typing import Any, Dict, List, Optional

FAULT_SECONDS = 180          # a fault left alone clears by itself after this
LINGER_SECONDS = 20          # keep reporting a scenario-only cell a little after it recovers

FAULTS = {                   # physical cause, severity range
    "congestion": ("load", 2.1, 3.0),              # times the normal traffic
    "interference": ("interference_db", 14.0, 23.0),
    "coverage_hole": ("path_loss_db", 28.0, 40.0),
    "latency_storm": ("transport_ms", 70.0, 130.0),
    "call_drop_wave": ("handover_offset_db", 4.0, 8.0),
}
FROM_INJECTOR = {"CONGESTION": "congestion", "INTERFERENCE": "interference", "HANDOVER_STORM": "call_drop_wave",
                 "COVERAGE_HOLE": "coverage_hole", "HARDWARE_DRIFT": "coverage_hole"}
NOMINAL = {
    "prb_util_dl": 45.0, "prb_util_ul": 25.0, "cqi_avg": 12.0, "rsrp_avg": -85.0, "rsrq_avg": -9.0,
    "sinr_avg": 18.0, "connected_ues": 120, "dl_throughput_mbps": 48.0, "ul_throughput_mbps": 6.5,
    "latency_ms": 12.0, "packet_loss_rate": 0.0, "handover_success_rate": 99.5, "kpi_rrc_sr": 99.8,
    "kpi_dcr": 0.0, "kpi_erab_sr": 99.8, "cell_availability": 100.0, "csfb_sr": 100.0,
    "kpi_hosr_inter_freq": 100.0, "kpi_hosr_inter_rat": 100.0,
}


def _efficiency(sinr_db: float) -> float:
    """Spectral efficiency (bit/s/Hz): 75 % of Shannon, capped at 64-QAM."""
    return max(0.05, min(5.55, 0.75 * math.log2(1 + 10 ** (sinr_db / 10))))


def _queue_ms(rho: float) -> float:
    return 2.0 * rho / (1 - min(rho, 0.98))


def _clip(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def apply_physics(m: Dict[str, Any], cause: Dict[str, float], control: Dict[str, float]) -> None:
    """Rewrites the KPIs of one reading for the given causes and controls."""
    interference = max(0.0, cause.get("interference_db", 0.0) - control.get("icic_db", 0.0))
    loss_db = max(0.0, cause.get("path_loss_db", 0.0) - control.get("power_db", 0.0))
    offset = cause.get("handover_offset_db", 0.0) * (1 - control.get("handover_fix", 0.0))
    transport = cause.get("transport_ms", 0.0) * (1 - control.get("priority", 0.0))

    sinr0, prb0, traffic0 = m["sinr_avg"], max(5.0, m["prb_util_dl"]), max(0.1, m["dl_throughput_mbps"])
    sinr = _clip(sinr0 - interference - 0.4 * loss_db, -10.0, 35.0)
    capacity = traffic0 / (prb0 / 100) * _efficiency(sinr) / _efficiency(sinr0)
    if control.get("icic_db"):
        capacity *= 0.9  # coordination leaves some resource blocks empty
    kept = 1 - control.get("offload", 0.0)
    demand = traffic0 * cause.get("load", 1.0) * kept
    rho0 = prb0 / 100
    if cause.get("load", 1.0) == 1.0:
        # Ordinary traffic is elastic (TCP, video rate adaptation): on a worse radio link
        # it slows down instead of filling the queue. Only a crowd overloads the cell.
        demand = min(demand, max(rho0, 0.78) * capacity)
    rho = demand / capacity

    m["sinr_avg"] = round(sinr, 1)
    m["cqi_avg"] = round(_clip((sinr + 6.7) / 2.0, 1.0, 15.0) if interference or loss_db else m["cqi_avg"], 1)
    m["rsrp_avg"] = round(_clip(m["rsrp_avg"] - loss_db, -140.0, -44.0), 1)
    m["rsrq_avg"] = round(_clip(m["rsrq_avg"] - 0.4 * interference - 0.25 * loss_db, -20.0, -3.0), 1)
    m["prb_util_dl"] = round(_clip(100 * rho, 1.0, 99.0), 2)
    m["prb_util_ul"] = round(_clip(m["prb_util_ul"] * cause.get("load", 1.0) * kept, 1.0, 99.0), 2)
    m["dl_throughput_mbps"] = round(min(demand, 0.97 * capacity), 2)
    m["connected_ues"] = int(_clip(m["connected_ues"] * cause.get("load", 1.0) * kept, 0, 1000))
    m["latency_ms"] = round(m["latency_ms"] + max(0.0, _queue_ms(rho) - _queue_ms(rho0)) + transport, 1)
    m["packet_loss_rate"] = round(_clip(m["packet_loss_rate"] + 20 * max(0.0, rho - 1) + 0.6 * max(0.0, 5 - sinr)
                                        + 0.05 * transport, 0.0, 100.0), 4)
    m["handover_success_rate"] = round(_clip(m["handover_success_rate"] - 1.2 * max(0.0, 5 - sinr) - 2.6 * offset, 0, 100), 2)
    m["kpi_dcr"] = round(_clip(m["kpi_dcr"] + 0.6 * max(0.0, offset - 0.5) + 0.012 * max(0.0, 2 - sinr), 0, 100), 4)
    m["kpi_rrc_sr"] = round(_clip(m["kpi_rrc_sr"] - 1.1 * max(0.0, offset - 0.5) - 0.15 * max(0.0, 2 - sinr), 0, 100), 3)


def control_from(mode: str, p: Dict[str, Any]) -> Dict[str, float]:
    """What an action of the RIC playbook changes in the cell, from its own parameters."""
    def num(key: str, default: float) -> float:
        try:
            return abs(float(p.get(key, default)))
        except (TypeError, ValueError):
            return default
    return {
        "congestion": lambda: {"offload": min(0.5, num("offload_ratio", 0.30))},
        "interference": lambda: {"icic_db": min(12.0, 7.0 + num("tilt_adjustment_deg", 1.5))},
        "coverage_hole": lambda: {"power_db": min(12.0, num("power_boost_db", 3.0) + 5.0 * num("ret_tilt_deg", 1.0))},
        "latency_storm": lambda: {"priority": 0.9},
        "call_drop_wave": lambda: {"handover_fix": 0.95},
    }[mode]()


class RanSimulator:
    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self.cells: Dict[str, Dict[str, Any]] = {}

    def handle(self, command: Dict[str, Any]) -> None:
        now, cell_id = self._clock(), command["cell_id"]
        cell = self.cells.setdefault(cell_id, {"gnb_id": command.get("gnb_id") or "unknown", "cause": {}, "mode": None,
                                               "control": {}, "until": now + FAULT_SECONDS, "last_live": -1e9})
        cell["last_command_id"] = command["id"]
        if command["type"] == "fault" and command.get("mode") in FAULTS:
            name, low, high = FAULTS[command["mode"]]
            cell.update(cause={name: random.uniform(low, high)}, mode=command["mode"], control={},
                        until=now + FAULT_SECONDS)
        elif command["type"] == "action" and command.get("mode") in FAULTS:
            cell["control"].update(control_from(command["mode"], command.get("parameters") or {}))
            cell["until"] = max(cell["until"], now + 60)
        elif command["type"] == "reset":
            cell["control"] = {}

    def adopt(self, cell_id: str, injected_type: Optional[str], gnb_id: str) -> None:
        """An action arrived for a cell with a randomly injected fault: simulate that fault's cause."""
        mode = FROM_INJECTOR.get(injected_type or "")
        cell = self.cells.get(cell_id)
        if mode and cell and not cell["cause"]:
            name, low, high = FAULTS[mode]
            cell.update(cause={name: random.uniform(low, high)}, mode=mode, gnb_id=gnb_id)

    def step(self, readings: List[Dict[str, Any]], timestamp: str) -> List[Dict[str, Any]]:
        """Applies the simulated state to this tick and adds the cells only a scenario refers to."""
        now = self._clock()
        for cell_id in [c for c, s in self.cells.items() if now > s["until"] + LINGER_SECONDS]:
            del self.cells[cell_id]
        out = list(readings)
        for m in readings:
            if m["cell_id"] in self.cells:
                self.cells[m["cell_id"]]["last_live"] = now
        for cell_id, cell in self.cells.items():
            if now - cell["last_live"] > 10:
                m = {k: v * random.uniform(0.96, 1.04) if k in ("prb_util_dl", "prb_util_ul", "sinr_avg", "latency_ms",
                                                              "dl_throughput_mbps", "connected_ues") else v
                     for k, v in NOMINAL.items()}
                m.update(cell_id=cell_id, gnb_id=cell["gnb_id"], timestamp=timestamp, source_hour=None,
                         connected_ues=int(m["connected_ues"]), is_anomaly=False, anomaly_type=None, simulated_cell=True)
                out.append(m)
        for m in out:
            cell = self.cells.get(m["cell_id"])
            if not cell:
                continue
            m["ran_command_id"] = cell["last_command_id"]
            if now > cell["until"]:
                continue
            apply_physics(m, cell["cause"], cell["control"])
            if cell["cause"]:
                m["is_anomaly"] = is_degraded(m)
                m["anomaly_type"] = f"SIM_{cell['mode'].upper()}" if m["is_anomaly"] else None
        return out


def is_degraded(m: Dict[str, Any]) -> bool:
    return bool(m["kpi_dcr"] > 0.05 or m["kpi_rrc_sr"] < 99.0 or m["cell_availability"] < 99.0
                or m["handover_success_rate"] < 95.0 or m["prb_util_dl"] > 85 or m["sinr_avg"] < 5
                or m["rsrp_avg"] < -110 or m["latency_ms"] > 50)
