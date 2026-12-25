FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# The ~334 MB Dataset_Clean_ML.csv is deliberately NOT copied into the image.
# Bind-mount it read-only at /data/Dataset_Clean_ML.csv (see DATASET_PATH).
RUN mkdir -p /data

# Run as an unprivileged user instead of root.
RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin appuser \
    && chown -R appuser:appuser /app /data

COPY --chown=appuser:appuser . .

USER appuser

ENV DATASET_PATH=/data/Dataset_Clean_ML.csv \
    PYTHONUNBUFFERED=1

CMD ["python", "kafka_producer.py"]
