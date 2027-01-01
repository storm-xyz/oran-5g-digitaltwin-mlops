"""
Closed-loop DECISION-MAKING simulation on simulated faults, with a no-remediation control.

Each episode: healthy readings, then one fault from digital_twin/anomaly_injector
with its own random duration. Every faulty reading goes to the live /predict;
on detection the RCA engine picks a RIC action.

  control : the fault lasts its natural duration.
  loop    : if the chosen action matches the fault, the fault ends at the next reading.

What is measured: detection rate and delay, correct-action rate, false alarms,
and the resulting fault exposure. What is ASSUMED: that the right action clears
the fault. No real RAN is involved, so this cannot prove the action's effect.

    python evaluation/selfheal_eval.py [--episodes 100]      # needs the stack up
"""

import argparse
import json
import random
import sys
from datetime import datetime, timezone

import numpy as np

from e2e_lifecycle import PROBE, ROOT, call

sys.path.insert(0, str(ROOT / "digital_twin"))
sys.path.insert(0, str(ROOT / "fastapi_app"))
from anomaly_injector import AnomalyInjector  # noqa: E402
from rca_engine import classify_telecom_anomaly  # noqa: E402

CORRECT = {"CONGESTION": "congestion", "INTERFERENCE": "interference", "HANDOVER_STORM": "call_drop_wave",
           "COVERAGE_HOLE": "coverage_hole", "HARDWARE_DRIFT": "coverage_hole"}
HEALTHY_BEFORE = 6
HORIZON = 21  # longer than the longest fault, so both arms are compared over the same window
KPI = ("dl_throughput_mbps", "latency_ms", "sinr_avg", "handover_success_rate")


def healthy(rng, cell):
    m = dict(PROBE, cell_id=cell)
    for k in ("prb_util_dl", "dl_throughput_mbps", "latency_ms", "sinr_avg", "connected_ues"):
        m[k] = m[k] * rng.uniform(0.93, 1.07)
    m["connected_ues"] = int(m["connected_ues"])
    return m


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--episodes", type=int, default=100)
    ap.add_argument("--seed", type=int, default=1000, help="offset of the per-episode seeds")
    a = ap.parse_args()
    injector = AnomalyInjector(0.0)
    episodes = []
    for n in range(a.episodes):
        rng = random.Random(a.seed + n)
        random.seed(a.seed + n)  # the injector uses the global generator
        fault = injector.anomaly_types[n % len(injector.anomaly_types)]
        duration = rng.randint(5, 20)
        cell = f"selfheal_{n}"
        ep = {"fault": fault, "duration": duration, "false_alarms": 0, "detected_at": None,
              "action": None, "first_action": None, "cleared_at": None}
        faulty, before = [], []
        for _ in range(HEALTHY_BEFORE):
            m = healthy(rng, cell)
            before.append({k: m[k] for k in KPI})
            ep["false_alarms"] += bool(call("/predict", m)[1]["is_anomaly"])
        for step in range(duration):
            m = healthy(rng, cell)
            injector._apply_anomaly(fault, m, step / duration)
            m["connected_ues"] = int(m["connected_ues"])
            body = {k: v for k, v in m.items() if k not in ("is_anomaly", "anomaly_type")}
            status, result = call("/predict", body)
            assert status == 200, status
            faulty.append({k: m[k] for k in KPI})
            if result["is_anomaly"]:
                if ep["detected_at"] is None:
                    ep["detected_at"] = step
                contribs = (result.get("root_cause") or {}).get("contributions")
                mode = classify_telecom_anomaly(body, contribs)["failure_mode_id"]
                ep["first_action"] = ep["first_action"] or mode
                if mode == CORRECT[fault]:
                    ep["action"], ep["cleared_at"] = mode, step + 1
                    break
        # exposure: faulty readings the cell lived through under each arm
        ep["exposure_control"] = duration
        ep["exposure_loop"] = len(faulty)
        # Full-window KPIs per arm. Control keeps the fault for its whole duration.
        control = list(faulty)
        for step in range(len(faulty), duration):
            m = healthy(rng, cell)
            injector._apply_anomaly(fault, m, step / duration)
            control.append({k: m[k] for k in KPI})
        recovered = [{k: v for k, v in healthy(rng, cell).items() if k in KPI} for _ in range(HORIZON)]
        mean = lambda rows: {k: float(np.mean([r[k] for r in rows])) for k in KPI}
        ep["kpis"] = {"before": mean(before), "during_fault": mean(control), "after_fault": mean(recovered),
                      "window_control": mean((control + recovered)[:HORIZON]),
                      "window_loop": mean((faulty + recovered)[:HORIZON])}
        episodes.append(ep)

    def summary(group):
        detected = [e for e in group if e["detected_at"] is not None]
        fixed = [e for e in group if e["cleared_at"] is not None]
        return {"episodes": len(group), "detected": len(detected),
                "mean_detection_delay_readings": float(np.mean([e["detected_at"] for e in detected])) if detected else None,
                "first_action_correct": sum(e["first_action"] == CORRECT[e["fault"]] for e in group),
                "eventually_correct_action": len(fixed),
                "mean_kpis": {stage: {k: float(np.mean([e["kpis"][stage][k] for e in group])) for k in KPI}
                              for stage in group[0]["kpis"]},
                "mean_exposure_control": float(np.mean([e["exposure_control"] for e in group])),
                "mean_exposure_loop": float(np.mean([e["exposure_loop"] for e in group]))}

    report = {"generated_at": datetime.now(timezone.utc).isoformat(), "simulated": True,
              "model_version": call("/model/info")[1].get("model_version"),
              "healthy_readings": a.episodes * HEALTHY_BEFORE,
              "false_alarms": sum(e["false_alarms"] for e in episodes),
              "overall": summary(episodes),
              "by_fault": {f: summary([e for e in episodes if e["fault"] == f]) for f in injector.anomaly_types},
              "episodes": episodes}
    out = ROOT / "evaluation" / "results" / "selfheal.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "episodes"}, indent=2))


if __name__ == "__main__":
    main()
