"""
WebSocket streaming endpoints for real-time telemetry and anomaly events.
"""

import json
import logging
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from starlette.concurrency import run_in_threadpool

from core.security import identify
from core.websocket_manager import ws_manager

logger = logging.getLogger(__name__)

router = APIRouter(tags=["WebSockets"])


@router.websocket('/ws/anomalies')
async def websocket_anomalies(websocket: WebSocket):
    """WebSocket endpoint for pushing real-time anomaly events to connected clients."""
    if await run_in_threadpool(identify, websocket) is None:
        await websocket.close(code=1008, reason="Sign in first")
        return
    await ws_manager.connect(websocket)
    try:
        while True:
            data = await websocket.receive_text()
            try:
                message = json.loads(data)
                if message.get("type") == "ping":
                    await websocket.send_json({"type": "pong"})
            except json.JSONDecodeError:
                pass
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
    except Exception:
        ws_manager.disconnect(websocket)
