"""
Backup of everything that cannot be rebuilt, and a restore drill that proves it works.

    python scripts/backup.py backup            # -> backups/<time>/
    python scripts/backup.py drill [folder]    # restores the newest backup into throw-away
                                               # volumes and compares it with the running stack

Live databases are copied with their own tools (SQLite online backup, `influx backup`).
Grafana's image has none, so its small database is copied as a file and then checked. Uses only images the stack already has: nothing
is downloaded. The drill never touches the live volumes. A backup holds account hashes
and all telemetry: keep it private, and keep a copy on another machine.
"""

import hashlib
import json
import subprocess
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SQLITE = {"mlflow.db": ("oran-mlflow", "/mlflow/db/mlflow.db"), "app.db": ("oran-fastapi", "/state/app.db"),
          "grafana.db": ("oran-grafana", "/var/lib/grafana/grafana.db")}
# Counted in the live database and in the restored one.
TABLES = {"mlflow.db": ("model_versions", "runs"), "app.db": ("events", "users", "audit"), "grafana.db": ("dashboard", "data_source")}
COPY = ("import sqlite3,sys; s=sqlite3.connect(sys.argv[1]); d=sqlite3.connect('/tmp/backup.db'); "
        "s.backup(d); d.close(); s.close()")
COUNT = ("import sqlite3,sys,json; c=sqlite3.connect(sys.argv[1]); "
         "assert c.execute('pragma integrity_check').fetchone()[0]=='ok'; "
         "print(json.dumps({t: c.execute('select count(*) from '+t).fetchone()[0] for t in sys.argv[2:]}))")


def docker(*args: str, **kw) -> str:
    r = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=600, **kw)
    if r.returncode:
        raise RuntimeError(f"docker {args[0]} failed: {r.stderr.strip()[-600:]}")
    return r.stdout.strip()


def image(container: str) -> str:
    return docker("inspect", "-f", "{{.Config.Image}}", container)


def influx_rows(container: str, stop: str) -> int:
    """Stored readings up to `stop`, so that data arriving during the drill does not count."""
    flux = ('from(bucket: \\"$DOCKER_INFLUXDB_INIT_BUCKET\\") |> range(start: 0, stop: ' + stop + ') '
            '|> filter(fn: (r) => r._measurement == \\"cell_metrics\\" and r._field == \\"latency_ms\\") '
            '|> group() |> count() |> keep(columns: [\\"_value\\"])')
    out = docker("exec", container, "sh", "-c",
                 f'influx query --raw -o "$DOCKER_INFLUXDB_INIT_ORG" -t "$DOCKER_INFLUXDB_INIT_ADMIN_TOKEN" "{flux}"')
    return int(out.splitlines()[-1].split(",")[-1])


def digests(folder: Path) -> dict:
    result = {}
    for f in sorted(p for p in folder.rglob("*") if p.is_file() and p.name != "manifest.json"):
        h = hashlib.sha256()
        with open(f, "rb") as stream:
            for block in iter(lambda: stream.read(1 << 20), b""):
                h.update(block)
        result[f.relative_to(folder).as_posix()] = h.hexdigest()
    return result


def backup() -> Path:
    folder = ROOT / "backups" / time.strftime("%Y%m%d_%H%M%S")
    folder.mkdir(parents=True)
    tools = image("oran-fastapi")
    manifest = {"created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "counts": {}}
    for name, (container, path) in SQLITE.items():
        if name == "grafana.db":  # no Python or sqlite3 in that image: a file copy, checked right below
            docker("cp", f"{container}:{path}", str(folder / name))
        else:
            docker("exec", container, "python", "-c", COPY, path)
            docker("cp", f"{container}:/tmp/backup.db", str(folder / name))
            docker("exec", container, "rm", "-f", "/tmp/backup.db")
        # The integrity check stops the backup if a copy is damaged.
        manifest["counts"][name] = json.loads(docker(
            "run", "--rm", "--pull=never", "--network=none", "--entrypoint=python", "-v", f"{folder}:/b",
            tools, "-c", COUNT, f"/b/{name}", *TABLES[name]))
    manifest["influx_until"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 60))
    manifest["counts"]["influxdb"] = influx_rows("oran-influxdb", manifest["influx_until"])
    docker("exec", "oran-influxdb", "sh", "-c",
           'rm -rf /tmp/backup && influx backup /tmp/backup -t "$DOCKER_INFLUXDB_INIT_ADMIN_TOKEN"')
    docker("cp", "oran-influxdb:/tmp/backup", str(folder / "influxdb"))
    docker("exec", "oran-influxdb", "rm", "-rf", "/tmp/backup")
    docker("run", "--rm", "--pull=never", "--network=none", "--entrypoint=tar", "--volumes-from", "oran-fastapi:ro",
           "-v", f"{folder}:/backup", tools, "-czf", "/backup/mlflow_artifacts.tar.gz", "-C", "/mlflow/artifacts", ".")
    manifest["counts"]["model_files"] = int(docker(
        "run", "--rm", "--pull=never", "--network=none", "--entrypoint=sh", "-v", f"{folder}:/backup:ro", tools,
        "-c", "tar -tzf /backup/mlflow_artifacts.tar.gz | grep -vc '/$'"))
    manifest["sha256"] = digests(folder)
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    size = sum(f.stat().st_size for f in folder.rglob("*") if f.is_file()) / 1e6
    print(f"Backup complete: {folder} ({size:.0f} MB)  {json.dumps(manifest['counts'])}")
    return folder


