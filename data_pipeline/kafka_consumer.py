import os
import json
import time
import signal
import logging
import sys
import threading
import urllib.request
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from confluent_kafka import Consumer, KafkaError, KafkaException
from influx_writer import InfluxWriter

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

running = True

# Flush thresholds
MAX_BUFFER_SIZE = 50
MAX_BUFFER_AGE_SEC = 5.0

# Backpressure: stop fetching once this many unwritten records are held, so a
# long InfluxDB outage cannot grow the retained buffer without limit.
MAX_PENDING_RECORDS = 5000

# Backoff applied after a failed flush so a persistently unavailable InfluxDB
# cannot turn the poll loop into a hot retry loop.
FLUSH_RETRY_BASE_SEC = 1.0
FLUSH_RETRY_MAX_SEC = 30.0

# Single ordered forwarding worker preserves chronological arrival at FastAPI
# without blocking the Kafka poll loop.
FORWARD_WORKERS = 1
FORWARD_TIMEOUT_SEC = 2

# FastAPI protects /predict with an APIKeyHeader dependency; without this header
# every forward is rejected with HTTP 403 and the UI never sees a live prediction.
# Read once at import: forwarding runs per record on a thread pool, so an
# os.getenv() call on that path would be pure overhead.
API_KEY_HEADER = "X-API-Key"
API_KEY = os.getenv("API_KEY", "")

# Forward failures are counted and reported on a throttle rather than per record:
# at the incoming record rate a line per failure would bury every other log entry,
# while staying silent (the old logger.debug) hid a total forwarding outage.
FORWARD_FAIL_LOG_INTERVAL_SEC = 30.0

# Liveness marker for the container healthcheck. It is refreshed only when a batch
# actually reaches InfluxDB, so a dead Kafka or a dead InfluxDB lets it go stale and
# the container turns unhealthy instead of reporting a bare "Up". /tmp is used
# because the image runs as an unprivileged uid that cannot write elsewhere.
HEARTBEAT_FILE = os.getenv("HEARTBEAT_FILE", "/tmp/pipeline_heartbeat")

# Forward failure accounting, shared across the forwarding worker threads.
_forward_fail_lock = threading.Lock()
_forward_fail_total = 0
_forward_fail_streak = 0
_forward_fail_last_log = 0.0
_forward_fail_reported = False

def signal_handler(sig, frame):
    """
    Handles termination signals to gracefully shut down the consumer.
    """
    global running
    logger.info("Graceful shutdown initiated...")
    running = False

def wait_for_influxdb(writer: InfluxWriter, max_wait: int = 60) -> bool:
    """
    Waits for InfluxDB to be healthy with a retry loop.
    """
    start_time = time.time()
    while time.time() - start_time < max_wait:
        if writer.health_check():
            logger.info("InfluxDB is healthy.")
            return True
        logger.info("Waiting for InfluxDB to become available...")
        time.sleep(2)
    logger.error("InfluxDB not healthy after max wait time.")
    return False

def field_or_default(record: dict, key: str, default):
    """
    Reads a field, applying the default only when the key is absent or None.
    A legitimate 0.0 (idle cell, outage) is preserved rather than replaced by a
    fake "healthy" default.
    """
    value = record.get(key, default)
    return default if value is None else value


def touch_heartbeat() -> None:
    """
    Refreshes the liveness marker that the container healthcheck reads.

    Called only where data has genuinely reached InfluxDB, so the file's age is a
    real measure of whether the pipeline is flowing. Never raises: a filesystem
    problem must not stop consumption.
    """
    try:
        with open(HEARTBEAT_FILE, 'w') as heartbeat:
            heartbeat.write(f"{int(time.time())}\n")
    except Exception as e:
        logger.debug(f"Could not update heartbeat file {HEARTBEAT_FILE}: {e}")


