"""
Optional webhook / Telegram notifier for MLOps lifecycle events
(model promotion, challenger rejection, training failure).
"""

import logging
import os

import requests

logger = logging.getLogger(__name__)


def notify_event(title: str, message: str, severity: str = "info") -> bool:
    webhook_url = os.getenv("ALERT_WEBHOOK_URL", "").strip()
    tg_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    tg_chat = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not webhook_url and not (tg_token and tg_chat):
        return False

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
            logger.warning(f"MLOps alert webhook failed ({type(e).__name__})")

    if tg_token and tg_chat:
        try:
            r = requests.post(
                f"https://api.telegram.org/bot{tg_token}/sendMessage",
                json={"chat_id": tg_chat, "text": f"[{severity.upper()}] {title}\n{message}"},
                timeout=5,
            )
            sent = sent or (200 <= r.status_code < 300)
        except Exception as e:
            logger.warning(f"MLOps Telegram alert failed ({type(e).__name__})")

    return sent
