"""
Optional webhook / Telegram alerting for critical anomalies.

No-op when ALERT_WEBHOOK_URL and TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID are unset.
Throttled per cell so an ongoing fault never floods external channels.
"""

import logging
import os
import threading
import time
from typing import Any, Dict, Optional

import requests

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_last_sent: Dict[str, float] = {}


def send_alert(title: str, message: str, severity: str = "warning", dedup_key: Optional[str] = None) -> bool:
    webhook_url = os.getenv("ALERT_WEBHOOK_URL", "").strip()
    tg_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    tg_chat = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not webhook_url and not (tg_token and tg_chat):
        return False

    cooldown = float(os.getenv("ALERT_COOLDOWN_SEC", "60"))
    key = dedup_key or title
    now = time.monotonic()
    with _lock:
        if now - _last_sent.get(key, -1e9) < cooldown:
            return False
        _last_sent[key] = now

    sent = False
    if webhook_url:
        try:
            r = requests.post(
                webhook_url,
                json={"title": title, "severity": severity, "message": message},
                timeout=5,
            )
            sent = sent or (200 <= r.status_code < 300)
        except Exception as e:
            logger.warning(f"Alert webhook failed ({type(e).__name__})")

    if tg_token and tg_chat:
        try:
            r = requests.post(
                f"https://api.telegram.org/bot{tg_token}/sendMessage",
                json={"chat_id": tg_chat, "text": f"[{severity.upper()}] {title}\n{message}"},
                timeout=5,
            )
            sent = sent or (200 <= r.status_code < 300)
        except Exception as e:
            logger.warning(f"Telegram alert failed ({type(e).__name__})")

    return sent
