"""Single source of truth for Near-RT RIC Stage-2 escalation parameters.

Dependency-free so both FastAPI services and offline evaluation scripts
(evaluation/remediation_eval.py) import it without pulling in pandas/ML stacks.
Values are kept strictly within the actuator caps in digital_twin/ran_simulator.py
(offload <= 0.50, tilt -> icic_db <= 12.0, power_boost + 5*ret_tilt -> power_db <= 12.0).
"""

ESCALATED_PARAMETERS = {
    "congestion": {"offload_ratio": 0.50},
    "interference": {"tilt_adjustment_deg": 5.0},
    "coverage_hole": {"power_boost_db": 6.0, "ret_tilt_deg": 1.5},
}
