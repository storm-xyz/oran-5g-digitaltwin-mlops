# Real `srsRAN Project` + `Open5GS` + `srsUE` (ZeroMQ Virtual RF) E2E Report

Generated 2026-12-31T02:34:07.318334+00:00. Stack: `srsRAN Project (release_24_10 gNB) + srsRAN_4G (release_23_11 srsUE) + Open5GS 5G Core (ZMQ virtual RF)`.
> **Honest disclosure:** Software 5G NR gNB + 5G Core over ZeroMQ virtual RF (no physical SDR/RF antenna).

- **RF Profile:** `5G NR SA, Band 3 FDD, 10 MHz BW, 15 kHz SCS, ZMQ base_srate=11.52 MSps`
- **NGAP connected (gNB ↔ Open5GS AMF):** `True`
- **RRC connected (srsUE ↔ srsRAN gNB):** `True`
- **PDU Session IP (`tun_srsue` in `ue1`):** **`10.45.0.2`**

| Phase (real GTP-U tunnel) | Ping Loss (%) | Ping Avg RTT (ms) | `iperf3` TCP Throughput (Mbps) |
|---|---|---|---|
| Baseline (unthrottled) | `0.0` | **`31.473`** | **`25.58`** |
| After `tc tbf 1.5mbit` on `ogstun` | `0.0` | **`37.405`** | **`1.258`** |
