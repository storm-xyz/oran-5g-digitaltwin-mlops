import collections
import json
import logging
import os
import signal
import sys
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Callable, Deque, Dict, List, Optional, Tuple

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

running = True

# Flush thresholds (configurable via env for deterministic integration tests)
MAX_BUFFER_SIZE = int(os.getenv("MAX_BUFFER_SIZE", "50"))
MAX_BUFFER_AGE_SEC = float(os.getenv("MAX_BUFFER_AGE_SEC", "5.0"))

# Backpressure: stop fetching once this many unwritten records are held, so a
# long InfluxDB outage cannot grow the retained buffer without limit.
MAX_PENDING_RECORDS = int(os.getenv("MAX_PENDING_RECORDS", "5000"))

# Bounded UI/FastAPI forwarding backlog: caps memory when FastAPI is slow/down
# or when a 5,000-record InfluxDB outage backlog flushes all at once. Oldest
# stale UI-preview frames are evicted when full while InfluxDB retains 100%.
MAX_FORWARD_BACKLOG = int(os.getenv("MAX_FORWARD_BACKLOG", "500"))

# Backoff applied after a failed flush so a persistently unavailable InfluxDB
# cannot turn the poll loop into a hot retry loop.
FLUSH_RETRY_BASE_SEC = float(os.getenv("FLUSH_RETRY_BASE_SEC", "1.0"))
FLUSH_RETRY_MAX_SEC = float(os.getenv("FLUSH_RETRY_MAX_SEC", "30.0"))

FORWARD_TIMEOUT_SEC = float(os.getenv("FORWARD_TIMEOUT_SEC", "2.0"))

API_KEY_HEADER = "X-API-Key"
API_KEY = os.getenv("API_KEY", "")

FORWARD_FAIL_LOG_INTERVAL_SEC = 30.0
FORWARD_DROP_LOG_INTERVAL_SEC = 30.0

HEARTBEAT_FILE = os.getenv("HEARTBEAT_FILE", "/tmp/pipeline_heartbeat")
STATS_FILE = os.getenv("PIPELINE_STATS_FILE", "/tmp/pipeline_stats.json")

# Forward failure accounting, shared across forwarding calls.
_forward_fail_lock = threading.Lock()
_forward_fail_total = 0
_forward_fail_streak = 0
_forward_fail_last_log = 0.0
_forward_fail_reported = False


def signal_handler(sig, frame):
    """Handles termination signals to gracefully shut down the consumer."""
    global running
    logger.info("Graceful shutdown initiated...")
    running = False


def wait_for_influxdb(writer: Any, max_wait: int = 60) -> bool:
    """Waits for InfluxDB to be healthy with a retry loop."""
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


def touch_heartbeat(path: str = HEARTBEAT_FILE) -> None:
    """
    Refreshes the liveness marker that the container healthcheck reads.
    Called only where data has genuinely reached InfluxDB.
    """
    try:
        with open(path, 'w', encoding='utf-8') as heartbeat:
            heartbeat.write(f"{int(time.time())}\n")
    except Exception as e:
        logger.debug(f"Could not update heartbeat file {path}: {e}")


def write_pipeline_stats(stats: Dict[str, Any], path: str = STATS_FILE) -> None:
    """Atomically writes pipeline backpressure & forwarding telemetry for observability/audits."""
    try:
        tmp = f"{path}.tmp"
        with open(tmp, 'w', encoding='utf-8') as fh:
            json.dump(stats, fh)
        os.replace(tmp, path)
    except Exception as e:
        logger.debug(f"Could not write pipeline stats file {path}: {e}")


def note_forward_failure(fastapi_url: str, error: Exception) -> None:
    """Records a failed forward and reports it on a throttle."""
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
                f"{counts}"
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
    """Clears the forward failure streak, reporting recovery once."""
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


def build_safe_predict_payload(record: dict) -> dict:
    """Normalizes a Kafka record into FastAPI's /predict schema."""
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
    return safe_record


