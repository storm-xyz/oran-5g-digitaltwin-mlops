"""
WebSocket continuity under load: N clients stay connected while /predict is
driven hard. Through nginx (port 80), the path the UI uses.

    python evaluation/ws_load.py [--clients 50] [--seconds 60]
"""

import argparse
import asyncio
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from websockets.asyncio.client import connect

from e2e_lifecycle import KEY, PROBE, call

PROBE = {**PROBE, "cell_id": "ws_load", "kpi_dcr": 2.0, "kpi_rrc_sr": 90.0}  # anomalous -> broadcast

ROOT = Path(__file__).resolve().parents[1]


async def client(url, stop_at, stats):
    try:
        async with connect(url, open_timeout=20, additional_headers={"X-API-Key": KEY}) as ws:
            stats["connected"] += 1
            count = 0
            while time.time() < stop_at:
                try:
                    await asyncio.wait_for(ws.recv(), timeout=1)
                    count += 1
                except asyncio.TimeoutError:
                    pass
            stats["messages"].append(count)
    except Exception as e:
        stats["errors"].append(f"{type(e).__name__}: {e}"[:200])


async def load(stop_at, stats):
    while time.time() < stop_at:
        results = await asyncio.gather(
            *[asyncio.to_thread(call, "/predict", PROBE) for _ in range(8)], return_exceptions=True)
        for r in results:
            stats["predict_ok" if not isinstance(r, Exception) and r[0] == 200 else "predict_failed"] += 1


async def run(args):
    stats = {"connected": 0, "messages": [], "errors": [], "predict_ok": 0, "predict_failed": 0}
    stop_at = time.time() + args.seconds
    await asyncio.gather(load(stop_at, stats),
                         *[client(args.url, stop_at, stats) for _ in range(args.clients)])
    messages = stats.pop("messages")
    report = {"generated_at": datetime.now(timezone.utc).isoformat(), "url": args.url,
              "clients": args.clients, "seconds": args.seconds, **stats,
              "stayed_connected": len(messages), "min_messages": min(messages, default=0),
              "max_messages": max(messages, default=0)}
    report["passed"] = (len(messages) == args.clients and report["min_messages"] > 0
                        and not stats["errors"] and stats["predict_failed"] == 0)
    (ROOT / "evaluation" / "results" / "ws_load.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--url", default="ws://127.0.0.1/ws/anomalies")
    p.add_argument("--clients", type=int, default=50)
    p.add_argument("--seconds", type=int, default=60)
    raise SystemExit(asyncio.run(run(p.parse_args())))
