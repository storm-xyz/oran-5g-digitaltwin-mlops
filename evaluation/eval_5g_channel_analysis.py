"""Real 3GPP Channel & Connection-State Analysis (ZERO fabrication).

Analyzes three REAL sources already on disk:
  1. Lower_Layer_Data.db (45,244 1s OAI 5G rows):
       - Control channel (pucchSnr) vs Traffic channel (puschSnr) SNR
       - DL/UL block error rates (dlBler, ulBler) & in_sync (RLF proxy)
       - Controlled SAME-DAY comparison (2025-07-01: Benign vs DDoS) to remove 53-day drift confounding!
  2. Network_Dataset.csv (1,723,817 Zeek flows, sampled deterministically at 250k or full scan):
       - Real conn_state breakdown: SF (clean finish), S0 (no reply / unanswered),
         REJ (rejected / blocked), RSTO/RSTOS0/RSTR (aborted/reset) per attack class
  3. evaluation/results/srsran_open5gs_zmq/{gnb.log, ue.log, ue_stdout.log}:
       - Real 5G NR channel event counts: Broadcast/Paging (PBCH, SIB1, Paging),
         Random Access (PRACH, RACH, RAR), Control (PDCCH, PUCCH, SRB0, SRB1, rrcSetup),
         Traffic (PDSCH, PUSCH, DRB).

Outputs:
  - evaluation/results/5g_channel_analysis.json
  - evaluation/results/5G_CHANNEL_ANALYSIS.md
  - evaluation/results/srsran_open5gs_zmq/channel_counts.json (small git-tracked snapshot!)
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "evaluation" / "results"
SRS_DIR = RES / "srsran_open5gs_zmq"
DB_PATH = ROOT / "Lower_Layer_Data.db"
CSV_PATH = ROOT / "Network_Dataset.csv"

CHANNEL_GROUPS = [
    ("Broadcast & Paging", ["PBCH", "SIB1", "Paging"]),
    ("Random Access (Contention)", ["PRACH", "RACH", "RAR"]),
    ("Control Channels (Signaling)", ["PDCCH", "PUCCH", "SRB0", "SRB1", "rrcSetup"]),
    ("Traffic Channels (User Data)", ["PDSCH", "PUSCH", "DRB"]),
]


def count_srsran_channels() -> dict:
    files = {
        "gnb": SRS_DIR / "gnb.log",
        "ue": SRS_DIR / "ue.log",
        "ue_stdout": SRS_DIR / "ue_stdout.log",
    }
    texts = {}
    for k, fp in files.items():
        texts[k] = fp.read_text(encoding="utf-8", errors="ignore") if fp.exists() else ""

    groups = []
    for grp_name, tokens in CHANNEL_GROUPS:
        items = []
        for tok in tokens:
            gnb_c = texts["gnb"].count(tok)
            ue_c = texts["ue"].count(tok)
            if tok == "PRACH":
                gnb_c += texts["gnb"].count("prach")
                ue_c += texts["ue"].count("prach")
            items.append({"channel": tok, "gnb_hits": gnb_c, "ue_hits": ue_c})
        groups.append({"group": grp_name, "channels": items})

    out = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source_logs_present": {k: files[k].exists() for k in files},
        "groups": groups,
        "note": "Exact substring event counts from captured srsRAN Project gNB + srsUE logs (ZeroMQ virtual RF; 10s ping + iperf3 session).",
    }
    if any(out["source_logs_present"].values()):
        (SRS_DIR / "channel_counts.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


def analyze_lower_layer() -> dict:
    if not DB_PATH.exists():
        return {}
    con = sqlite3.connect(f"file:{DB_PATH.as_posix()}?mode=ro&immutable=1", uri=True)
    df = pd.read_sql_query(
        "SELECT timestamp, attack_category, pucchSnr, puschSnr, sinr, rsrp, dlBler, ulBler, dlMcs, in_sync, cqi FROM lower_layer_data",
        con,
    )
    con.close()
    df["day"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True, errors="coerce").dt.strftime("%Y-%m-%d")
    for c in ["pucchSnr", "puschSnr", "sinr", "rsrp", "dlBler", "ulBler", "dlMcs", "in_sync", "cqi"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")

    def summarize(sub: pd.DataFrame) -> dict:
        pucch = sub["pucchSnr"].dropna()
        pusch = sub["puschSnr"].dropna()
        diff = (sub["pucchSnr"] - sub["puschSnr"]).dropna()
        return {
            "n_rows": int(len(sub)),
            "days": sorted(sub["day"].dropna().unique().tolist()),
            "pucch_snr_mean": round(float(pucch.mean()), 2) if len(pucch) else None,
            "pucch_snr_median": round(float(pucch.median()), 2) if len(pucch) else None,
            "pucch_snr_p10": round(float(np.percentile(pucch, 10)), 2) if len(pucch) else None,
            "pusch_snr_mean": round(float(pusch.mean()), 2) if len(pusch) else None,
            "pusch_snr_median": round(float(pusch.median()), 2) if len(pusch) else None,
            "pusch_snr_p10": round(float(np.percentile(pusch, 10)), 2) if len(pusch) else None,
            "pucch_minus_pusch_mean": round(float(diff.mean()), 2) if len(diff) else None,
            "dl_bler_mean": round(float(sub["dlBler"].dropna().mean()), 4) if sub["dlBler"].notna().any() else None,
            "ul_bler_mean": round(float(sub["ulBler"].dropna().mean()), 4) if sub["ulBler"].notna().any() else None,
            "in_sync_pct": round(float((sub["in_sync"].dropna() > 0).mean() * 100.0), 2) if sub["in_sync"].notna().any() else None,
            "cqi_mean": round(float(sub["cqi"].dropna().mean()), 2) if sub["cqi"].notna().any() else None,
        }

    by_class = {}
    for cat, sub in df.groupby("attack_category", dropna=False):
        name = str(cat) if pd.notna(cat) else "Unknown"
        by_class[name] = summarize(sub)

    # Controlled SAME-DAY comparison (eliminates 53-day channel drift confounding!)
    same_day = {}
    d0701 = df[df["day"] == "2025-07-01"]
    for cat, sub in d0701.groupby("attack_category", dropna=False):
        same_day[str(cat)] = summarize(sub)

    return {
        "total_rows": int(len(df)),
        "by_class_all_days": by_class,
        "same_day_controlled_2025_07_01": same_day,
        "confounding_note": (
            "All-day averages mix May (clean high-SNR) and June/July (lower-SNR) days due to 53-day drift. "
            "Use same_day_controlled_2025_07_01 for an unconfounded Benign vs DDoS channel comparison."
        ),
    }


def analyze_conn_states() -> dict:
    if not CSV_PATH.exists():
        return {}
    # Full scan of ONLY 2 tiny columns (fast, exact, zero sampling noise!)
    df = pd.read_csv(CSV_PATH, usecols=["attack_category", "conn_state"], dtype=str)
    df["attack_category"] = df["attack_category"].fillna("Unknown").str.strip()
    df["conn_state"] = df["conn_state"].fillna("UNK").str.strip()

    def bucket(cs: str) -> str:
        if cs == "SF":
            return "clean_SF"
        if cs == "S0":
            return "unanswered_S0"
        if cs == "REJ":
            return "blocked_REJ"
        if cs in ("RSTO", "RSTOS0", "RSTR", "RSTRH"):
            return "reset_aborted"
        if cs in ("SH", "SHR", "S1", "S2", "S3"):
            return "half_open_or_incomplete"
        return "other"

    df["bucket"] = df["conn_state"].map(bucket)
    by_class = {}
    for cat, sub in df.groupby("attack_category"):
        n = len(sub)
        vc = sub["bucket"].value_counts().to_dict()
        by_class[cat] = {
            "n_flows": int(n),
            "clean_SF_pct": round(vc.get("clean_SF", 0) / n * 100.0, 2),
            "unanswered_S0_pct": round(vc.get("unanswered_S0", 0) / n * 100.0, 2),
            "blocked_REJ_pct": round(vc.get("blocked_REJ", 0) / n * 100.0, 2),
            "reset_aborted_pct": round(vc.get("reset_aborted", 0) / n * 100.0, 2),
            "incomplete_pct": round(vc.get("half_open_or_incomplete", 0) / n * 100.0, 2),
        }
    return {
        "total_flows": int(len(df)),
        "by_class": by_class,
        "interpretation": (
            "Zeek conn_state serves as an L4 signaling/completion proxy: REJ = rejected/blocked connection, "
            "S0 = unanswered attempt (SYN without reply), RSTO/RSTOS0/RSTR = aborted/reset connection, SF = normal finish."
        ),
    }


def main():
    ch_counts = count_srsran_channels()
    ll = analyze_lower_layer()
    cs = analyze_conn_states()

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "lower_layer_control_vs_traffic": ll,
        "zeek_conn_state_full_1_72m": cs,
        "srsran_nr_channel_counts": ch_counts,
        "honest_boundaries": [
            "MO (Call Originated) vs MT (Call Terminated) are NOT separated in Dataset_Clean_ML.csv (both aggregated into KPI_RRC_SR).",
            "MIB/SIB broadcast drop, Paging failure rate, PRACH preamble collision rate, and PDCCH CCE blocking require commercial OSS PM counters not present in public datasets.",
            "srsRAN channel counts come from real software 5G NR SA logs over ZeroMQ virtual RF (not a commercial RF tower).",
        ],
    }
    (RES / "5g_channel_analysis.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    # Markdown report
    lines = [
        "# 3GPP Channel & Connection-State Analysis (Control vs Traffic)",
        "",
        f"Generated {report['generated_at']}. Zero fabricated metrics — computed directly from real project datasets & captured `srsRAN` logs.",
        "",
        "## 1. Control Channel (`PUCCH`) vs Traffic Channel (`PUSCH`) — `Lower_Layer_Data.db`",
        "",
        "| Class | Rows | Days | PUCCH SNR Mean (dB) | PUSCH SNR Mean (dB) | Δ (PUCCH−PUSCH) | DL BLER | UL BLER | In-Sync (%) |",
        "|---|---:|---|---:|---:|---:|---:|---:|---:|",
    ]
    for cat, s in sorted(ll.get("by_class_all_days", {}).items()):
        lines.append(
            f"| **{cat}** | {s['n_rows']:,} | {len(s['days'])} | {s['pucch_snr_mean']} | {s['pusch_snr_mean']} | "
            f"{s['pucch_minus_pusch_mean']:+.2f} | {s['dl_bler_mean']} | {s['ul_bler_mean']} | {s['in_sync_pct']}% |"
        )
    lines += ["", "### Controlled Same-Day Comparison (`2025-07-01` — No 53-Day Drift Confounding)", ""]
    lines += ["| Class | Rows | PUCCH SNR (dB) | PUSCH SNR (dB) | Δ | DL BLER | UL BLER | In-Sync (%) |", "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for cat, s in sorted(ll.get("same_day_controlled_2025_07_01", {}).items()):
        lines.append(
            f"| **{cat}** | {s['n_rows']:,} | {s['pucch_snr_mean']} | {s['pusch_snr_mean']} | "
            f"{s['pucch_minus_pusch_mean']:+.2f} | {s['dl_bler_mean']} | {s['ul_bler_mean']} | {s['in_sync_pct']}% |"
        )
    lines += [
        "",
        f"## 2. L4 Blocked / Unanswered / Aborted Connection States — Full `Network_Dataset.csv` ({cs.get('total_flows', 0):,} flows)",
        "",
        "| Class | Flows | Clean (`SF`) | Unanswered (`S0`) | Blocked (`REJ`) | Reset/Abort (`RST*`) | Half-Open |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for cat, s in sorted(cs.get("by_class", {}).items()):
        lines.append(
            f"| **{cat}** | {s['n_flows']:,} | {s['clean_SF_pct']}% | {s['unanswered_S0_pct']}% | "
            f"**{s['blocked_REJ_pct']}%** | {s['reset_aborted_pct']}% | {s['incomplete_pct']}% |"
        )
    lines += ["", "## 3. Real `srsRAN` 5G NR Channel Event Counts (`gnb.log` / `ue.log`)", "", "| Group | Channel | gNB Hits | UE Hits |", "|---|---|---:|---:|"]
    for g in ch_counts.get("groups", []):
        for ch in g["channels"]:
            lines.append(f"| {g['group']} | `{ch['channel']}` | {ch['gnb_hits']:,} | {ch['ue_hits']:,} |")
    lines += ["", "## 4. Honest Boundaries", ""]
    for b in report["honest_boundaries"]:
        lines.append(f"- {b}")
    (RES / "5G_CHANNEL_ANALYSIS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
