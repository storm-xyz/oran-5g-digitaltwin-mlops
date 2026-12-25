"""
Lightweight outbound alert dispatcher (Telegram Bot API and/or generic JSON Webhook).

Designed to be safe on the hot /predict path:
- Zero-cost no-op when TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID and ALERT_WEBHOOK_URL are unset.
- Per-key cooldown (ALERT_COOLDOWN_SEC, default 120s) prevents alert storms on streaming KPIs.
- Dispatches HTTP calls on a daemon background thread by default so inference latency is unaffected.
"""

import json
import logging
import os
import ssl
import threading
import time
import urllib.request
from datetime import datetime, timezone
from typing import Dict, Optional

try:
    import certifi
    _SSL_CTX = ssl.create_default_context(cafile=certifi.where())
except Exception:
    _SSL_CTX = ssl.create_default_context()

from core.prometheus_metrics import record_alert_dispatched

logger = logging.getLogger(__name__)

_LOCK = threading.Lock()
_LAST_SENT: Dict[str, float] = {}


def reset_cooldowns() -> None:
    """Clears per-key cooldown state (used by unit tests)."""
    with _LOCK:
        _LAST_SENT.clear()


def _post_json(url: str, payload: dict, timeout: float = 5.0) -> None:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout, context=_SSL_CTX):
        pass


def _deliver(
    key: str,
    text: str,
    metadata: Optional[dict],
    tg_token: str,
    tg_chat_id: str,
    webhook_url: str,
) -> None:
    if tg_token and tg_chat_id:
        tg_url = f"https://api.telegram.org/bot{tg_token}/sendMessage"
        try:
            _post_json(tg_url, {"chat_id": tg_chat_id, "text": text})
        except Exception as exc:
            logger.warning("Telegram alert delivery failed for %s: %s", key, exc)

    if webhook_url:
        body = {
            "event_key": key,
            "text": text,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "metadata": metadata or {},
        }
        try:
            _post_json(webhook_url, body)
        except Exception as exc:
            logger.warning("Webhook alert delivery failed for %s: %s", key, exc)


def notify_alert(
    key: str,
    text: str,
    metadata: Optional[dict] = None,
    *,
    cooldown_sec: Optional[int] = None,
    async_send: bool = True,
) -> bool:
    """
    Queues or sends an alert if at least one channel is configured and `key`
    is outside its cooldown window. Returns True when scheduled/sent, False otherwise.
    """
    tg_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    tg_chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    webhook_url = os.getenv("ALERT_WEBHOOK_URL", "").strip()

    has_telegram = bool(tg_token and tg_chat_id)
    has_webhook = bool(webhook_url)
    if not (has_telegram or has_webhook):
        return False

    if cooldown_sec is not None:
        cooldown = max(0, int(cooldown_sec))
    else:
        try:
            cooldown = max(0, int(os.getenv("ALERT_COOLDOWN_SEC", "120")))
        except ValueError:
            cooldown = 120

    now = time.monotonic()
    with _LOCK:
        last = _LAST_SENT.get(key)
        if last is not None and (now - last) < cooldown:
            return False
        _LAST_SENT[key] = now

    record_alert_dispatched()
    if async_send:
        threading.Thread(
            target=_deliver,
            args=(key, text, metadata, tg_token, tg_chat_id, webhook_url),
            daemon=True,
        ).start()
    else:
        _deliver(key, text, metadata, tg_token, tg_chat_id, webhook_url)
    return True
