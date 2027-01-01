"""Runs end-to-end REAL srsRAN Project (5G NR gNB) + Open5GS (5G Core) + srsUE over ZMQ virtual RF.

Steps:
  1. Creates temp network `oran-srsran-net` + starts `mongo:6` (`open5gs-mongo`)
  2. Seeds subscriber IMSI 001010123456780 (K/OPC/SST=1/internet)
  3. Runs `oran-srsran-zmq:24.10` (Open5GS 5GC -> gNB NGAP -> srsUE RRC/PDU -> ping/iperf3 -> tc tbf 1.5 Mbps)
  4. Saves JSON/MD report + real protocol logs to evaluation/results/
  5. Removes temp container/network cleanly.
"""

import json
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "evaluation" / "results" / "srsran_open5gs_zmq"
OUT_DIR.mkdir(parents=True, exist_ok=True)
NET = "oran-srsran-net"
MONGO = "open5gs-mongo"

SEED_JS = r'''
db.subscribers.updateOne(
  { imsi: "001010123456780" },
  {
    $set: {
      schema_version: 1,
      imsi: "001010123456780",
      msisdn: [], imeisv: [], mme_host: [], mme_realm: [], purge_flag: [],
      security: {
        k: "00112233445566778899aabbccddeeff",
        amf: "8000", op: null,
        opc: "63BFA50EE6523365FF14C1F45F88737D"
      },
      ambr: { downlink: { value: 1, unit: 3 }, uplink: { value: 1, unit: 3 } },
      slice: [{
        sst: 1, default_indicator: true,
        session: [{
          name: "internet", type: 3,
          ambr: { downlink: { value: 1, unit: 3 }, uplink: { value: 1, unit: 3 } },
          qos: { index: 9, arp: { priority_level: 8, pre_emption_capability: 1, pre_emption_vulnerability: 1 } },
          pcc_rule: []
        }]
      }],
      access_restriction_data: 32,
      subscriber_status: 0,
      network_access_mode: 0,
      subscribed_rau_tau_timer: 12
    }
  },
  { upsert: true }
);
print("SEEDED:", db.subscribers.countDocuments({ imsi: "001010123456780" }));
'''


def run(cmd, check=True, capture=False):
    return subprocess.run(cmd, check=check, text=True, capture_output=capture)


def main():
    run(["docker", "rm", "-f", MONGO], check=False, capture=True)
    run(["docker", "network", "rm", NET], check=False, capture=True)
    run(["docker", "network", "create", NET])
    try:
        print("Starting mongo:6...")
        run(["docker", "run", "-d", "--name", MONGO, "--network", NET, "mongo:6"])
        for _ in range(30):
            r = run(["docker", "exec", MONGO, "mongosh", "--quiet", "--eval", "db.runCommand({ping:1}).ok"], check=False, capture=True)
            if r.returncode == 0 and "1" in r.stdout:
                break
            time.sleep(1)
        print("Seeding subscriber 001010123456780 into open5gs...")
        sr = run(["docker", "exec", MONGO, "mongosh", "--quiet", "open5gs", "--eval", SEED_JS], capture=True)
        print(sr.stdout.strip())

        print("Running REAL Open5GS 5GC + srsRAN gNB + srsUE (ZMQ)...")
        proc = run([
            "docker", "run", "--rm", "--network", NET,
            "--privileged", "--cap-add=NET_ADMIN", "--device", "/dev/net/tun",
            "-e", f"MONGO_HOST={MONGO}",
            "-v", f"{OUT_DIR}:/results",
            "oran-srsran-zmq:24.10",
        ], check=False, capture=True)
        print(proc.stdout)
        if proc.stderr:
            print("STDERR:", proc.stderr[-2000:])
        print("Exit code:", proc.returncode)

        jp = OUT_DIR / "srsran_open5gs_zmq.json"
        if jp.exists():
            s = json.loads(jp.read_text(encoding="utf-8"))
            b = s["baseline"]
            m = s["after_tc_tbf_1_5mbit"]
            md = "\n".join([
                "# Real `srsRAN Project` + `Open5GS` + `srsUE` (ZeroMQ Virtual RF) E2E Report",
                "",
                f"Generated {s['generated_at']}. Stack: `{s['stack']}`.",
                f"> **Honest disclosure:** {s['honest_disclosure']}",
                "",
                f"- **RF Profile:** `{s['rf_profile']}`",
                f"- **NGAP connected (gNB ↔ Open5GS AMF):** `{s['ngap_connected']}`",
                f"- **RRC connected (srsUE ↔ srsRAN gNB):** `{s['rrc_connected']}`",
                f"- **PDU Session IP (`tun_srsue` in `ue1`):** **`{s['pdu_session_ip']}`**",
                "",
                "| Phase (real GTP-U tunnel) | Ping Loss (%) | Ping Avg RTT (ms) | `iperf3` TCP Throughput (Mbps) |",
                "|---|---|---|---|",
                f"| Baseline (unthrottled) | `{b['ping']['loss_pct']}` | **`{b['ping']['rtt_avg_ms']}`** | **`{b['iperf_mbps']}`** |",
                f"| After `tc tbf 1.5mbit` on `ogstun` | `{m['ping']['loss_pct']}` | **`{m['ping']['rtt_avg_ms']}`** | **`{m['iperf_mbps']}`** |",
                "",
            ])
            (ROOT / "evaluation" / "results" / "SRSRAN_OPEN5GS_ZMQ.md").write_text(md, encoding="utf-8")
            (ROOT / "evaluation" / "results" / "srsran_open5gs_zmq.json").write_text(json.dumps(s, indent=2), encoding="utf-8")
            print(md)
    finally:
        run(["docker", "rm", "-f", MONGO], check=False, capture=True)
        run(["docker", "network", "rm", NET], check=False, capture=True)


if __name__ == "__main__":
    main()
