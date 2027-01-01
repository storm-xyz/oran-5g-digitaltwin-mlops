"""
Accounts and login sessions.

Create or reset an account (the password is read from stdin, never from the command line):

    docker exec -i -u 1000 oran-fastapi python -m core.users admin admin
"""

import hashlib
import re
import secrets
import sys
import threading
import time
from typing import Any, Dict, List, Optional

from core.store import now_iso, store

ROLES = {"viewer": 1, "engineer": 2, "admin": 3}
SESSION_HOURS = 12
MIN_PASSWORD = 10
MAX_FAILURES, FAILURE_WINDOW_SEC = 5, 300

_failures: Dict[str, List[float]] = {}
_failures_lock = threading.Lock()


def _hash(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2 ** 14, r=8, p=1)


_NO_USER = (b"0" * 16, _hash("no such user", b"0" * 16))  # same work whether or not the name exists


def set_user(username: str, password: str, role: str) -> None:
    if not re.fullmatch(r"[A-Za-z0-9_.-]{3,32}", username):
        raise ValueError("Username: 3 to 32 letters, digits, dot, dash or underscore")
    if role not in ROLES:
        raise ValueError(f"Role must be one of {list(ROLES)}")
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"Password needs at least {MIN_PASSWORD} characters")
    salt = secrets.token_bytes(16)
    store.execute(
        "INSERT INTO users (username, role, salt, hash, created_at) VALUES (?,?,?,?,?) "
        "ON CONFLICT (username) DO UPDATE SET role=excluded.role, salt=excluded.salt, hash=excluded.hash",
        (username, role, salt, _hash(password, salt), now_iso()))
    store.execute("DELETE FROM sessions WHERE username=?", (username,))


def list_users() -> List[Dict[str, Any]]:
    return store.query("SELECT username, role, created_at FROM users ORDER BY username")


def delete_user(username: str) -> bool:
    return store.execute("DELETE FROM users WHERE username=?", (username,)) > 0


def login(username: str, password: str, client: str) -> Optional[str]:
    """Session token, or None for a wrong name or password. PermissionError when locked out."""
    key, now = f"{username.lower()}|{client}", time.time()
    with _failures_lock:
        for k in [k for k, times in _failures.items() if now - times[-1] > FAILURE_WINDOW_SEC]:
            del _failures[k]
        if len(_failures.get(key, ())) >= MAX_FAILURES:
            raise PermissionError("Too many failed attempts. Try again in 5 minutes.")
    row = store.query("SELECT salt, hash FROM users WHERE username=?", (username,))
    salt, expected = (row[0]["salt"], row[0]["hash"]) if row else _NO_USER
    if not (secrets.compare_digest(_hash(password, salt), expected) and row):
        with _failures_lock:
            _failures.setdefault(key, []).append(now)
        return None
    with _failures_lock:
        _failures.pop(key, None)
    token = secrets.token_urlsafe(32)
    store.execute("DELETE FROM sessions WHERE expires_at < ?", (now,))
    store.execute("INSERT INTO sessions VALUES (?,?,?)", (_token_hash(token), username, now + SESSION_HOURS * 3600))
    return token


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def session_user(token: Optional[str]) -> Optional[Dict[str, str]]:
    if not token:
        return None
    rows = store.query("SELECT u.username, u.role FROM sessions s JOIN users u USING (username) "
                       "WHERE s.token_hash=? AND s.expires_at > ?", (_token_hash(token), time.time()))
    return rows[0] if rows else None


def logout(token: str) -> None:
    store.execute("DELETE FROM sessions WHERE token_hash=?", (_token_hash(token),))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: python -m core.users <username> <viewer|engineer|admin>   (password on stdin)")
    try:
        set_user(sys.argv[1], sys.stdin.readline().rstrip("\r\n"), sys.argv[2])
    except ValueError as e:
        sys.exit(str(e))
    print(f"Account '{sys.argv[1]}' saved with role {sys.argv[2]}.")