def forward_to_fastapi(fastapi_url: str, api_key: str, record: dict) -> bool:
    """
    Forwards a consumed metric record to FastAPI /predict endpoint.
    Returns True on HTTP success, False on failure.
    """
    try:
        safe_record = build_safe_predict_payload(record)
        url = f"{fastapi_url}/predict"
        data = json.dumps(safe_record).encode('utf-8')
        headers = {'Content-Type': 'application/json'}
        if api_key:
            headers[API_KEY_HEADER] = api_key
        req = urllib.request.Request(url, data=data, headers=headers)
        with urllib.request.urlopen(req, timeout=FORWARD_TIMEOUT_SEC):
            pass
        note_forward_success()
        return True
    except Exception as e:
        note_forward_failure(fastapi_url, e)
        return False


class BoundedForwarder:
    """
    Ordered background forwarder with a strictly bounded queue.

    Replaces the unbounded ThreadPoolExecutor queue:
    - Caps queued records at `max_backlog` (evicting oldest stale UI-preview
      items when full so memory cannot grow without limit and live telemetry
      stays fresh after an outage).
    - Tracks exact counters for enqueued, delivered, failed, evicted/dropped
      stale records, peak backlog depth, and end-to-end forwarding lag (ms).
    """

    def __init__(
        self,
        fastapi_url: str,
        api_key: str,
        max_backlog: int = MAX_FORWARD_BACKLOG,
        send_fn: Optional[Callable[[str, str, dict], bool]] = None,
    ):
        self.fastapi_url = fastapi_url
        self.api_key = api_key
        self.max_backlog = max(1, int(max_backlog))
        self._send_fn = send_fn or forward_to_fastapi

        self._cond = threading.Condition()
        self._queue: Deque[Tuple[float, dict]] = collections.deque()
        self._closed = False

        self.enqueued_total = 0
        self.forwarded_ok_total = 0
        self.forward_failed_total = 0
        self.dropped_backlog_total = 0
        self.max_backlog_seen = 0
        self.max_lag_ms = 0.0
        self.last_lag_ms = 0.0
        self._last_drop_log = 0.0

        self._worker = threading.Thread(
            target=self._run,
            name="fastapi-bounded-forwarder",
            daemon=True,
        )
        self._worker.start()

    def enqueue_batch(self, records: List[dict]) -> int:
        """Enqueues a batch without blocking; returns number of oldest items evicted."""
        if not records:
            return 0
        evicted = 0
        now_mono = time.monotonic()
        log_drop = False
        dropped_total_snap = 0

        with self._cond:
            if self._closed:
                return 0
            for rec in records:
                self.enqueued_total += 1
                if len(self._queue) >= self.max_backlog:
                    self._queue.popleft()
                    self.dropped_backlog_total += 1
                    evicted += 1
                self._queue.append((now_mono, rec))
            qlen = len(self._queue)
            if qlen > self.max_backlog_seen:
                self.max_backlog_seen = qlen
            if evicted > 0 and (now_mono - self._last_drop_log) >= FORWARD_DROP_LOG_INTERVAL_SEC:
                self._last_drop_log = now_mono
                log_drop = True
                dropped_total_snap = self.dropped_backlog_total
            self._cond.notify()

        if log_drop:
            logger.warning(
                "FastAPI forwarding backlog reached limit (%d); evicted oldest stale UI frames "
                "(total_evicted=%d). InfluxDB persistence is unaffected (0 storage loss).",
                self.max_backlog,
                dropped_total_snap,
            )
        return evicted

    def _run(self) -> None:
        while True:
            with self._cond:
                while not self._queue and not self._closed:
                    self._cond.wait(timeout=1.0)
                if not self._queue and self._closed:
                    return
                enq_mono, rec = self._queue.popleft()

            ok = self._send_fn(self.fastapi_url, self.api_key, rec)
            lag_ms = max(0.0, (time.monotonic() - enq_mono) * 1000.0)
            with self._cond:
                self.last_lag_ms = round(lag_ms, 2)
                if lag_ms > self.max_lag_ms:
                    self.max_lag_ms = round(lag_ms, 2)
                if ok:
                    self.forwarded_ok_total += 1
                else:
                    self.forward_failed_total += 1

    def stats(self) -> Dict[str, Any]:
        with self._cond:
            return {
                "max_backlog_limit": self.max_backlog,
                "current_backlog": len(self._queue),
                "max_backlog_seen": self.max_backlog_seen,
                "enqueued_total": self.enqueued_total,
                "forwarded_ok_total": self.forwarded_ok_total,
                "forward_failed_total": self.forward_failed_total,
                "dropped_backlog_total": self.dropped_backlog_total,
                "last_lag_ms": self.last_lag_ms,
                "max_lag_ms": self.max_lag_ms,
            }

    def shutdown(self, wait: bool = False, timeout: float = 3.0) -> None:
        with self._cond:
            self._closed = True
            self._cond.notify_all()
        if wait:
            self._worker.join(timeout=timeout)


