"""
Every HTTP route except the few in OPEN_PATHS must refuse requests that carry neither
a login session nor a valid X-API-Key. Routes are enumerated from the app, so a new unprotected one fails this test.
"""

import os
import re
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "fastapi_app"))
os.environ["API_KEY"] = "test-key-for-route-enumeration"

import main  # noqa: E402

# From the OpenAPI schema: newer FastAPI no longer flattens routers into app.routes.
ROUTES = sorted(
    (method.upper(), path)
    for path, operations in main.app.openapi()["paths"].items()
    for method in operations
    if path not in main.OPEN_PATHS
)


def test_routes_are_found():
    assert len(ROUTES) >= 35, ROUTES
    assert main.OPEN_PATHS == {"/ops", "/health", "/api/health", "/metrics", "/login", "/api/auth/login",
                               "/pages/page.css", "/pages/session.js"}


@pytest.mark.parametrize("method,path", ROUTES)
@pytest.mark.parametrize("key", [None, "wrong"])
def test_rejects_without_valid_key(method, path, key):
    client = TestClient(main.app)  # no `with`: startup (model load) is not needed
    url = re.sub(r"\{[^}]+\}", "1", path)
    response = client.request(method, url, headers={"X-API-Key": key} if key else {})
    assert response.status_code == 401, f"{method} {path} -> {response.status_code}"
