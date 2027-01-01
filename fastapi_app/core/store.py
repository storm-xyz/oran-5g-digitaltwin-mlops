"""
Durable application state: incidents, actions, injected faults, users, sessions
and the audit trail, in one SQLite file (APP_DB, on its own Docker volume).

One connection behind a lock: the API is a single process, and every write is
small. Call from a worker thread (run_in_threadpool), not from the event loop.
"""

import json
import os
import sqlite3
import threading
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

KEEP = {"incident": 100000, "remediation": 5000, "chaos": 5000, "warning": 20000,
        "oran5g_xapp": 5000, "oran5g_drift": 1000, "oran5g_stream": 5000,
        "oran5g_error_monitor": 1000, "oran5g_retrain_queue": 500}
KEEP_AUDIT = 20000

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY, kind TEXT NOT NULL, ref TEXT, ts TEXT NOT NULL,
    cell_id TEXT, actor TEXT, payload TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS events_kind ON events (kind, id);
CREATE INDEX IF NOT EXISTS events_ref ON events (kind, ref);
CREATE TABLE IF NOT EXISTS users (
    username TEXT PRIMARY KEY, role TEXT NOT NULL, salt BLOB NOT NULL, hash BLOB NOT NULL,
    created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY, username TEXT NOT NULL REFERENCES users (username) ON DELETE CASCADE,
    expires_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY, ts TEXT NOT NULL, actor TEXT NOT NULL, role TEXT,
    action TEXT NOT NULL, target TEXT, status INTEGER, ip TEXT);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, path: str):
        self.path = path
        self._lock = threading.RLock()
        self._db = sqlite3.connect(path, check_same_thread=False, timeout=10)
        self._db.row_factory = sqlite3.Row
        with self._lock, self._db:
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute("PRAGMA foreign_keys=ON")
            self._db.executescript(SCHEMA)

    def execute(self, sql: str, args: tuple = ()) -> int:
        with self._lock, self._db:
            return self._db.execute(sql, args).rowcount

    def query(self, sql: str, args: tuple = ()) -> List[Dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._db.execute(sql, args)]

    # ---- incidents, remediations, injected faults ----
    def add_events(self, kind: str, payloads: List[Dict[str, Any]], actor: Optional[str] = None,
                   ref_key: Optional[str] = None) -> None:
        rows = [(kind, p.get(ref_key) if ref_key else None, p.get("timestamp") or now_iso(),
                 p.get("cell_id"), actor, json.dumps(p, default=str)) for p in payloads]
        with self._lock, self._db:
            self._db.executemany(
                "INSERT INTO events (kind, ref, ts, cell_id, actor, payload) VALUES (?,?,?,?,?,?)", rows)
            self._db.execute(
                "DELETE FROM events WHERE kind=? AND id <= "
                "(SELECT id FROM events WHERE kind=? ORDER BY id DESC LIMIT 1 OFFSET ?)",
                (kind, kind, KEEP[kind]))

    def update_event(self, kind: str, ref: str, payload: Dict[str, Any]) -> None:
        self.execute("UPDATE events SET payload=? WHERE kind=? AND ref=?",
                     (json.dumps(payload, default=str), kind, ref))

    def events(self, kind: str, limit: int = 100, offset: int = 0,
               cell_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """Newest first."""
        where, args = "kind=?", [kind]
        if cell_id:
            where, args = where + " AND cell_id=?", args + [cell_id]
        rows = self.query(f"SELECT payload FROM events WHERE {where} ORDER BY id DESC LIMIT ? OFFSET ?",
                          (*args, limit, offset))
        return [json.loads(r["payload"]) for r in rows]

    def count_events(self, kind: str, cell_id: Optional[str] = None) -> int:
        if cell_id:
            return self.query("SELECT COUNT(*) n FROM events WHERE kind=? AND cell_id=?", (kind, cell_id))[0]["n"]
        return self.query("SELECT COUNT(*) n FROM events WHERE kind=?", (kind,))[0]["n"]

    # ---- audit ----
    def audit(self, actor: str, role: Optional[str], action: str, target: Optional[str],
              status: int, ip: Optional[str]) -> None:
        with self._lock, self._db:
            self._db.execute("INSERT INTO audit (ts, actor, role, action, target, status, ip) VALUES (?,?,?,?,?,?,?)",
                             (now_iso(), actor, role, action, target, status, ip))
            self._db.execute("DELETE FROM audit WHERE id <= (SELECT MAX(id) FROM audit) - ?", (KEEP_AUDIT,))


# Unset (tests, local runs): a private in-memory database.
store = Store(os.getenv("APP_DB") or ":memory:")