def note_forward_failure(fastapi_url: str, error: Exception) -> None:
    """
    Records a failed forward and reports it on a throttle.

    The very first failure is logged immediately, then at most once every
    FORWARD_FAIL_LOG_INTERVAL_SEC, so a persistently unreachable FastAPI cannot
    flood the log. An HTTP 401/403 is a misconfiguration rather than a transient
    outage, so it is reported at ERROR and names the header that is wrong.
    """
    global _forward_fail_total, _forward_fail_streak, _forward_fail_last_log
    global _forward_fail_reported

    with _forward_fail_lock:
        _forward_fail_total += 1
        _forward_fail_streak += 1
        total = _forward_fail_total
        streak = _forward_fail_streak
        now = time.time()
        if total > 1 and (now - _forward_fail_last_log) < FORWARD_FAIL_LOG_INTERVAL_SEC:
            return
        _forward_fail_last_log = now
        _forward_fail_reported = True

    counts = f"({streak} consecutive, {total} total forward failures)"

    if isinstance(error, urllib.error.HTTPError):
        if error.code in (401, 403):
            logger.error(
                f"FastAPI rejected forwarding to {fastapi_url}/predict with "
                f"HTTP {error.code} {error.reason}: the {API_KEY_HEADER} header is "
                "missing or does not match the server's API_KEY environment variable. "
                "Live predictions and WebSocket alerts will NOT reach the UI until the "
                f"same API_KEY is set on both services. {counts}"
            )
            return
        logger.warning(
            f"Forwarding to {fastapi_url}/predict failed with HTTP {error.code} "
            f"{error.reason}. {counts}"
        )
        return

    logger.warning(
        f"Could not forward record to FastAPI ({fastapi_url}/predict): "
        f"{type(error).__name__}: {error}. {counts}"
    )


def note_forward_success() -> None:
    """
    Clears the forward failure streak, reporting recovery once if the preceding
    failures were loud enough to have been logged.
    """
    global _forward_fail_streak, _forward_fail_reported

    with _forward_fail_lock:
        if _forward_fail_streak == 0 and not _forward_fail_reported:
            return
        streak = _forward_fail_streak
        reported = _forward_fail_reported
        _forward_fail_streak = 0
        _forward_fail_reported = False

    if reported:
        logger.info(
            f"Forwarding to FastAPI recovered after {streak} consecutive failures."
        )


def forward_to_fastapi(fastapi_url: str, api_key: str, record: dict) -> None:
    """
    Forwards a consumed metric record to FastAPI /predict endpoint.
    This updates FastAPI's latest_metrics_store and triggers real-time WebSocket alerts.
    Best-effort: any failure is counted and reported on a throttle, never raised, so
    consumption continues.
    """
    try:
        # Ensure required fields exist with defaults before sending to FastAPI
        safe_record = {
            "cell_id": str(field_or_default(record, "cell_id", "cell_unknown")),
            "gnb_id": str(field_or_default(record, "gnb_id", "gnb_oran_01")),
            "prb_util_dl": float(field_or_default(record, "prb_util_dl", 40.0)),
            "prb_util_ul": float(field_or_default(record, "prb_util_ul", 25.0)),
            "cqi_avg": float(field_or_default(record, "cqi_avg", 11.0)),
            "rsrp_avg": float(field_or_default(record, "rsrp_avg", -85.0)),
            "rsrq_avg": float(field_or_default(record, "rsrq_avg", -9.0)),
            "sinr_avg": float(field_or_default(record, "sinr_avg", 18.0)),
            "connected_ues": int(float(field_or_default(record, "connected_ues", 50))),
            "dl_throughput_mbps": float(field_or_default(record, "dl_throughput_mbps", 15.0)),
            "ul_throughput_mbps": float(field_or_default(record, "ul_throughput_mbps", 2.0)),
            "latency_ms": float(field_or_default(record, "latency_ms", 10.0)),
            "packet_loss_rate": float(field_or_default(record, "packet_loss_rate", 0.0)),
            "handover_success_rate": float(field_or_default(record, "handover_success_rate", 99.0)),
            "kpi_rrc_sr": float(field_or_default(record, "kpi_rrc_sr", 99.9)),
            "kpi_dcr": float(field_or_default(record, "kpi_dcr", 0.0)),
            "kpi_erab_sr": float(field_or_default(record, "kpi_erab_sr", 99.9)),
            "cell_availability": float(field_or_default(record, "cell_availability", 100.0)),
            "csfb_sr": float(field_or_default(record, "csfb_sr", 100.0)),
            "kpi_hosr_inter_freq": float(field_or_default(record, "kpi_hosr_inter_freq", 100.0)),
            "kpi_hosr_inter_rat": float(field_or_default(record, "kpi_hosr_inter_rat", 100.0)),
        }
        if record.get("source_hour") is not None:
            safe_record["source_hour"] = float(record["source_hour"])
        url = f"{fastapi_url}/predict"
        data = json.dumps(safe_record).encode('utf-8')
        headers = {'Content-Type': 'application/json'}
        if api_key:
            headers[API_KEY_HEADER] = api_key
        req = urllib.request.Request(url, data=data, headers=headers)
        with urllib.request.urlopen(req, timeout=FORWARD_TIMEOUT_SEC) as response:
            pass
        note_forward_success()
    except Exception as e:
        note_forward_failure(fastapi_url, e)


