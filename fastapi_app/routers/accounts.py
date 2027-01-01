"""
Sign-in, accounts, audit trail, and the two plain pages that need no UI build.
"""

from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from core import users
from core.security import SESSION_COOKIE, Caller, require_admin, require_engineer, require_viewer
from core.store import store

router = APIRouter(tags=["Accounts & Audit"])
PAGES = Path(__file__).resolve().parents[1] / "pages"


class LoginRequest(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=256)


class UserRequest(LoginRequest):
    role: str = "viewer"


@router.get('/login', include_in_schema=False)
def login_page():
    return FileResponse(PAGES / "login.html", headers={"Cache-Control": "no-store"})


@router.get('/ops', include_in_schema=False)
def operations_page():
    return FileResponse(PAGES / "ops.html", headers={"Cache-Control": "no-store"})


@router.post('/api/auth/login')
def login(body: LoginRequest, request: Request, response: Response):
    client = request.headers.get("x-real-ip") or (request.client.host if request.client else "?")
    try:
        token = users.login(body.username, body.password, client)
    except PermissionError as e:
        raise HTTPException(status_code=429, detail=str(e)) from e
    if token is None:
        store.audit(body.username, None, "login failed", None, 401, client)
        raise HTTPException(status_code=401, detail="Wrong username or password")
    user = users.session_user(token)
    store.audit(user["username"], user["role"], "login", None, 200, client)
    response.set_cookie(SESSION_COOKIE, token, max_age=users.SESSION_HOURS * 3600, httponly=True, samesite="lax",
                        secure=request.headers.get("x-forwarded-proto", request.url.scheme) == "https")
    return user


@router.post('/api/auth/logout')
def logout(request: Request, response: Response, _: Caller = Depends(require_viewer)):
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        users.logout(token)
    response.delete_cookie(SESSION_COOKIE)
    return {"status": "signed out"}


@router.get('/api/auth/me')
def me(caller: Caller = Depends(require_viewer)):
    return {"username": caller.name, "role": caller.role}


@router.get('/api/auth/admin', include_in_schema=False)
def admin_check(caller: Caller = Depends(require_admin)):
    """Used by nginx auth_request to protect MLflow and Prometheus behind admin login."""
    return {"username": caller.name, "role": caller.role}


@router.get('/api/users')
def get_users(_: Caller = Depends(require_admin)):
    return {"users": users.list_users(), "roles": list(users.ROLES)}


@router.post('/api/users')
def save_user(body: UserRequest, _: Caller = Depends(require_admin)):
    """Creates an account, or resets the password and role of an existing one."""
    if body.role != "admin" and _is_last_admin(body.username):
        raise HTTPException(status_code=409, detail="This is the only admin account")
    try:
        users.set_user(body.username, body.password, body.role)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    return {"username": body.username, "role": body.role}


@router.delete('/api/users/{username}')
def remove_user(username: str, _: Caller = Depends(require_admin)):
    if _is_last_admin(username):
        raise HTTPException(status_code=409, detail="This is the only admin account")
    if not users.delete_user(username):
        raise HTTPException(status_code=404, detail="No such account")
    return {"deleted": username}


def _is_last_admin(username: str) -> bool:
    return [u["username"] for u in users.list_users() if u["role"] == "admin"] == [username]


@router.get('/api/audit')
def audit_trail(limit: int = 100, _: Caller = Depends(require_engineer)):
    return {"entries": store.query("SELECT ts, actor, role, action, target, status, ip FROM audit "
                                   "ORDER BY id DESC LIMIT ?", (max(1, min(limit, 1000)),))}


@router.get('/api/incidents')
def incidents(limit: int = 50, offset: int = 0, cell_id: Optional[str] = None):
    """The stored incident log (survives restarts), newest first."""
    return {"total": store.count_events("incident", cell_id),
            "incidents": store.events("incident", max(1, min(limit, 500)), max(0, offset), cell_id)}
