"""
What the RIC actions achieve on the simulated RAN: every fault against every action.

    python evaluation/remediation_eval.py       # offline, a few seconds

The simulator turns causes (load, interference, path loss, transport delay, handover)
into KPIs, and an action only changes its own control. The strength of the faults and
of the actions are this project's own assumptions, so the numbers describe the
simulator, not a real network.
"""

import json
import random
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "digital_twin"), str(ROOT / "fastapi_app")]
import ran_simulator as sim  # noqa: E402
from rca_engine import FAILURE_MODES, classify_telecom_anomaly  # noqa: E402
from services.escalation_policy import ESCALATED_PARAMETERS  # noqa: E402
from services.ran_control import problems  # noqa: E402

EPISODES = 300


def reading(mode, action, seed, escalate=False):
    random.seed(seed)
    ran = sim.RanSimulator(clock=lambda: 0.0)
    ran.handle({"id": 1, "type": "fault", "mode": mode, "cell_id": "x"})
    if action:
        params = dict(FAILURE_MODES[action]["mitigation_action"]["parameters"])
        ran.handle({"id": 2, "type": "action", "mode": action, "cell_id": "x", "parameters": params})
    r = ran.step([], "2026-01-01T00:00:00Z")[0]
    if action and escalate and problems(r) and action in ESCALATED_PARAMETERS:
        esc = {**params, **ESCALATED_PARAMETERS[action]}
        ran.handle({"id": 3, "type": "action", "mode": action, "cell_id": "x", "parameters": esc})
        r = ran.step([], "2026-01-01T00:00:00Z")[0]
    return r


def main():
    table = {}
    escalated_table = {}
    for mode in sim.FAULTS:
        faults = [reading(mode, None, s) for s in range(EPISODES)]
        table[mode] = {"diagnosed": sum(classify_telecom_anomaly(f)["failure_mode_id"] == mode for f in faults) / EPISODES,
                       "recovered_by": {a: sum(not problems(reading(mode, a, s, escalate=False)) for s in range(EPISODES)) / EPISODES
                                        for a in sim.FAULTS}}
        escalated_table[mode] = {
            "recovered_by": {a: sum(not problems(reading(mode, a, s, escalate=True)) for s in range(EPISODES)) / EPISODES
                             for a in sim.FAULTS}
        }
    out = ROOT / "evaluation" / "results" / "remediation.json"
    out.write_text(json.dumps({"generated_at": datetime.now(timezone.utc).isoformat(), "simulated": True,
                               "data_source": "digital_twin/ran_simulator.py assumed equations",
                               "disclaimer": (
                                   "SIMULATED ONLY: fault severities and control gains are engineering "
                                   "assumptions, NOT real tower or commercial RAN measurements."
                               ),
                               "episodes_per_cell": EPISODES, "faults": table,
                               "with_stage2_escalation": escalated_table}, indent=1), encoding="utf-8")
    for mode, row in table.items():
        wrong = max(v for a, v in row["recovered_by"].items() if a != mode)
        esc_ok = escalated_table[mode]["recovered_by"][mode]
        esc_wrong = max(v for a, v in escalated_table[mode]["recovered_by"].items() if a != mode)
        print(f"{mode:16} diag {row['diagnosed']:.0%} | stage1 {row['recovered_by'][mode]:.1%} | stage2 {esc_ok:.1%} | wrong {wrong:.0%}/{esc_wrong:.0%}")


if __name__ == "__main__":
    main()
