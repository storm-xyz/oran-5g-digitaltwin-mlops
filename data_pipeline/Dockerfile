FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir --default-timeout=300 --retries=5 -r requirements.txt

# Run as an unprivileged user instead of root.
RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin appuser \
    && chown -R appuser:appuser /app

COPY --chown=appuser:appuser *.py .

USER appuser

ENV PYTHONUNBUFFERED=1

CMD ["python", "kafka_consumer.py"]
