"""Runs the TRUE mid-simulation closed-loop ns-3.41 recovery time-series (10 seeds).

Inside ONE continuous 8.0-second simulation:
  t=[0.5, 2.5): Benign baseline
  t=[2.5, 5.0): 24 Mbps bursty DDoS flood spikes benign delay
  t=5.0s:       Closed-loop xApp steers attacker IP route from Path A (50 Mbps)
                onto Path B (1.5 Mbps + TbfQueueDisc scrubber) MID-RUN!
  t=[5.0, 8.0): Delay recovers live inside the same simulation!
Compares against unmitigated control (--mitigate=0) across 10 stochastic seeds.

Outputs:
  - evaluation/results/ns3_mid_sim_closedloop.json
  - evaluation/results/NS3_MID_SIM_CLOSEDLOOP.md
"""

import json
import math
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean, stdev

ROOT = Path(__file__).resolve().parents[2]
NS3_DIR = Path(__file__).resolve().parent
OUT_DIR = ROOT / "evaluation" / "results"
OUT_DIR.mkdir(parents=True, exist_ok=True)
IMAGE = "oran-ns3-eval:3.41"
SEEDS = list(range(1, 11))


def run_one(seed: int, mitigate: bool) -> dict:
    proc = subprocess.run(
        ["docker", "run", "--rm", "--entrypoint", "/sim/oran_mid_sim_closedloop", IMAGE,
         f"--seed={seed}", f"--mitigate={1 if mitigate else 0}", "--trigger=5.0"],
        capture_output=True, text=True, check=True,
    )
    line = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip().startswith("{")][-1]
    return json.loads(line)


def agg_bins(runs: list[dict]) -> list[dict]:
    n_bins = len(runs[0]["bins"])
    out = []
    for b in range(n_bins):
        delays = [r["bins"][b]["benign_delay_ms"] for r in runs]
        atks = [r["bins"][b]["attacker_mbps"] for r in runs]
        dm, ds = mean(delays), stdev(delays)
        am, a_s = mean(atks), stdev(atks)
        half = 2.262 * ds / math.sqrt(len(delays))
        out.append({
            "t_start": runs[0]["bins"][b]["t_start"],
            "t_end": runs[0]["bins"][b]["t_end"],
            "delay_mean_ms": round(dm, 2),
            "delay_sd_ms": round(ds, 2),
            "delay_ci95": [round(max(0.0, dm - half), 2), round(dm + half, 2)],
            "attacker_mean_mbps": round(am, 3),
            "attacker_sd_mbps": round(a_s, 3),
        })
    return out


def main():
    print(f"Rebuilding {IMAGE} with oran_mid_sim_closedloop...")
    subprocess.run(["docker", "build", "-t", IMAGE, str(NS3_DIR)], check=True)
    mit_runs = [run_one(s, True) for s in SEEDS]
    ctl_runs = [run_one(s, False) for s in SEEDS]
    mit_bins = agg_bins(mit_runs)
    ctl_bins = agg_bins(ctl_runs)

    # Phase averages: baseline [1.0..2.5), attack [3.0..5.0), recovered [5.5..8.0)
    def phase_avg(bins, lo, hi, key):
        return round(mean(b[key] for b in bins if b["t_start"] >= lo and b["t_end"] <= hi), 2)

    summary = {
        "baseline_1_0_to_2_5s_delay_ms": phase_avg(mit_bins, 1.0, 2.5, "delay_mean_ms"),
        "attack_3_0_to_5_0s_delay_ms": phase_avg(mit_bins, 3.0, 5.0, "delay_mean_ms"),
        "post_trigger_mitigated_5_5_to_8_0s_delay_ms": phase_avg(mit_bins, 5.5, 8.0, "delay_mean_ms"),
        "post_trigger_unmitigated_5_5_to_8_0s_delay_ms": phase_avg(ctl_bins, 5.5, 8.0, "delay_mean_ms"),
        "attack_attacker_mbps": phase_avg(mit_bins, 3.0, 5.0, "attacker_mean_mbps"),
        "post_trigger_mitigated_attacker_mbps": phase_avg(mit_bins, 5.5, 8.0, "attacker_mean_mbps"),
        "post_trigger_unmitigated_attacker_mbps": phase_avg(ctl_bins, 5.5, 8.0, "attacker_mean_mbps"),
    }
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "simulator": "ns-3.41 dynamic mid-simulation route steering onto 1.5 Mbps TbfQueueDisc scrubber",
        "seeds": SEEDS,
        "trigger_time_s": 5.0,
        "summary": summary,
        "mitigated_bins": mit_bins,
        "unmitigated_bins": ctl_bins,
    }
    (OUT_DIR / "ns3_mid_sim_closedloop.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    L = [
        "# True Mid-Simulation Closed-Loop `ns-3.41` Recovery Time-Series",
        "",
        f"Generated {report['generated_at']} across **`10` stochastic seeds**.",
        "- `t = [0.5, 2.5) s`: Benign baseline · `t = [2.5, 5.0) s`: 24 Mbps bursty DDoS flood · **`t = 5.0 s`: attacker IP route steered from `50 Mbps` Path A to `1.5 Mbps` `TbfQueueDisc` scrubbing Path B mid-run!**",
        "",
        "## Phase Summary",
        f"- Baseline `[1.0–2.5s]` benign delay: **`{summary['baseline_1_0_to_2_5s_delay_ms']} ms`**",
        f"- During attack `[3.0–5.0s]` benign delay: **`{summary['attack_3_0_to_5_0s_delay_ms']} ms`** (attacker `{summary['attack_attacker_mbps']} Mbps`)",
        f"- **After mid-run mitigation `[5.5–8.0s]`:** **`{summary['post_trigger_mitigated_5_5_to_8_0s_delay_ms']} ms`** (attacker `{summary['post_trigger_mitigated_attacker_mbps']} Mbps`)",
        f"- Unmitigated control `[5.5–8.0s]`: **`{summary['post_trigger_unmitigated_5_5_to_8_0s_delay_ms']} ms`** (attacker `{summary['post_trigger_unmitigated_attacker_mbps']} Mbps`)",
        "",
        "## Per-0.5s Time-Series (Mean ± SD across 10 seeds)",
        "| Window (s) | Mitigated Delay (ms) | Unmitigated Delay (ms) | Mitigated Attacker (Mbps) | Unmitigated Attacker (Mbps) |",
        "|---|---|---|---|---|",
    ]
    for mb, cb in zip(mit_bins, ctl_bins):
        if mb["t_start"] < 0.5:
            continue
        L.append(
            f"| `{mb['t_start']:.1f}–{mb['t_end']:.1f}` | **{mb['delay_mean_ms']:.2f} ± {mb['delay_sd_ms']:.2f}** | "
            f"{cb['delay_mean_ms']:.2f} ± {cb['delay_sd_ms']:.2f} | "
            f"{mb['attacker_mean_mbps']:.3f} | {cb['attacker_mean_mbps']:.3f} |"
        )
    md = "\n".join(L) + "\n"
    (OUT_DIR / "NS3_MID_SIM_CLOSEDLOOP.md").write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
