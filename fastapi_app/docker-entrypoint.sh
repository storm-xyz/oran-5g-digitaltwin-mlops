#!/bin/sh
# FastAPI entrypoint — ensure the shared mlflow_artifacts volume is writable
# before dropping to the unprivileged appuser.
set -e

ARTIFACT_DIR=/mlflow/artifacts

# Accounts and the incident log: readable by the application user only.
if [ "$(id -u)" = "0" ] && [ -d /state ]; then
    chown -R 1000:1000 /state
    chmod 700 /state
fi

if [ "$(id -u)" = "0" ] && [ -d "$ARTIFACT_DIR" ]; then
    # MLflow's load_model writes registered_model_meta lazily, so the appuser needs
    # write access. It gets it through the shared artifact group (gid 10001), and
    # setgid makes new directories keep that group. Nobody else may write.
    if ! { chgrp -R 10001 "$ARTIFACT_DIR" && chmod -R ug+rwX,o-w "$ARTIFACT_DIR" \
            && find "$ARTIFACT_DIR" -type d -exec chmod g+s {} +; }; then
        echo "entrypoint: WARNING could not set group permissions on $ARTIFACT_DIR" >&2
    fi
    # Loading a model writes registered_model_meta into its artifact dir. The
    # training service must be able to rewrite that file when it scores the
    # champion, otherwise every later challenger is rejected as unscorable.
    umask 002
    exec setpriv --reuid=1000 --regid=1000 --init-groups "$@"
fi

exec "$@"
