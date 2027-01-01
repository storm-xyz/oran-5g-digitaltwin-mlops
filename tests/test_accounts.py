"""Sign-in, roles, audit trail, and the incident log surviving a restart."""

import os
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "fastapi_app"))
os.environ.setdefault("API_KEY", "test-key-for-route-enumeration")

import main  # noqa: E402
from core import state, users  # noqa: E402
from core.config import API_KEY  # noqa: E402
from core.store import Store, store  # noqa: E402

PASSWORD = "only-for-these-tests"


@pytest.fixture
def sign_in():
    users._failures.clear()
    store.execute("DELETE FROM users")

    def as_role(role):
        users.set_user(f"test_{role}", PASSWORD, role)
        client = TestClient(main.app)
        assert client.post("/api/auth/login", json={"username": f"test_{role}", "password": PASSWORD}).status_code == 200
        return client
    return as_role


@pytest.mark.parametrize("role,read,act,manage", [("viewer", 200, 403, 403), ("engineer", 200, 422, 403), ("admin", 200, 422, 200)])
def test_each_role_can_do_its_job_and_no_more(sign_in, role, read, act, manage):
    client = sign_in(role)
    assert client.get("/api/anomalies").status_code == read
    assert client.post("/api/ric/remediate", json={"cell_id": "c", "failure_mode_id": "nope"}).status_code == act
    assert client.get("/api/users").status_code == manage
    assert client.post("/api/ingest", json=[]).status_code == 403  # services only
    assert client.get("/api/ran/commands").status_code == 403


def test_session_cookie_is_protected_and_ends_with_sign_out(sign_in):
    client = sign_in("viewer")
    cookie = client.post("/api/auth/login", json={"username": "test_viewer", "password": PASSWORD}).headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    token = client.cookies["oran_session"]
    assert client.post("/api/auth/logout").status_code == 200
    assert TestClient(main.app, cookies={"oran_session": token}).get("/api/anomalies").status_code == 401


def test_expired_and_deleted_accounts_lose_access(sign_in):
    client = sign_in("viewer")
    store.execute("UPDATE sessions SET expires_at=?", (time.time() - 1,))
    assert client.get("/api/anomalies").status_code == 401
    client = sign_in("viewer")
    users.delete_user("test_viewer")
    assert client.get("/api/anomalies").status_code == 401


def test_repeated_wrong_passwords_are_locked_out(sign_in):
    sign_in("viewer")
    client = TestClient(main.app)
    wrong = {"username": "test_viewer", "password": "wrong"}
    assert [client.post("/api/auth/login", json=wrong).status_code for _ in range(6)] == [401] * 5 + [429]
    assert client.post("/api/auth/login", json={**wrong, "password": PASSWORD}).status_code == 429


def test_the_last_admin_cannot_be_removed(sign_in):
    client = sign_in("admin")
    assert client.delete("/api/users/test_admin").status_code == 409
    assert client.post("/api/users", json={"username": "test_admin", "password": PASSWORD, "role": "viewer"}).status_code == 409


def test_changes_are_audited_under_the_persons_name_even_with_the_service_key(sign_in):
    client = sign_in("engineer")
    client.post("/api/ric/remediate", json={"failure_mode_id": "nope"}, headers={"X-API-Key": API_KEY})
    entry = store.query("SELECT actor, action, status FROM audit ORDER BY id DESC LIMIT 1")[0]
    assert entry == {"actor": "test_engineer", "action": "POST /api/ric/remediate", "status": 422}
    assert client.get("/api/audit").json()["entries"][0]["actor"] == "test_engineer"


def test_password_is_not_stored_in_the_database(tmp_path, sign_in):
    sign_in("viewer")
    row = store.query("SELECT * FROM users")[0]
    assert PASSWORD.encode() not in row["hash"] + row["salt"] and PASSWORD not in str(row)


def test_websocket_needs_a_session_or_key(sign_in):
    with pytest.raises(WebSocketDisconnect):
        with TestClient(main.app).websocket_connect("/ws/anomalies"):
            pass
    with sign_in("viewer").websocket_connect("/ws/anomalies") as ws:
        ws.send_text('{"type": "ping"}')
        assert ws.receive_json() == {"type": "pong"}


def test_incidents_survive_a_restart(tmp_path, monkeypatch):
    path = str(tmp_path / "app.db")
    first = Store(path)
    first.add_events("incident", [{"cell_id": "A", "n": n} for n in range(150)])
    first.add_events("remediation", [{"cell_id": "A", "remediation_id": "r1"}], "sara", "remediation_id")
    monkeypatch.setattr(state, "store", Store(path))
    state.load_history()
    assert [a["n"] for a in state.anomaly_history] == list(range(149, 49, -1))
    assert state.recent_remediations[0]["remediation_id"] == "r1"


def test_the_log_is_bounded(monkeypatch):
    import core.store as module
    monkeypatch.setitem(module.KEEP, "incident", 10)
    db = Store(":memory:")
    db.add_events("incident", [{"n": n} for n in range(25)])
    assert [e["n"] for e in db.events("incident")] == list(range(24, 14, -1))