def flush_buffer(
    writer: Any,
    consumer: Any,
    forwarder: BoundedForwarder,
    buffer: list,
    heartbeat_path: str = HEARTBEAT_FILE,
) -> int:
    """
    Writes `buffer` to InfluxDB (in sub-batches of up to 1,000 points so large
    recovery flushes stay well within HTTP timeouts) and commits Kafka offsets
    only when all buffered records succeeded.

    Returns the number of persisted records (0 on InfluxDB write failure).
    """
    if not buffer:
        return 0

    chunk_size = 1000
    for start_idx in range(0, len(buffer), chunk_size):
        chunk = buffer[start_idx:start_idx + chunk_size]
        if not writer.write_batch(chunk):
            logger.error(
                f"InfluxDB write failed for buffer ({len(buffer)} pending records). "
                "Retaining buffer and NOT committing offsets; will retry."
            )
            return 0

    persisted_count = len(buffer)
    touch_heartbeat(heartbeat_path)

    try:
        consumer.commit(asynchronous=False)
    except Exception as e:
        # Data reached InfluxDB; clear buffer to avoid duplicate writes on next flush
        logger.error(f"Wrote batch to InfluxDB but failed to commit offsets: {e}")
        forwarder.enqueue_batch(list(buffer))
        buffer.clear()
        return persisted_count

    forwarder.enqueue_batch(list(buffer))
    buffer.clear()
    return persisted_count