def drill(folder: Path) -> bool:
    started, manifest = time.time(), json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    checks = [("files unchanged since the backup (sha256)", digests(folder) == manifest["sha256"], "")]
    tag, tools = f"oran-drill-{uuid.uuid4().hex[:8]}", image("oran-fastapi")
    try:
        # Files into a new volume, then opened the way the services open them.
        docker("volume", "create", f"{tag}-files")
        docker("run", "--rm", "--pull=never", "--network=none", "--user=0", "--entrypoint=sh", "-v", f"{folder}:/backup:ro",
               "-v", f"{tag}-files:/restore", tools, "-c",
               "cp /backup/*.db /restore/ && mkdir /restore/artifacts && tar -xzf /backup/mlflow_artifacts.tar.gz -C /restore/artifacts")
        run = ["run", "--rm", "--pull=never", "--network=none", "--user=0", "-v", f"{tag}-files:/restore"]
        for name, tables in TABLES.items():
            got = json.loads(docker(*run, "--entrypoint=python", tools, "-c", COUNT, f"/restore/{name}", *tables))
            checks.append((f"{name} opens and has every row", got == manifest["counts"][name], json.dumps(got)))
        load = ("import sqlite3,glob,os; c=sqlite3.connect('/restore/mlflow.db'); "
                "src=c.execute(\"select v.storage_location, v.source from registered_model_aliases a join model_versions v "
                "on v.name=a.name and v.version=a.version where a.alias='champion'\").fetchone(); "
                "p=(src[0] or src[1]).split('/mlflow/artifacts/')[-1]; import mlflow; "
                "m=mlflow.pyfunc.load_model('/restore/artifacts/'+p); print(type(m).__name__)")
        try:
            loaded = docker(*run, "--entrypoint=python", tools, "-W", "ignore", "-c", load).splitlines()[-1]
        except RuntimeError as e:
            loaded = str(e)[-200:]
        checks.append(("the champion model loads from the restored files", loaded == "PyFuncModel", loaded))

        # InfluxDB into a new server.
        env = docker("inspect", "-f", "{{range .Config.Env}}{{println .}}{{end}}", "oran-influxdb").splitlines()
        env = [e for e in env if e.startswith("DOCKER_INFLUXDB_INIT_")]
        names = [a for e in env for a in ("-e", e.split("=", 1)[0])]  # values stay off the command line
        import os
        docker("run", "-d", "--pull=never", "--network=none", "--name", f"{tag}-influx", "-v", f"{tag}-influx:/var/lib/influxdb2",
               "-v", f"{folder / 'influxdb'}:/backup:ro", *names, image("oran-influxdb"),
               env={**os.environ, **dict(e.split("=", 1) for e in env)})
        for _ in range(60):
            if subprocess.run(["docker", "exec", f"{tag}-influx", "influx", "ping"], capture_output=True).returncode == 0:
                break
            time.sleep(1)
        time.sleep(3)
        docker("exec", f"{tag}-influx", "sh", "-c", 'influx restore /backup --full -t "$DOCKER_INFLUXDB_INIT_ADMIN_TOKEN"')
        rows = influx_rows(f"{tag}-influx", manifest["influx_until"])
        checks.append(("InfluxDB restores every reading", rows == manifest["counts"]["influxdb"], f"{rows} rows"))
    finally:
        subprocess.run(["docker", "rm", "-f", f"{tag}-influx"], capture_output=True)
        subprocess.run(["docker", "volume", "rm", f"{tag}-files", f"{tag}-influx"], capture_output=True)
    for name, ok, detail in checks:
        print(f"{'PASS' if ok else 'FAIL'}  {name}  {detail}")
    passed = all(ok for _, ok, _ in checks)
    (ROOT / "evaluation" / "results" / "restore_drill.json").write_text(json.dumps(
        {"backup": folder.name, "backup_created": manifest["created"], "seconds": round(time.time() - started),
         "passed": passed, "checks": [{"check": n, "passed": ok, "detail": d} for n, ok, d in checks]}, indent=1), encoding="utf-8")
    return passed


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "backup":
        backup()
    elif command == "drill":
        folders = sorted(p.parent for p in (ROOT / "backups").glob("*/manifest.json"))
        if len(sys.argv) < 3 and not folders:
            sys.exit("No backup yet: python scripts/backup.py backup")
        sys.exit(0 if drill(Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else folders[-1]) else 1)
    else:
        sys.exit(__doc__)
