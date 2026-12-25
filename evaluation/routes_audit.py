"""
Live route, auth-enforcement, and nginx security audit against the running stack.

Discovers every route from /openapi.json so no endpoint is skipped:
  - Every GET route is called and verified (HTTP 200, valid JSON where expected, no 500s).
  - Every mutating POST route is called WITHOUT X-API-Key and WITH a wrong key
    and must reject both (401/403).
  - Edge nginx (http://127.0.0.1) is checked for security headers and to ensure
    sensitive files (/.env, /.git/config, /credentials.sh) are not served.

    python evaluation/routes_audit.py
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API_BASE = os.getenv("API_BASE", "http://127.0.0.1:8000").rstrip("/")
EDGE_BASE = os.getenv("EDGE_BASE", "http://127.0.0.1").rstrip("/")
OUT = ROOT / "evaluation" / "results" / "routes_audit.json"


def req(url: str, method: str = "GET", headers=None, body=None, timeout: int = 15):
    hdrs = dict(headers or {})
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    r = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return resp.status, dict(resp.headers.items()), raw
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        return e.code, dict(e.headers.items()), raw


def main() -> int:
    checks = []

    def add(group, name, passed, detail=""):
        checks.append({"group": group, "check": name, "passed": bool(passed), "detail": str(detail)})
        print(f"{'PASS' if passed else 'FAIL'}  [{group}] {name}  {detail}")

    # 1. OpenAPI route discovery
    status, _, raw = req(f"{API_BASE}/openapi.json")
    assert status == 200, f"openapi.json -> {status}"
    spec = json.loads(raw)

    # Get a real cell_id for parameterized GET routes like /api/explain/{cell_id}
    s_cells, _, r_cells = req(f"{API_BASE}/api/metrics/cells")
    sample_cell = "POUT02_e12"
    if s_cells == 200:
        cells = json.loads(r_cells)
        if isinstance(cells, dict) and cells:
            sample_cell = next(iter(cells.keys()))

    get_routes = []
    post_routes = []
    for path, methods in sorted(spec.get("paths", {}).items()):
        for m in sorted(methods.keys()):
            if m.upper() == "GET":
                get_routes.append(path)
            elif m.upper() == "POST":
                post_routes.append(path)

    # 2. Test EVERY GET route
    for path in get_routes:
        resolved = path.replace("{cell_id}", sample_cell)
        per_timeout = 45 if path.startswith("/api/copilot/") else 20
        t0 = time.time()
        try:
            st, _, body = req(f"{API_BASE}{resolved}", timeout=per_timeout)
        except Exception as e:
            add("get_route", f"GET {path}", False, f"EXCEPTION: {e}")
            continue
        ms = round((time.time() - t0) * 1000, 1)
        ok = st == 200
        # Also verify valid JSON for non-root routes
        if ok and path not in ("/docs", "/redoc"):
            try:
                json.loads(body)
            except Exception as e:
                ok = False
                st = f"{st} (invalid json: {e})"
        add("get_route", f"GET {path}", ok, f"HTTP {st} ({ms} ms)")

    # 3. Test EVERY POST route rejects missing AND invalid API key
    for path in post_routes:
        resolved = path.replace("{version}", "1")
        st_no, _, _ = req(f"{API_BASE}{resolved}", method="POST", body={})
        st_bad, _, _ = req(
            f"{API_BASE}{resolved}",
            method="POST",
            headers={"X-API-Key": "invalid-test-key-000"},
            body={},
        )
        add(
            "auth_enforcement",
            f"POST {path} rejects missing key",
            st_no in (401, 403),
            f"HTTP {st_no}",
        )
        add(
            "auth_enforcement",
            f"POST {path} rejects invalid key",
            st_bad in (401, 403),
            f"HTTP {st_bad}",
        )

    # 4. Edge nginx security headers & proxy check
    st_edge, hdrs_edge, html_edge = req(f"{EDGE_BASE}/")
    hdrs_lower = {k.lower(): v for k, v in hdrs_edge.items()}
    add("nginx_edge", "GET / serves React UI", st_edge == 200 and "<html" in html_edge.lower(), f"HTTP {st_edge}")
    for h in ("x-frame-options", "x-content-type-options", "referrer-policy"):
        add("nginx_edge", f"Security header {h}", h in hdrs_lower, hdrs_lower.get(h, "MISSING"))

    st_proxy, _, raw_proxy = req(f"{EDGE_BASE}/api/models/status")
    add("nginx_edge", "GET /api/models/status proxied", st_proxy == 200 and "model_version" in raw_proxy, f"HTTP {st_proxy}")

    st_health, _, _ = req(f"{EDGE_BASE}/nginx-health")
    add("nginx_edge", "GET /nginx-health", st_health == 200, f"HTTP {st_health}")

    # Sensitive files must NOT expose secrets (SPA fallback returns index.html, not secret contents)
    for secret_path, forbidden_marker in (
        ("/.env", "INFLUXDB_TOKEN="),
        ("/.git/config", "[core]"),
        ("/credentials.sh", "API_KEY="),
    ):
        st_s, _, body_s = req(f"{EDGE_BASE}{secret_path}")
        leaked = forbidden_marker in body_s
        add("nginx_secret_guard", f"GET {secret_path} does not leak secret", not leaked, f"HTTP {st_s}, leaked={leaked}")

    summary = {
        "total_get_routes": len(get_routes),
        "total_post_routes": len(post_routes),
        "total_checks": len(checks),
        "passed": sum(1 for c in checks if c["passed"]),
        "failed": sum(1 for c in checks if not c["passed"]),
    }
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "api_base": API_BASE,
        "edge_base": EDGE_BASE,
        "summary": summary,
        "checks": checks,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("SUMMARY:", json.dumps(summary))
    return 0 if summary["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
