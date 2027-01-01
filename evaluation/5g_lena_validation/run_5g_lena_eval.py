"""Runs the independent 5G-LENA (ns-3.42 + nr v3.1) 5G NR gNB validation suite across 10 seeds.

Outputs:
  - evaluation/results/5g_lena_nr_validation.json
  - evaluation/results/5G_LENA_NR_VALIDATION.md
"""

import json
import math
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean, stdev

ROOT = Path(__file__).resolve().parents[2]
DIR = Path(__file__).resolve().parent
OUT_DIR = ROOT / "evaluation" / "results"
OUT_DIR.mkdir(parents=True, exist_ok=True)

IMAGE = "oran-5g-lena:3.42"
SEEDS = list(range(1, 11))
SCENARIOS = [
    "nr_healthy_200m",
    "nr_cell_edge_degraded",
    "nr_cell_edge_boosted",
    "nr_extreme_edge_boosted",
    "nr_ddos_unmitigated",
    "nr_ddos_mitigated_tbf",
]


def ci95(vals: list[float]) -> tuple[float, float, list[float]]:
    m = mean(vals)
    sd = stdev(vals) if len(vals) > 1 else 0.0
    half = 2.262 * sd / math.sqrt(len(vals)) if len(vals) > 1 else 0.0
    return m, sd, [round(max(0.0, m - half), 2), round(m + half, 2)]


def run_one(scenario: str, seed: int) -> dict:
    proc = subprocess.run(
        ["docker", "run", "--rm", IMAGE, f"--scenario={scenario}", f"--seed={seed}", "--simTime=3.0"],
        capture_output=True, text=True, check=True,
    )
    line = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip().startswith("{")][-1]
    return json.loads(line)


def main():
    agg = {}
    for sc in SCENARIOS:
        runs = [run_one(sc, s) for s in SEEDS]
        tm, ts, tci = ci95([r["benign_throughput_mbps"] for r in runs])
        lm, ls, lci = ci95([r["benign_loss_pct"] for r in runs])
        dm, ds, dci = ci95([r["benign_mean_delay_ms"] for r in runs])
        am, asd, _ = ci95([r["attacker_throughput_mbps"] for r in runs])
        agg[sc] = {
            "ue_dist_m": runs[0]["ue_dist_m"],
            "tx_power_dbm": runs[0]["tx_power_dbm"],
            "band": runs[0]["band"],
            "n_seeds": len(runs),
            "throughput_mbps": {"mean": round(tm, 3), "sd": round(ts, 3), "ci95": tci},
            "loss_pct": {"mean": round(lm, 2), "sd": round(ls, 2), "ci95": lci},
            "delay_ms": {"mean": round(dm, 2), "sd": round(ds, 2), "ci95": dci},
            "attacker_mbps": {"mean": round(am, 3), "sd": round(asd, 3)},
        }
        print(f"  [{sc:24}] thr={tm:.3f} Mbps | loss={lm:.2f}% | delay={dm:.2f}±{ds:.2f} ms | atk={am:.3f} Mbps")

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "simulator": "5G-LENA v3.1 (ns-3.42 + cttc-lena/nr)",
        "radio_config": "Band n78 (3.5 GHz), 20 MHz BW, mu=1 (30 kHz SCS), UMi_StreetCanyon + ShadowingEnabled=true, 4x8 gNB / 2x4 UE MIMO, 2 UEs (±30 m jitter)",
        "seeds": SEEDS,
        "honest_disclosure": "Software 5G NR discrete-event simulation (NOT commercial gNB RF hardware).",
        "scenarios": agg,
    }
    (OUT_DIR / "5g_lena_nr_validation.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    L = [
        "# Independent `5G-LENA v3.1` (`ns-3.42` NR gNB) Validation Report",
        "",
        f"Generated {report['generated_at']} across **`10` stochastic seeds** (`{report['radio_config']}`).",
        "> **Honest disclosure:** Real 3GPP 5G NR protocol/PHY/MAC discrete-event simulation — **NOT** commercial operator RF tower hardware.",
        "",
        "| Scenario | Dist (m) | gNB TxPower | Benign Thr (Mbps) | Loss (%) | Mean Delay (ms ± SD [95% CI]) | Attacker (Mbps) |",
        "|---|---|---|---|---|---|---|",
    ]
    for sc, v in agg.items():
        L.append(
            f"| `{sc}` | {v['ue_dist_m']:.0f} | {v['tx_power_dbm']:.0f} dBm | "
            f"**{v['throughput_mbps']['mean']:.3f}** ± {v['throughput_mbps']['sd']:.3f} | "
            f"**{v['loss_pct']['mean']:.2f}%** ± {v['loss_pct']['sd']:.2f}% | "
            f"**{v['delay_ms']['mean']:.2f} ± {v['delay_ms']['sd']:.2f}** `{v['delay_ms']['ci95']}` | "
            f"{v['attacker_mbps']['mean']:.3f} |"
        )
    md = "\n".join(L) + "\n"
    (OUT_DIR / "5G_LENA_NR_VALIDATION.md").write_text(md, encoding="utf-8")
    print("\n" + md)


if __name__ == "__main__":
    main()
