#!/bin/sh
# Drop privileges before running the pipeline.
#
# MLflow here is started with --default-artifact-root /mlflow/artifacts and
# WITHOUT --serve-artifacts, so this container writes model artifacts straight
# into the shared mlflow_artifacts volume. That volume is created root-owned by
# the mlflow server, so the unprivileged user cannot write to it until the
# mountpoint is adopted. Do that as root, then hand off to the mlops user.
set -e

APP_UID=10001
APP_GID=10001
ARTIFACT_DIR=/mlflow/artifacts

if [ "$(id -u)" = "0" ]; then
    if [ -d "$ARTIFACT_DIR" ]; then
        # Best-effort: a read-only or already-adopted mount must not block startup.
        if [ "$(stat -c '%u' "$ARTIFACT_DIR")" != "$APP_UID" ]; then
            echo "entrypoint: adopting $ARTIFACT_DIR for uid $APP_UID" >&2
            if chown -R "$APP_UID:$APP_GID" "$ARTIFACT_DIR" 2>/dev/null; then
                # fastapi-app writes this same volume as its own non-root user.
                # Group-write + setgid on directories lets any account added to
                # gid $APP_GID keep publishing models here.
                chmod -R g+rwX,o-w "$ARTIFACT_DIR" 2>/dev/null || true
                find "$ARTIFACT_DIR" -type d -exec chmod 2775 {} + 2>/dev/null || true
            else
                echo "entrypoint: WARNING could not chown $ARTIFACT_DIR — artifact logging may fail" >&2
            fi
        fi
    fi
    # umask 002: run dirs created later by this process must stay group-writable
    # (the one-time chmod above cannot touch directories that do not exist yet),
    # otherwise fastapi-app (a member of gid 10001) cannot write
    # registered_model_meta inside freshly trained model dirs.
    umask 002
    # exec so the pipeline stays PID 1 and keeps receiving SIGTERM directly.
    exec setpriv --reuid="$APP_UID" --regid="$APP_GID" --clear-groups "$@"
fi

# Already unprivileged (e.g. compose set `user:`) — nothing to adjust.
umask 002
exec "$@"
