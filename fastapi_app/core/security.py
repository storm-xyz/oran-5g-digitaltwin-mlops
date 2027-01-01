"""
Who may call what.

People sign in and get a session cookie (viewer < engineer < admin). The other
services of the stack send the shared X-API-Key and act as "service".
Everything needs one of the two, except the paths in OPEN_PATHS.
"""

import secrets
from dataclasses import dataclass
from typing import Optional

from fastapi import HTTPException, Request, Security
from fastapi.security import APIKeyHeader
from starlette.requests import HTTPConnection

from core.config import API_KEY, API_KEY_NAME
from core.users import ROLES, session_user

SESSION_COOKIE = "oran_session"
# /ops is an empty page: its data comes from the API, which does check.
# /metrics is scraped by Prometheus inside the Docker network; nginx does not expose it.
OPEN_PATHS = {"/ops", "/health", "/api/health", "/metrics", "/login", "/api/auth/login",
              "/pages/page.css", "/pages/session.js"}

api_key_header = APIKeyHeader(name=API_KEY_NAME, auto_error=False)  # shown in the OpenAPI page


@dataclass
class Caller:
    name: str
    role: str

    def can(self, role: str) -> bool:
        return self.role == "service" or (role != "service" and ROLES[self.role] >= ROLES[role])


def identify(conn: HTTPConnection) -> Optional[Caller]:
    """The signed-in user, else the service key, else None. Reads the session database."""
    key = conn.headers.get(API_KEY_NAME)
    key_ok = bool(API_KEY and key) and secrets.compare_digest(key.encode("utf-8"), API_KEY.encode("utf-8"))
    user = session_user(conn.cookies.get(SESSION_COOKIE))
    if user:
        # A valid key adds its rights, but the action stays under the person's name.
        return Caller(user["username"], "service" if key_ok else user["role"])
    return Caller("service", "service") if key_ok else None


def require_role(role: str):
    async def check(request: Request, _key: Optional[str] = Security(api_key_header)) -> Caller:
        caller = getattr(request.state, "caller", None)
        if caller is None:
            raise HTTPException(status_code=401, detail="Sign in, or send a valid X-API-Key header")
        if not caller.can(role):
            raise HTTPException(status_code=403, detail=f"This action needs the {role} role")
        return caller
    return check


require_viewer = require_role("viewer")
require_engineer = require_role("engineer")
require_admin = require_role("admin")
require_service = require_role("service")
