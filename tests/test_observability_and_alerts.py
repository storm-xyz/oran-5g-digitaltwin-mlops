"""
Unit tests for Prometheus /metrics exposition and outbound alert notifier
(cooldown enforcement, no-op when unconfigured, and Telegram/Webhook dispatch).
"""

import os
import sys
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "fastapi_app"))
os.environ.setdefault("API_KEY", "test-key-for-observability")

import main  # noqa: E402
from services import alert_notifier  # noqa: E402


def test_prometheus_metrics_endpoint_exposed_and_hidden_from_openapi():
    client = TestClient(main.app)
    h = client.get("/health")
    assert h.status_code == 200

    resp = client.get("/metrics")
    assert resp.status_code == 200
    assert "text/plain" in resp.headers.get("content-type", "")
    assert "http_requests_total" in resp.text
    assert "http_request_duration_seconds_bucket" in resp.text
    assert "oran_predictions_total" in resp.text
    assert "oran_model_info" in resp.text
    # Kept out of OpenAPI JSON schema so JSON-only route audits stay green
    assert "/metrics" not in main.app.openapi().get("paths", {})


def test_alert_notifier_noop_when_unconfigured(monkeypatch):
    alert_notifier.reset_cooldowns()
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    monkeypatch.delenv("ALERT_WEBHOOK_URL", raising=False)

    with patch.object(alert_notifier, "_post_json") as mock_post:
        sent = alert_notifier.notify_alert("anomaly:cell_1", "test", async_send=False)
        assert sent is False
        mock_post.assert_not_called()


def test_alert_notifier_dispatches_and_enforces_cooldown(monkeypatch):
    alert_notifier.reset_cooldowns()
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456:TESTTOKEN")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "987654321")
    monkeypatch.setenv("ALERT_WEBHOOK_URL", "https://hooks.example.test/oran")
    monkeypatch.setenv("ALERT_COOLDOWN_SEC", "60")

    calls = []

    def fake_post(url, payload, timeout=5.0):
        calls.append((url, payload))

    with patch.object(alert_notifier, "_post_json", side_effect=fake_post):
        first = alert_notifier.notify_alert(
            "anomaly:cell_001",
            "High probability anomaly",
            metadata={"cell_id": "cell_001"},
            async_send=False,
        )
        second = alert_notifier.notify_alert(
            "anomaly:cell_001",
            "Duplicate within cooldown",
            async_send=False,
        )
        other_cell = alert_notifier.notify_alert(
            "anomaly:cell_002",
            "Different cell should send",
            async_send=False,
        )

    assert first is True
    assert second is False  # suppressed by per-key cooldown
    assert other_cell is True
    # 2 channels (Telegram + Webhook) * 2 accepted keys = 4 HTTP deliveries
    assert len(calls) == 4
    assert any("api.telegram.org/bot123456:TESTTOKEN/sendMessage" in u for u, _ in calls)
    assert any(u == "https://hooks.example.test/oran" for u, _ in calls)
