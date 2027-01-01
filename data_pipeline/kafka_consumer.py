import os
import itertools
import json
import time
import signal
import logging
import sys
import threading
import http.client
import urllib.request
import urllib.error
from collections import deque
from datetime import datetime, timezone
from confluent_kafka import Consumer, KafkaError, KafkaException
from influx_writer import InfluxWriter

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

running = True

# Flush thresholds
MAX_BUFFER_SIZE = 50
MAX_BUFFER_AGE_SEC = float(os.getenv("MAX_BUFFER_AGE_SEC", "1"))

# Backpressure: stop fetching once this many unwritten records are held, so a
# long InfluxDB outage cannot grow the retained buffer without limit.
MAX_PENDING_RECORDS = int(os.getenv("MAX_PENDING_RECORDS", "5000"))

# Backoff applied after a failed flush so a persistently unavailable InfluxDB
# cannot turn the poll loop into a hot retry loop.
FLUSH_RETRY_BASE_SEC = 1.0
FLUSH_RETRY_MAX_SEC = 30.0

# Live forwarding to FastAPI: one ordered worker behind a bounded queue. During a
# FastAPI outage the worker retries the oldest record; once the queue is full the
# oldest record is dropped and counted. InfluxDB already holds every record, so a
# drop costs one live prediction, never stored telemetry.
FORWARD_QUEUE_MAX = int(os.getenv("FORWARD_QUEUE_MAX", "1000"))
FORWARD_RETRY_BASE_SEC = 0.5
FORWARD_RETRY_MAX_SEC = 5.0
# Readings go to FastAPI in batches: as many as are waiting, up to this many. The
# timeout covers a full batch; a retry after a timeout is safe, FastAPI skips readings
# it has already processed.
FORWARD_BATCH_MAX = int(os.getenv("FORWARD_BATCH_MAX", "200"))
FORWARD_TIMEOUT_SEC = 10

# FastAPI protects /api/ingest with an APIKeyHeader dependency; without this header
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

