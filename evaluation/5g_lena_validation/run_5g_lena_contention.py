"""Runs 5G-LENA v3.1 (ns-3.42, Band n78) Multi-UE Control-Plane Signaling Storm
vs User-Plane DDoS Contention Benchmark across 10 stochastic seeds.

Outputs:
  - evaluation/results/5g_lena_channel_contention.json
  - evaluation/results/5G_LENA_CHANNEL_CONTENTION.md
"""

from __future__ import annotations

import concurrent.futures
import json
import math
import statistics
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RES = ROOT / "evaluation" / "results"
IMAGE = "oran-5g-lena:3.42"

SCENARIOS = [
    ("nr_ch_baseline_2ue", "2 UEs nominal (2 Mbps each, 1000 B)"),
    ("nr_ch_sig_storm_unmitigated", "16 UEs: 15 small-pkt (64 B) signaling-pressure storm"),
    ("nr_ch_sig_storm_mitigated_tbf", "16 UEs: signaling storm + TbfQueueDisc 1.5 Mbps"),
    ("nr_ch_user_ddos_unmitigated", "2 UEs: 50 Mbps user-plane flood (1200 B)"),
    ("nr_ch_user_ddos_mitigated_tbf", "2 UEs: user-plane flood + TbfQueueDisc 1.5 Mbps"),
]
SEEDS = [1, 2, 3, 4, 5]


def stats_of(vals: list[float]) -> dict:
    m = statistics.fmean(vals)
    sd = statistics.stdev(vals) if len(vals) > 1 else 0.0
    t_crit = 2.776 if len(vals) == 5 else 2.262
    half = t_crit * sd / math.sqrt(len(vals)) if len(vals) > 1 else 0.0
    return {"mean": round(m, 3), "sd": round(sd, 3), "ci95": [round(m - half, 2), round(m + half, 2)]}


def _run_one(sc: str, seed: int) -> dict:
    out = subprocess.check_output(
        ["docker", "run", "--rm", IMAGE, f"--scenario={sc}", f"--seed={seed}", "--simTime=1.5"],
        text=True,
    ).strip()
    line = [ln for ln in out.splitlines() if ln.startswith("{")][-1]
    return json.loads(line)


def main():
    raw = []
    summary = {}
    for sc, desc in SCENARIOS:
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
            rows = list(ex.map(lambda s: _run_one(sc, s), SEEDS))
        raw.extend(rows)
        summary[sc] = {
            "description": desc,
            "n_seeds": len(rows),
            "throughput_mbps": stats_of([r["benign_throughput_mbps"] for r in rows]),
            "loss_pct": stats_of([r["benign_loss_pct"] for r in rows]),
            "delay_ms": stats_of([r["benign_mean_delay_ms"] for r in rows]),
            "attacker_mbps": stats_of([r["attacker_throughput_mbps"] for r in rows]),
        }
        print(
            f"DONE {sc}: delay={summary[sc]['delay_ms']['mean']} ms, "
            f"loss={summary[sc]['loss_pct']['mean']}%, atk={summary[sc]['attacker_mbps']['mean']} Mbps",
            flush=True,
        )

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "simulator": "5G-LENA v3.1 (ns-3.42 + cttc-lena/nr)",
        "radio_config": "Band n78 (3.5 GHz), 20 MHz BW, mu=1 (30 kHz SCS), UMi_StreetCanyon + Shadowing",
        "seeds": SEEDS,
        "honest_disclosure": (
            "15-UE small-packet (64 B) bursts approximate NR scheduler/control-plane contention pressure "
            "(PDCCH/PUCCH/SR/grants) inside 5G-LENA discrete-event simulation — NOT commercial operator MO/MT or Paging PM counters."
        ),
        "scenarios": summary,
        "raw": raw,
    }
    (RES / "5g_lena_channel_contention.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# 5G-LENA v3.1 — Multi-UE Control-Plane Signaling Storm vs User-Plane DDoS",
        "",
        f"Generated {payload['generated_at']} across **`{len(SEEDS)}` stochastic seeds** (`{payload['radio_config']}`).",
        f"> **Honest disclosure:** {payload['honest_disclosure']}",
        "",
        "| Scenario | Description | Benign Thr (Mbps) | Loss (%) | Mean Delay (ms ± SD [95% CI]) | Attacker (Mbps) |",
        "|---|---|---|---|---|---|",
    ]
    for sc, _ in SCENARIOS:
        s = summary[sc]
        md.append(
            f"| `{sc}` | {s['description']} | **{s['throughput_mbps']['mean']}** ± {s['throughput_mbps']['sd']} | "
            f"**{s['loss_pct']['mean']}%** ± {s['loss_pct']['sd']}% | "
            f"**{s['delay_ms']['mean']} ± {s['delay_ms']['sd']}** `[{s['delay_ms']['ci95'][0]}, {s['delay_ms']['ci95'][1]}]` | "
            f"{s['attacker_mbps']['mean']} |"
        )
    (RES / "5G_LENA_CHANNEL_CONTENTION.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
