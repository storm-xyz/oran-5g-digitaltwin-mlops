FROM python:3.11-slim
WORKDIR /app

# /app is bind-mounted from the host at runtime, so the app cannot write .pyc
# files there as a non-root user. Skip bytecode instead of failing noisily.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir --default-timeout=300 --retries=5 -r requirements.txt
COPY . .

# Run as an unprivileged user. UPLOAD_DIR resolves to /uploaded_data (main.py:147),
# so that directory must exist and be owned by the runtime user.
# Group 10001 mirrors the gid the mlops-pipeline entrypoint gives the shared
# mlflow_artifacts volume (setgid + g+rwX), so appuser can write
# registered_model_meta into freshly trained model dirs without root.
RUN groupadd -g 10001 mlartifacts \
    && useradd --create-home --shell /usr/sbin/nologin -G mlartifacts appuser \
    && mkdir -p /uploaded_data \
    && chown -R appuser:appuser /uploaded_data /app \
    && chmod +x /app/docker-entrypoint.sh

# Start as root so the entrypoint can fix shared volume permissions,
# then drop to appuser before running uvicorn.
EXPOSE 8000
ENTRYPOINT ["/app/docker-entrypoint.sh"]
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]