class PipelineEngine:
    """
    Stateful Kafka -> InfluxDB + FastAPI consumer loop step engine.

    Guarantees:
    1. When `len(buffer) >= max_pending_records`, pauses assigned Kafka partitions.
    2. While paused (`poll()` returning `None`), keeps retrying InfluxDB flushes on
       exponential backoff AND immediately calls `consumer.resume()` as soon as
       `len(buffer) < max_buffer_size` — eliminating the pause/poll(None) deadlock.
    3. Re-applies `pause()` on newly assigned partitions if a rebalance occurs while paused.
    """

    def __init__(
        self,
        writer: Any,
        consumer: Any,
        forwarder: BoundedForwarder,
        *,
        max_buffer_size: int = MAX_BUFFER_SIZE,
        max_buffer_age_sec: float = MAX_BUFFER_AGE_SEC,
        max_pending_records: int = MAX_PENDING_RECORDS,
        flush_retry_base_sec: float = FLUSH_RETRY_BASE_SEC,
        flush_retry_max_sec: float = FLUSH_RETRY_MAX_SEC,
        heartbeat_path: str = HEARTBEAT_FILE,
        stats_path: str = STATS_FILE,
        time_fn: Callable[[], float] = time.time,
    ):
        self.writer = writer
        self.consumer = consumer
        self.forwarder = forwarder
        self.max_buffer_size = max(1, int(max_buffer_size))
        self.max_buffer_age_sec = float(max_buffer_age_sec)
        self.max_pending_records = max(self.max_buffer_size + 1, int(max_pending_records))
        self.flush_retry_base_sec = float(flush_retry_base_sec)
        self.flush_retry_max_sec = float(flush_retry_max_sec)
        self.heartbeat_path = heartbeat_path
        self.stats_path = stats_path
        self._now = time_fn

        self.buffer: List[dict] = []
        self.last_flush: float = self._now()
        self.flush_backoff: float = self.flush_retry_base_sec
        self.next_flush_attempt: float = 0.0
        self.paused: bool = False

        # Observability & audit counters
        self.consumed_total: int = 0
        self.persisted_total: int = 0
        self.deserialization_errors: int = 0
        self.pause_count: int = 0
        self.resume_count: int = 0
        self.max_buffered_seen: int = 0
        self.flush_failures: int = 0

    def on_assign(self, consumer: Any, partitions: list) -> None:
        """Kafka rebalance callback: preserves backpressure pause on newly assigned partitions."""
        if self.paused and partitions:
            logger.warning(
                "Rebalance assigned %d partition(s) while backpressure-paused; pausing them.",
                len(partitions),
            )
            consumer.pause(partitions)

    def sync_backpressure(self) -> None:
        """Applies pause or resume transitions based on current `len(self.buffer)`."""
        buf_len = len(self.buffer)
        if buf_len > self.max_buffered_seen:
            self.max_buffered_seen = buf_len

        if buf_len >= self.max_pending_records and not self.paused:
            assigned = self.consumer.assignment()
            logger.error(
                "%d records pending write to InfluxDB (limit=%d). "
                "Pausing Kafka consumption until backlog drains.",
                buf_len,
                self.max_pending_records,
            )
            if assigned:
                self.consumer.pause(assigned)
            self.paused = True
            self.pause_count += 1
            self.export_stats()
        elif self.paused and buf_len < self.max_buffer_size:
            assigned = self.consumer.assignment()
            if assigned:
                self.consumer.resume(assigned)
            self.paused = False
            self.resume_count += 1
            logger.info(
                "Backlog drained (buffered=%d < %d). Resumed Kafka consumption (resume_count=%d).",
                buf_len,
                self.max_buffer_size,
                self.resume_count,
            )
            self.export_stats()

    def attempt_flush(self, force: bool = False) -> bool:
        """Flushes `self.buffer` when backoff permits, then always syncs pause/resume state."""
        if not self.buffer:
            self.sync_backpressure()
            return True

        now = self._now()
        if not force and now < self.next_flush_attempt:
            return False

        persisted = flush_buffer(
            self.writer,
            self.consumer,
            self.forwarder,
            self.buffer,
            heartbeat_path=self.heartbeat_path,
        )
        if persisted > 0:
            self.persisted_total += persisted
            self.last_flush = self._now()
            self.flush_backoff = self.flush_retry_base_sec
            self.next_flush_attempt = 0.0
            self.sync_backpressure()
            self.export_stats()
            return True

        self.flush_failures += 1
        self.next_flush_attempt = self._now() + self.flush_backoff
        logger.warning(f"Next InfluxDB flush attempt in {self.flush_backoff:.1f}s.")
        self.flush_backoff = min(self.flush_backoff * 2.0, self.flush_retry_max_sec)
        self.sync_backpressure()
        self.export_stats()
        return False

    def step(self, msg: Any, partition_eof_code: Optional[int] = None) -> bool:
        """
        Processes one `consumer.poll()` outcome.
        Returns True to keep running, False only on fatal non-EOF Kafka error.
        """
        now = self._now()
        if msg is None:
            # CRITICAL FIX: While paused, poll() ALWAYS returns None. We must
            # attempt flushing whenever paused (subject to backoff) OR when buffer
            # exceeds batch size / max age, and immediately resume once drained.
            if self.buffer and (
                self.paused
                or len(self.buffer) >= self.max_buffer_size
                or (now - self.last_flush) >= self.max_buffer_age_sec
            ):
                self.attempt_flush()
            elif self.paused:
                # Defensive guard: if paused with an empty/small buffer, resume now.
                self.sync_backpressure()
            return True

        err = msg.error()
        if err:
            if partition_eof_code is not None and err.code() == partition_eof_code:
                return True
            logger.error(err)
            return False

        try:
            record = json.loads(msg.value().decode('utf-8'))
            self.buffer.append(record)
            self.consumed_total += 1
            if len(self.buffer) > self.max_buffered_seen:
                self.max_buffered_seen = len(self.buffer)

            if self.consumed_total % 100 == 0:
                logger.info(
                    "Consumed %d messages so far. Persisted: %d | Buffered: %d | Paused: %s",
                    self.consumed_total,
                    self.persisted_total,
                    len(self.buffer),
                    self.paused,
                )

            if len(self.buffer) >= self.max_buffer_size or (self._now() - self.last_flush) >= self.max_buffer_age_sec:
                self.attempt_flush()
            else:
                self.sync_backpressure()
        except json.JSONDecodeError as e:
            self.deserialization_errors += 1
            logger.error(f"Failed to deserialize message: {e}")
        except Exception as e:
            logger.error(f"Error processing message: {e}")

        return True

    def stats(self) -> Dict[str, Any]:
        return {
            "updated_at": self._now(),
            "consumed_total": self.consumed_total,
            "persisted_total": self.persisted_total,
            "buffered_records": len(self.buffer),
            "max_buffered_seen": self.max_buffered_seen,
            "paused": self.paused,
            "pause_count": self.pause_count,
            "resume_count": self.resume_count,
            "flush_failures": self.flush_failures,
            "deserialization_errors": self.deserialization_errors,
            "max_pending_records_limit": self.max_pending_records,
            "max_buffer_size": self.max_buffer_size,
            "forwarding": self.forwarder.stats(),
        }

    def export_stats(self) -> None:
        write_pipeline_stats(self.stats(), self.stats_path)