def forward_batch_async(executor: ThreadPoolExecutor, fastapi_url: str, api_key: str,
                        records: list) -> None:
    """
    Submits a batch of successfully written records to the forwarding thread pool.
    Submission never blocks the poll loop and never raises into it, so a slow or
    unavailable FastAPI cannot exceed max.poll.interval.ms or stop consumption.
    """
    for record in records:
        try:
            executor.submit(forward_to_fastapi, fastapi_url, api_key, record)
        except Exception as e:
            logger.debug(f"Could not submit record for forwarding: {e}")


def flush_buffer(writer: InfluxWriter, consumer: Consumer, executor: ThreadPoolExecutor,
                 fastapi_url: str, api_key: str, buffer: list) -> bool:
    """
    Writes the buffer to InfluxDB and only commits offsets when the write succeeded.

    On success the batch is forwarded to FastAPI and the buffer is cleared.
    On failure the buffer and the uncommitted offsets are left intact so the same
    records are retried; nothing is dropped.

    Returns:
        bool: True if the batch was persisted and offsets committed.
    """
    if not writer.write_batch(buffer):
        logger.error(
            f"InfluxDB write failed for {len(buffer)} records. "
            "Retaining buffer and NOT committing offsets; will retry."
        )
        return False

    # The batch is persisted, which is exactly what the healthcheck means by
    # "healthy"; refresh the marker before the commit so a commit problem is
    # reported through the logs rather than by faking a dead pipeline.
    touch_heartbeat()

    try:
        consumer.commit(asynchronous=False)
    except Exception as e:
        # The data is in InfluxDB but the offsets are not committed. Keeping the
        # records buffered would duplicate them, so drop the buffer and let the
        # next successful commit advance the offsets.
        logger.error(f"Wrote batch to InfluxDB but failed to commit offsets: {e}")
        forward_batch_async(executor, fastapi_url, api_key, buffer)
        buffer.clear()
        return False

    # Forward only the records that actually reached InfluxDB.
    forward_batch_async(executor, fastapi_url, api_key, buffer)
    buffer.clear()
    return True


