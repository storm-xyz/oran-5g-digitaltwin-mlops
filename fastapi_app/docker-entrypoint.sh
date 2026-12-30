#!/bin/sh
# FastAPI entrypoint — ensure the shared mlflow_artifacts volume is writable
# before dropping to the unprivileged appuser.
set -e

ARTIFACT_DIR=/mlflow/artifacts

if [ "$(id -u)" = "0" ] && [ -d "$ARTIFACT_DIR" ]; then
    # Adopt shared artifacts under group 10001 (shared with mlops-pipeline)
    # with setgid + umask 002 and NO world-write bits (o-w).
    chgrp -R 10001 "$ARTIFACT_DIR" 2>/dev/null || true
    chmod -R g+rwX,o-w "$ARTIFACT_DIR" 2>/dev/null || true
    find "$ARTIFACT_DIR" -type d -exec chmod 2775 {} + 2>/dev/null || true
    umask 002
    exec setpriv --reuid=1000 --regid=10001 --init-groups "$@"
fi

umask 002
exec "$@"
