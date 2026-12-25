#!/bin/sh
# FastAPI entrypoint — ensure the shared mlflow_artifacts volume is writable
# before dropping to the unprivileged appuser.
set -e

ARTIFACT_DIR=/mlflow/artifacts

if [ "$(id -u)" = "0" ] && [ -d "$ARTIFACT_DIR" ]; then
    # Make all existing model directories world-writable so the appuser can
    # create registered_model_meta (which MLflow's load_model writes lazily).
    chmod -R a+rwX "$ARTIFACT_DIR" 2>/dev/null || true
    # Loading a model writes registered_model_meta into its artifact dir. The
    # training service must be able to rewrite that file when it scores the
    # champion, otherwise every later challenger is rejected as unscorable.
    umask 000
    exec setpriv --reuid=1000 --regid=1000 --init-groups "$@"
fi

exec "$@"