def main():
    """
    Main entry point for the Kafka consumer that writes metrics to InfluxDB
    and forwards real-time metrics to FastAPI for inference and UI updates.
    """
    global running
    
    # Register signal handlers for graceful shutdown
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    # Read configuration from environment
    broker = os.getenv("KAFKA_BROKER", "kafka:9092")
    topic = os.getenv("KAFKA_TOPIC", "5g_metrics")
    group_id = os.getenv("CONSUMER_GROUP", "data-pipeline-cg")
    fastapi_url = os.getenv("FASTAPI_URL", "http://fastapi-app:8000")

    # Print startup banner
    logger.info("=== Starting O-RAN 5G Data Pipeline ===")
    logger.info(f"Kafka Broker: {broker}")
    logger.info(f"Kafka Topic: {topic}")
    logger.info(f"Consumer Group: {group_id}")
    logger.info(f"FastAPI Target: {fastapi_url}")
    logger.info(f"Heartbeat File: {HEARTBEAT_FILE}")

    if not API_KEY:
        logger.warning(
            "API_KEY is empty or unset. Forwarding to "
            f"{fastapi_url}/predict will be rejected with HTTP 403, so the UI will "
            "NOT receive live predictions or WebSocket alerts. Set the same API_KEY "
            "on this service and on fastapi-app. Continuing: InfluxDB writing is "
            "unaffected."
        )

    writer = InfluxWriter()
    if not wait_for_influxdb(writer):
        logger.error("Failed to connect to InfluxDB. Exiting.")
        sys.exit(1)

    # Mark liveness up front so the container can pass its healthcheck during the
    # start period, before the first batch is large or old enough to flush.
    touch_heartbeat()

    conf = {
        'bootstrap.servers': broker,
        'group.id': group_id,
        'auto.offset.reset': 'earliest',
        'enable.auto.commit': False
    }

    consumer = Consumer(conf)
    consumer.subscribe([topic])

    executor = ThreadPoolExecutor(max_workers=FORWARD_WORKERS,
                                  thread_name_prefix="fastapi-forward")

    buffer = []
    last_flush = time.time()
    msg_count = 0
    flush_backoff = FLUSH_RETRY_BASE_SEC
    next_flush_attempt = 0.0
    paused = False

    def attempt_flush() -> bool:
        """
        Flushes the buffer if the backoff window has elapsed, updating the
        retry schedule. Offsets advance only when the write actually succeeded.
        """
        nonlocal last_flush, flush_backoff, next_flush_attempt
        now = time.time()
        if now < next_flush_attempt:
            return False
        if flush_buffer(writer, consumer, executor, fastapi_url, API_KEY, buffer):
            last_flush = time.time()
            flush_backoff = FLUSH_RETRY_BASE_SEC
            next_flush_attempt = 0.0
            return True
        # Failed: retain buffer/offsets and back off exponentially so the poll
        # loop does not spin retrying a downed InfluxDB.
        next_flush_attempt = time.time() + flush_backoff
        logger.warning(f"Next InfluxDB flush attempt in {flush_backoff:.1f}s.")
        flush_backoff = min(flush_backoff * 2, FLUSH_RETRY_MAX_SEC)
        return False

    try:
        while running:
            msg = consumer.poll(timeout=1.0)

            if msg is None:
                # Check if buffer needs to be flushed due to timeout
                if buffer and (time.time() - last_flush) >= MAX_BUFFER_AGE_SEC:
                    attempt_flush()
                continue

            if msg.error():
                if msg.error().code() == KafkaError._PARTITION_EOF:
                    continue
                else:
                    logger.error(msg.error())
                    break

            try:
                # Deserialize message
                record = json.loads(msg.value().decode('utf-8'))
                buffer.append(record)
                msg_count += 1

                # Log consumption stats
                if msg_count % 100 == 0:
                    logger.info(f"Consumed {msg_count} messages so far. Buffered: {len(buffer)}")

                # Flush buffer if size >= threshold or max age elapsed
                if len(buffer) >= MAX_BUFFER_SIZE or (time.time() - last_flush) >= MAX_BUFFER_AGE_SEC:
                    attempt_flush()

                # Backpressure: pause fetching while unwritten records pile up.
                if len(buffer) >= MAX_PENDING_RECORDS and not paused:
                    logger.error(
                        f"{len(buffer)} records pending write to InfluxDB. "
                        "Pausing consumption until the backlog drains."
                    )
                    consumer.pause(consumer.assignment())
                    paused = True
                elif paused and len(buffer) < MAX_BUFFER_SIZE:
                    logger.info("Backlog drained. Resuming consumption.")
                    consumer.resume(consumer.assignment())
                    paused = False

            except json.JSONDecodeError as e:
                logger.error(f"Failed to deserialize message: {e}")
            except Exception as e:
                logger.error(f"Error processing message: {e}")

    except Exception as e:
        logger.error(f"Unexpected error in consumer loop: {e}")
    finally:
        # Flush remaining buffer on shutdown
        if buffer:
            logger.info(f"Flushing remaining {len(buffer)} messages before shutdown.")
            next_flush_attempt = 0.0
            if not attempt_flush():
                logger.error(
                    f"Could not persist final {len(buffer)} records. Offsets were not "
                    "committed, so these messages will be re-consumed on restart."
                )

        executor.shutdown(wait=False)

        consumer.close()
        writer.close()
        logger.info("Shutdown complete.")

if __name__ == '__main__':
    main()
