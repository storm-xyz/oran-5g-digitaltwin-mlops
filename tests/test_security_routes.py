"""
Every mutating HTTP route must refuse requests without a valid X-API-Key.
Routes are enumerated from the app, so a new unprotected one fails this test.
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
    if method in {"post", "put", "patch", "delete"}
)


def test_there_are_mutating_routes():
    assert len(ROUTES) >= 8, ROUTES


@pytest.mark.parametrize("method,path", ROUTES)
@pytest.mark.parametrize("key", [None, "wrong"])
def test_rejects_without_valid_key(method, path, key):
    client = TestClient(main.app)  # no `with`: startup (model load) is not needed
    url = re.sub(r"\{[^}]+\}", "1", path)
    response = client.request(method, url, headers={"X-API-Key": key} if key else {})
    assert response.status_code == 401, f"{method} {path} -> {response.status_code}"
