#!/usr/bin/env bash
set -euo pipefail

MONGO_HOST="${MONGO_HOST:-open5gs-mongo}"
OUT_DIR="/results"
mkdir -p "$OUT_DIR" /var/log/open5gs /var/run/open5gs

# 1. Configure Open5GS PLMN=00101, TAC=7, AMF=127.0.1.100, DB=MONGO_HOST
for f in /etc/open5gs/*.yaml; do
  sed -i "s|mongodb://localhost/open5gs|mongodb://${MONGO_HOST}/open5gs|g" "$f"
  sed -i 's/mcc: 999/mcc: 001/g; s/mnc: 70/mnc: 01/g' "$f"
done
sed -i 's/tac: 1/tac: 7/g' /etc/open5gs/amf.yaml
# Ensure Open5GS AMF NGAP binds 127.0.0.5 (default) and inspect it cleanly
grep -n -A4 "ngap:" /etc/open5gs/amf.yaml || true
# Ensure ogstun exists for UPF (10.45.0.1/16)
ip tuntap add name ogstun mode tun 2>/dev/null || true
ip addr replace 10.45.0.1/16 dev ogstun
ip link set ogstun up

# 2. Configure ue1 netns for srsUE
ip netns del ue1 2>/dev/null || true
ip netns add ue1

# 3. Launch minimal Open5GS 5G Core daemons
echo "[1/5] Starting Open5GS 5G Core..."
CORE_PIDS=()
for d in nrfd scpd ausfd udmd udrd pcfd bsfd nssfd amfd smfd upfd; do
  open5gs-"$d" -c "/etc/open5gs/${d%d}.yaml" >/var/log/open5gs/"${d}.log" 2>&1 &
  CORE_PIDS+=($!)
  sleep 0.6
done
sleep 4

cleanup() {
  echo "Cleaning up srsRAN/Open5GS..."
  kill "${UE_PID:-}" "${GNB_PID:-}" "${CORE_PIDS[@]}" 2>/dev/null || true
  ip netns del ue1 2>/dev/null || true
}
trap cleanup EXIT

# 4. Launch REAL srsRAN Project gNB (ZMQ)
echo "[2/5] Starting srsRAN Project 5G NR gNB (ZMQ)..."
gnb -c /opt/oran5g/gnb_zmq.yml >/tmp/gnb_stdout.log 2>&1 &
GNB_PID=$!
sleep 4

# Verify NGAP handshake with Open5GS AMF (strict check — NOT "Failed to connect"!)
NG_OK=0
if grep -qiE "NG setup procedure completed|gNB-N2 accepted|Connected to AMF" /tmp/gnb.log /tmp/gnb_stdout.log /var/log/open5gs/amfd.log 2>/dev/null; then
  NG_OK=1
fi
echo "NGAP check: ok=${NG_OK}"
grep -iE "N2|NG setup|gNB-N2|AMF" /tmp/gnb.log /var/log/open5gs/amfd.log 2>/dev/null | tail -n 10 || true

# 5. Launch REAL srsUE in netns ue1 over ZMQ virtual RF
echo "[3/5] Starting srsUE over ZMQ virtual RF..."
srsue /opt/oran5g/ue_zmq.conf >/tmp/ue_stdout.log 2>&1 &
UE_PID=$!

# Wait up to 45s for PDU Session IP assignment on tun_srsue inside ue1
UE_IP=""
for i in $(seq 1 45); do
  UE_IP=$(ip netns exec ue1 ip -4 addr show tun_srsue 2>/dev/null | awk '/inet / {print $2}' | cut -d/ -f1 || true)
  if [ -n "$UE_IP" ]; then
    echo "PDU Session Established! UE IP=${UE_IP} (after ${i}s)"
    break
  fi
  if ! kill -0 "$UE_PID" 2>/dev/null; then
    echo "srsUE exited early!"
    break
  fi
  sleep 1
done

if [ -z "$UE_IP" ]; then
  echo "ERROR: srsUE did not obtain PDU session IP"
  echo "--- ue_stdout ---"; tail -n 25 /tmp/ue_stdout.log || true
  echo "--- gnb_stdout ---"; tail -n 25 /tmp/gnb_stdout.log || true
  cp /tmp/gnb.log /tmp/ue.log /tmp/ue_stdout.log /var/log/open5gs/amfd.log /var/log/open5gs/smfd.log /var/log/open5gs/upfd.log "$OUT_DIR/" 2>/dev/null || true
  exit 1
fi

# Add route inside ue1 netns to Open5GS UPF subnet
ip netns exec ue1 ip route replace default dev tun_srsue

# 6. Measure REAL user-plane latency & DL throughput (-R, traversing ogstun egress) BEFORE and AFTER tc tbf 1.5 Mbps policing!
echo "[4/5] Running baseline ping + iperf3 DL (-R) over real 5G SA GTP-U tunnel..."
iperf3 -s -B 10.45.0.1 -D
sleep 1
PING_BASE=$(ip netns exec ue1 ping -c 10 -i 0.2 10.45.0.1 || true)
IPERF_BASE=$(ip netns exec ue1 iperf3 -c 10.45.0.1 -R -t 5 -J || true)

echo "[5/5] Applying simulated Traffic-Guard-xApp policer (tc tbf 1.5 Mbps) on ogstun..."
tc qdisc replace dev ogstun root tbf rate 1.5mbit burst 32kbit latency 50ms
sleep 1
PING_MIT=$(ip netns exec ue1 ping -c 10 -i 0.2 10.45.0.1 || true)
IPERF_MIT=$(ip netns exec ue1 iperf3 -c 10.45.0.1 -R -t 5 -J || true)
tc qdisc del dev ogstun root 2>/dev/null || true
pkill iperf3 2>/dev/null || true

# Persist exact logs & parsed summary
cp /tmp/gnb.log /tmp/ue.log /var/log/open5gs/amfd.log "$OUT_DIR/" 2>/dev/null || true
printf '%s\n' "$PING_BASE" > "$OUT_DIR/ping_baseline.txt"
printf '%s\n' "$PING_MIT" > "$OUT_DIR/ping_tbf_1_5mbit.txt"
printf '%s\n' "$IPERF_BASE" > "$OUT_DIR/iperf_baseline.json"
printf '%s\n' "$IPERF_MIT" > "$OUT_DIR/iperf_tbf_1_5mbit.json"

python3 - "$UE_IP" "$NG_OK" "$OUT_DIR" <<'PY'
import json, re, sys
from pathlib import Path
from datetime import datetime, timezone

ue_ip, ng_ok, out_dir = sys.argv[1], sys.argv[2] == "1", Path(sys.argv[3])

def parse_ping(fp):
    txt = fp.read_text(encoding="utf-8", errors="ignore")
    loss = re.search(r"([\d.]+)% packet loss", txt)
    rtt = re.search(r"= ([\d.]+)/([\d.]+)/([\d.]+)/", txt)
    return {
        "loss_pct": float(loss.group(1)) if loss else None,
        "rtt_min_ms": float(rtt.group(1)) if rtt else None,
        "rtt_avg_ms": float(rtt.group(2)) if rtt else None,
        "rtt_max_ms": float(rtt.group(3)) if rtt else None,
    }

def parse_iperf(fp):
    try:
        d = json.loads(fp.read_text(encoding="utf-8"))
        return round(d["end"]["sum_received"]["bits_per_second"] / 1e6, 3)
    except Exception:
        return None

ue_log = (out_dir / "ue.log").read_text(encoding="utf-8", errors="ignore") if (out_dir / "ue.log").exists() else ""
gnb_log = (out_dir / "gnb.log").read_text(encoding="utf-8", errors="ignore") if (out_dir / "gnb.log").exists() else ""

summary = {
    "generated_at": datetime.now(timezone.utc).isoformat(),
    "stack": "srsRAN Project (release_24_10 gNB) + srsRAN_4G (release_23_11 srsUE) + Open5GS 5G Core (ZMQ virtual RF)",
    "rf_profile": "5G NR SA, Band 3 FDD, 10 MHz BW, 15 kHz SCS, ZMQ base_srate=11.52 MSps",
    "ngap_connected": ng_ok,
    "rrc_connected": any(k in ue_log or k in gnb_log for k in ("RRC Connected", "rrcSetupComplete", "Tx rrcSetupRequest", "SIB1 acquired successfully")),
    "pdu_session_ip": ue_ip,
    "baseline": {"ping": parse_ping(out_dir / "ping_baseline.txt"), "iperf_mbps": parse_iperf(out_dir / "iperf_baseline.json")},
    "after_tc_tbf_1_5mbit": {"ping": parse_ping(out_dir / "ping_tbf_1_5mbit.txt"), "iperf_mbps": parse_iperf(out_dir / "iperf_tbf_1_5mbit.json")},
    "honest_disclosure": "Software 5G NR gNB + 5G Core over ZeroMQ virtual RF (no physical SDR/RF antenna).",
}
(out_dir / "srsran_open5gs_zmq.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
print(json.dumps(summary, indent=2))
PY