# A record is "late" when it is handled more than this long after it was measured.
LATE_AFTER_SEC = float(os.getenv("LATE_AFTER_SEC", "30"))
# Delivery counters, rewritten every few seconds for monitoring and outage tests.
STATS_FILE = os.getenv("STATS_FILE", "/tmp/pipeline_stats.json")
STATS_INTERVAL_SEC = 2.0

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
                f"FastAPI rejected forwarding to {fastapi_url}/api/ingest with "
                f"HTTP {error.code} {error.reason}: the {API_KEY_HEADER} header is "
                "missing or does not match the server's API_KEY environment variable. "
                "Live predictions and WebSocket alerts will NOT reach the UI until the "
                f"same API_KEY is set on both services. {counts}"
            )
            return
        logger.warning(
            f"Forwarding to {fastapi_url}/api/ingest failed with HTTP {error.code} "
            f"{error.reason}. {counts}"
        )
        return

    logger.warning(
        f"Could not forward record to FastAPI ({fastapi_url}/api/ingest): "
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


def to_reading(record: dict) -> dict:
    """The fields FastAPI needs, with defaults for missing ones. Raises on values that are not numbers."""
    reading = {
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
        reading["source_hour"] = float(record["source_hour"])
    if record.get("timestamp"):
        reading["timestamp"] = str(record["timestamp"])
    if record.get("ran_command_id") is not None:
        reading["ran_command_id"] = int(record["ran_command_id"])
    return reading


def forward_to_fastapi(fastapi_url: str, api_key: str, records: list) -> tuple:
    """
    Sends a batch of readings to FastAPI for inference, ordered as received.

    Returns (result, rejected): "ok" with the number of readings FastAPI refused,
    "retry" (unreachable or 5xx), or "rejected" (the whole request was refused, so
    sending it again cannot help).
    """
    readings, unusable = [], 0
    for record in records:
        try:
            readings.append(to_reading(record))
        except (TypeError, ValueError, OverflowError) as e:
            unusable += 1
            logger.error(f"Reading not forwarded, bad value: {e}")
    if not readings:
        return "ok", unusable
    try:
        headers = {'Content-Type': 'application/json'}
        if api_key:
            headers[API_KEY_HEADER] = api_key
        req = urllib.request.Request(f"{fastapi_url}/api/ingest", data=json.dumps(readings).encode('utf-8'), headers=headers)
        with urllib.request.urlopen(req, timeout=FORWARD_TIMEOUT_SEC) as response:
            refused = json.loads(response.read()).get("rejected", [])
        if refused:
            logger.error(f"FastAPI refused {len(refused)} of {len(readings)} readings, first: {refused[0]}")
        note_forward_success()
        return "ok", unusable + len(refused)
    except Exception as e:
        note_forward_failure(fastapi_url, e)
        if isinstance(e, urllib.error.HTTPError):
            return ("retry" if e.code >= 500 else "rejected"), 0
        # URLError, timeouts and reset connections are OSErrors; anything else is bad data.
        return ("retry" if isinstance(e, (OSError, http.client.HTTPException)) else "rejected"), 0


def record_age_sec(record: dict):
    """Seconds since the record was measured, or None without a usable timestamp."""
    try:
        measured = datetime.fromisoformat(str(record["timestamp"]).replace("Z", "+00:00"))
        if measured.tzinfo is None:
            measured = measured.replace(tzinfo=timezone.utc)
        return time.time() - measured.timestamp()
    except (KeyError, ValueError):
        return None


class Forwarder:
    """
    Ordered delivery to FastAPI on one thread, behind a bounded queue.

    submit() never blocks the poll loop. Every submitted record ends in exactly one
    counter: forwarded, rejected, dropped_overflow or dropped_shutdown.
    """

    def __init__(self, send, max_queue: int = FORWARD_QUEUE_MAX, batch: int = FORWARD_BATCH_MAX):
        self._send = send
        self._batch = batch
        self._max = max_queue
        self._queue = deque()
        self._cond = threading.Condition()
        self._stopping = threading.Event()
        self.stats = {"submitted": 0, "forwarded": 0, "forwarded_late": 0, "forward_max_delay_sec": 0.0,
                      "rejected": 0, "retries": 0, "dropped_overflow": 0, "dropped_shutdown": 0}
        self._thread = threading.Thread(target=self._run, name="fastapi-forward", daemon=True)
        self._thread.start()

    def submit(self, records: list) -> None:
        with self._cond:
            for record in records:
                if len(self._queue) >= self._max:
                    self._queue.popleft()
                    self.stats["dropped_overflow"] += 1
                self._queue.append(record)
                self.stats["submitted"] += 1
            self._cond.notify()

    def snapshot(self) -> dict:
        with self._cond:
            return {**self.stats, "queued": len(self._queue)}

    def _run(self) -> None:
        backoff = FORWARD_RETRY_BASE_SEC
        while True:
            with self._cond:
                while not self._queue and not self._stopping.is_set():
                    self._cond.wait()
                if self._stopping.is_set():
                    return
                batch = list(itertools.islice(self._queue, self._batch))
            result, refused = self._send(batch)
            with self._cond:
                # An overflow may have dropped the oldest of them while they were being sent.
                sent = {id(r) for r in batch}
                done = 0
                while result != "retry" and self._queue and id(self._queue[0]) in sent:
                    record = self._queue.popleft()
                    done += 1
                    age = record_age_sec(record) if result == "ok" else None
                    if age is not None:
                        self.stats["forward_max_delay_sec"] = max(self.stats["forward_max_delay_sec"], round(age, 1))
                        self.stats["forwarded_late"] += age > LATE_AFTER_SEC
                if result == "retry":
                    self.stats["retries"] += 1
                else:
                    refused = done if result == "rejected" else min(refused, done)
                    self.stats["rejected"] += refused
                    self.stats["forwarded"] += done - refused
            if result == "retry":
                self._stopping.wait(backoff)
                backoff = min(backoff * 2, FORWARD_RETRY_MAX_SEC)
            else:
                backoff = FORWARD_RETRY_BASE_SEC

    def close(self) -> None:
        self._stopping.set()
        with self._cond:
            self._cond.notify_all()
        self._thread.join(timeout=FORWARD_TIMEOUT_SEC + 1)
        with self._cond:
            self.stats["dropped_shutdown"] += len(self._queue)
            self._queue.clear()


def apply_backpressure(consumer: Consumer, pending: int, paused: bool) -> bool:
    """
    Pauses fetching while too many unwritten records are held and resumes once they
    are written. Must run on every loop turn: a paused consumer returns no messages,
    so a check that only runs after a message would never resume.
    """
    if pending >= MAX_PENDING_RECORDS:
        if not paused:
            logger.error(f"{pending} records pending write to InfluxDB. "
                         "Pausing consumption until the backlog drains.")
        # Repeated each turn: partitions assigned by a rebalance start unpaused.
        consumer.pause(consumer.assignment())
        return True
    if paused and pending < MAX_BUFFER_SIZE:
        logger.info("Backlog drained. Resuming consumption.")
        consumer.resume(consumer.assignment())
        return False
    if paused:
        consumer.pause(consumer.assignment())
    return paused


def write_stats(stats: dict) -> None:
    """Atomically publishes the counters. Never raises, like touch_heartbeat()."""
    try:
        with open(STATS_FILE + ".tmp", "w") as f:
            json.dump(stats, f)
        os.replace(STATS_FILE + ".tmp", STATS_FILE)
    except OSError as e:
        logger.debug(f"Could not write {STATS_FILE}: {e}")


def flush_buffer(writer: InfluxWriter, consumer: Consumer, forwarder: Forwarder,
                 buffer: list, stats: dict) -> bool:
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
    stats["written"] += len(buffer)
    for age in filter(None, map(record_age_sec, buffer)):
        stats["written_late"] += age > LATE_AFTER_SEC
        stats["write_max_delay_sec"] = max(stats["write_max_delay_sec"], round(age, 1))

    try:
        consumer.commit(asynchronous=False)
    except Exception as e:
        # The data is in InfluxDB but the offsets are not committed. Keeping the
        # records buffered would duplicate them, so drop the buffer and let the
        # next successful commit advance the offsets.
        logger.error(f"Wrote batch to InfluxDB but failed to commit offsets: {e}")
        forwarder.submit(buffer)
        buffer.clear()
        return False

    # Forward only the records that actually reached InfluxDB.
    forwarder.submit(buffer)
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
            f"{fastapi_url}/api/ingest will be rejected with HTTP 403, so the UI will "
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

    forwarder = Forwarder(lambda records: forward_to_fastapi(fastapi_url, API_KEY, records))
    stats = {"consumed": 0, "invalid": 0, "written": 0, "written_late": 0, "write_max_delay_sec": 0.0,
             "pauses": 0, "resumes": 0, "max_pending": 0}

    buffer = []
    last_flush = time.time()
    last_stats = 0.0
    fatal = False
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
        if flush_buffer(writer, consumer, forwarder, buffer, stats):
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

            if msg is not None and msg.error():
                error = msg.error()
                if error.fatal():
                    raise KafkaException(error)
                # Broker outages are reported here too; the client reconnects by itself.
                if error.code() != KafkaError._PARTITION_EOF:
                    logger.error(error)
            elif msg is not None:
                try:
                    record = json.loads(msg.value().decode('utf-8'))
                    if not isinstance(record, dict):
                        raise ValueError("not a JSON object")
                    buffer.append(record)
                    stats["consumed"] += 1
                    if stats["consumed"] % 100 == 0:
                        logger.info(f"Consumed {stats['consumed']} messages so far. Buffered: {len(buffer)}")
                except (ValueError, AttributeError) as e:  # bad JSON, bad UTF-8, empty message
                    stats["invalid"] += 1
                    logger.error(f"Skipping unreadable message: {e}")

            # Everything below runs on every turn, with or without a new message.
            if buffer and (len(buffer) >= MAX_BUFFER_SIZE
                           or time.time() - last_flush >= MAX_BUFFER_AGE_SEC):
                attempt_flush()

            stats["max_pending"] = max(stats["max_pending"], len(buffer))
            was_paused, paused = paused, apply_backpressure(consumer, len(buffer), paused)
            stats["pauses"] += paused and not was_paused
            stats["resumes"] += was_paused and not paused

            if time.time() - last_stats >= STATS_INTERVAL_SEC:
                last_stats = time.time()
                write_stats({**stats, "pending": len(buffer), "paused": paused,
                             "forward": forwarder.snapshot(), "at": last_stats})

    except Exception as e:
        logger.error(f"Unexpected error in consumer loop: {e}")
        fatal = True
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

        forwarder.close()
        write_stats({**stats, "pending": len(buffer), "paused": paused,
                     "forward": forwarder.snapshot(), "at": time.time()})
        logger.info(f"Final counters: {stats} forward={forwarder.snapshot()}")

        consumer.close()
        writer.close()
        logger.info("Shutdown complete.")
    if fatal:
        sys.exit(1)  # let the restart policy start a fresh consumer

if __name__ == '__main__':
    main()
