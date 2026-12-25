FROM python:3.11-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir --default-timeout=300 --retries=5 -r requirements.txt

# Unprivileged account that actually runs the pipeline.
RUN useradd --create-home --uid 10001 mlops

# Scratch space the pipeline writes to: matplotlib's config/cache dir and the
# temp dir used for the confusion-matrix plot before MLflow uploads it.
ENV HOME=/home/mlops \
    MPLCONFIGDIR=/home/mlops/.cache/matplotlib \
    TMPDIR=/home/mlops/tmp
RUN mkdir -p "$MPLCONFIGDIR" "$TMPDIR" /mlflow/artifacts \
    && chown -R mlops:mlops /home/mlops /mlflow /app

COPY --chown=mlops:mlops . .
RUN chmod +x /app/docker-entrypoint.sh

# The entrypoint starts as root only to adopt the shared mlflow_artifacts
# volume, then execs the pipeline as uid 10001 (see docker-entrypoint.sh).
ENTRYPOINT ["/app/docker-entrypoint.sh"]
CMD ["python", "retraining_trigger.py"]
