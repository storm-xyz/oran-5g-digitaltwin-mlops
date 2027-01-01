"""
Final live acceptance run, start to finish on the local stack:
clean restart -> fault -> RCA -> simulated remediation -> retraining -> gate ->
rollback -> failure recovery. Volumes are kept and nothing is built or downloaded.

    python evaluation/acceptance.py      # restarts this stack; about 10 minutes

Writes evaluation/results/ACCEPTANCE.md with the code version, model versions and
every check. The long outage is separate: evaluation/outage_test.py.
"""

import hashlib
import json
import subprocess
import sys
import time
from datetime import datetime, timezone

from e2e_lifecycle import ROOT, call

RESULTS = ROOT / "evaluation" / "results"
COMPOSE = ["docker", "compose", "-f", "docker-compose.yaml", "-f", "docker-compose.code.yaml",
           "-f", "docker-compose.oran5g.yaml"]
CODE_DIRS = ("digital_twin", "data_pipeline", "fastapi_app", "mlops_pipeline")
STAGES = (("Fault → detection → RCA → simulated remediation, upload, forecast", "demo.py", "demo.json"),
          ("Retraining → gate → register → serving → rollback", "e2e_lifecycle.py", "e2e_lifecycle.json"),
          ("Failure recovery: MLflow, InfluxDB, Kafka", "recovery.py", "recovery.json"))


def run(*args, **kw):
    return subprocess.run(args, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", **kw)


def code_hash():
    digest = hashlib.sha256()
    for path in sorted(p for d in CODE_DIRS for p in (ROOT / d).rglob("*.py") if "__pycache__" not in p.parts):
        digest.update(path.relative_to(ROOT).as_posix().encode() + path.read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()[:12]


def ready():
    try:
        return call("/api/forecast")[1].get("status") == "ok" and call("/model/info")[1].get("model_version")
    except Exception:
        return None


def stream_5g(when, seconds=120):
    """New 5G flows keep coming out of Kafka: the count grows by 3 within the time given."""
    t0, first, last = time.time(), None, None
    while time.time() - t0 < seconds:
        try:
            last = call("/api/5g/stream/recent?limit=5")[1]["total_persisted"]
            first = last if first is None else first
            if last >= first + 3:
                break
        except Exception:
            pass
        time.sleep(3)
    moved = first is not None and last >= first + 3
    return {"check": f"{when}: the 5G stream delivers new flows", "passed": moved,
            "detail": f"{first} -> {last} stored flows in {round(time.time() - t0)}s"}


def main():
    commit = run("git", "rev-parse", "--short", "HEAD").stdout.strip()
    changed = len(run("git", "status", "--porcelain").stdout.splitlines())
    began, code = time.time(), code_hash()
    for step in (["down"], ["up", "-d", "--no-build", "--pull", "never"]):
        r = run(*COMPOSE, *step, timeout=600)
        if r.returncode:
            print(r.stderr[-1500:])
            return 1
    version = None
    while not version and time.time() - began < 420:
        time.sleep(5)
        version = ready()
    restart = {"check": "clean restart: a model is served and live readings arrive", "passed": bool(version),
               "detail": f"v{version} after {round(time.time() - began)}s"}
    print(restart, flush=True)

    stages = [("Clean restart", [restart, stream_5g("clean restart")])]
    print(stages[0][1][1], flush=True)
    for title, script, output in STAGES if version else ():
        t0 = time.time()
        r = run(sys.executable, "-X", "utf8", f"evaluation/{script}", timeout=1500)
        fresh = (RESULTS / output).exists() and (RESULTS / output).stat().st_mtime >= t0
        checks = json.loads((RESULTS / output).read_text(encoding="utf-8"))["checks"] if fresh else []
        if r.returncode and all(c["passed"] for c in checks):
            checks.append({"check": f"{script} finished", "passed": False, "detail": r.stderr[-300:]})
        stages.append((title, checks))
        print(f"{script}: {sum(c['passed'] for c in checks)}/{len(checks)}", flush=True)

    if version:
        stages[-1][1].append(stream_5g("after the MLflow, InfluxDB and Kafka outages"))
        print(stages[-1][1][-1], flush=True)
    every = [c for _, checks in stages for c in checks]
    passed = sum(c["passed"] for c in every)
    L = ["# Final live acceptance run", "",
         f"- Run: {datetime.now(timezone.utc).isoformat()} on local Docker Desktop, {round((time.time() - began) / 60)} minutes",
         f"- Code: git `{commit}` plus {changed} uncommitted files; SHA-256 of the service code `{code}`",
         f"- Model served: v{version} at the start, v{call('/model/info')[1].get('model_version')} at the end",
         f"- Result: **{passed}/{len(every)} checks passed**", "",
         "Remediation runs on a simulated RAN: no real RAN is attached. Its outcome is measured from the readings that follow the action."]
    for title, checks in stages:
        L += ["", f"## {title}", "", "| Check | Result | Detail |", "|---|---|---|"]
        L += [f"| {c['check']} | {'pass' if c['passed'] else 'FAIL'} | {str(c['detail']).replace('|', '/')[:120]} |" for c in checks]
    (RESULTS / "ACCEPTANCE.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    return 0 if passed == len(every) and len(stages) == len(STAGES) + 1 else 1


if __name__ == "__main__":
    raise SystemExit(main())