def main():
    """
    Main entry point for the Kafka consumer that writes metrics to InfluxDB
    and forwards real-time metrics to FastAPI for inference and UI updates.
    """
    from confluent_kafka import Consumer, KafkaError
    from influx_writer import InfluxWriter

    global running

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    broker = os.getenv("KAFKA_BROKER", "kafka:9092")
    topic = os.getenv("KAFKA_TOPIC", "5g_metrics")
    group_id = os.getenv("CONSUMER_GROUP", "data-pipeline-cg")
    fastapi_url = os.getenv("FASTAPI_URL", "http://fastapi-app:8000")

    logger.info("=== Starting O-RAN 5G Data Pipeline ===")
    logger.info(f"Kafka Broker: {broker} | Topic: {topic} | Group: {group_id}")
    logger.info(f"FastAPI Target: {fastapi_url} | Max Pending: {MAX_PENDING_RECORDS} | Max Forward Backlog: {MAX_FORWARD_BACKLOG}")

    if not API_KEY:
        logger.warning(
            "API_KEY is empty or unset. Forwarding to %s/predict will be rejected.",
            fastapi_url,
        )

    writer = InfluxWriter()
    if not wait_for_influxdb(writer):
        logger.error("Failed to connect to InfluxDB. Exiting.")
        sys.exit(1)

    touch_heartbeat()

    conf = {
        'bootstrap.servers': broker,
        'group.id': group_id,
        'auto.offset.reset': 'earliest',
        'enable.auto.commit': False,
    }

    consumer = Consumer(conf)
    forwarder = BoundedForwarder(fastapi_url=fastapi_url, api_key=API_KEY, max_backlog=MAX_FORWARD_BACKLOG)
    engine = PipelineEngine(writer=writer, consumer=consumer, forwarder=forwarder)
    consumer.subscribe([topic], on_assign=engine.on_assign)
    engine.export_stats()

    try:
        while running:
            msg = consumer.poll(timeout=1.0)
            if not engine.step(msg, partition_eof_code=KafkaError._PARTITION_EOF):
                break
    except Exception as e:
        logger.error(f"Unexpected error in consumer loop: {e}")
    finally:
        if engine.buffer:
            logger.info(f"Flushing remaining {len(engine.buffer)} messages before shutdown.")
            if not engine.attempt_flush(force=True):
                logger.error(
                    f"Could not persist final {len(engine.buffer)} records. Offsets were not "
                    "committed, so these messages will be re-consumed on restart."
                )

        forwarder.shutdown(wait=False)
        consumer.close()
        writer.close()
        logger.info("Shutdown complete.")


if __name__ == '__main__':
    main()
