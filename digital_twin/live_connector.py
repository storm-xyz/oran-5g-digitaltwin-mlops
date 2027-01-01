"""
Entry point for a live data source: puts measurements into the same Kafka topic
the replayed dataset uses, so everything after it works unchanged.

Two ways in:
  folder  drop a CSV export (the dataset's columns, ';' or ',') into /incoming.
          It is moved to processed/ or rejected/ (with a .reason.txt) afterwards.
  HTTP    POST /telemetry with X-API-Key and a JSON list of objects using the
          dataset's column names. The answer says how many were accepted.

Each row needs Time, Cell_Name and the four KPIs the fault rule depends on. A source
that measures radio KPIs can send them under the names in RADIO; the others are
estimated exactly like in the replay and listed in estimated_kpis.
"""

import csv
import hmac
import json
import logging
import math
import os
import signal
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from confluent_kafka import KafkaException, Producer

import config
from twin_engine import row_to_metrics

logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(name)s: %(message)s')
logger = logging.getLogger('live_connector')

INCOMING = Path(os.getenv('INCOMING_DIR', '/incoming'))
HEARTBEAT_FILE = os.getenv('HEARTBEAT_FILE', '/tmp/twin_heartbeat')
PORT = int(os.getenv('CONNECTOR_PORT', '8100'))
API_KEY = os.getenv('API_KEY', '')
MAX_BODY = 5 * 1024 * 1024
REQUIRED = ('Time', 'Cell_Name', 'KPI_RRC_SR', 'KPI_DCR', 'KPI_HOSR', 'Cell_Availability')
PERCENT = ('KPI_RRC_SR', 'KPI_DCR', 'KPI_ERAB_SR', 'KPI_HOSR', 'KPI_HOSR_InterFreq', 'KPI_HOSR_InterRAT',
           'Cell_Availability', 'CSFB_SR')
RADIO = {'prb_util_dl': (0, 100), 'prb_util_ul': (0, 100), 'cqi_avg': (1, 15), 'rsrp_avg': (-140, -44),
         'rsrq_avg': (-20, -3), 'sinr_avg': (-10, 35), 'connected_ues': (0, 1000), 'latency_ms': (0, 10000),
         'packet_loss_rate': (0, 100)}
stop = threading.Event()


def parse_row(row: dict) -> dict:
    """One checked reading. Raises ValueError naming the column that is wrong."""
    row = {str(k).strip().lstrip('\ufeff'): v for k, v in row.items() if k is not None}
    for column in REQUIRED:
        if row.get(column) in (None, ''):
            raise ValueError(f'{column} is missing')
    for column in PERCENT + ('KPI_Thrp_DL_Mbps', 'KPI_Thrp_UL_Mbps'):
        if row.get(column) in (None, ''):
            continue
        try:
            value = float(row[column])
        except (TypeError, ValueError):
            raise ValueError(f'{column} is not a number') from None
        if not math.isfinite(value) or value < 0 or (column in PERCENT and value > 100):
            raise ValueError(f'{column}={value} is out of range')
        row[column] = str(value)  # row_to_metrics takes text; a numeric 0 would read as missing
    metrics = row_to_metrics(row)
    if metrics is None or metrics['source_hour'] is None:
        raise ValueError('Time is not an ISO date and time')
    if not 1 <= len(metrics['cell_id']) <= 128:
        raise ValueError('Cell_Name must have 1 to 128 characters')
    estimated = []
    for name, (low, high) in RADIO.items():
        if row.get(name) in (None, ''):
            estimated.append(name)
            continue
        try:
            value = float(row[name])
        except (TypeError, ValueError):
            raise ValueError(f'{name} is not a number') from None
        if not low <= value <= high:
            raise ValueError(f'{name}={value} is out of range')
        metrics[name] = int(value) if name == 'connected_ues' else value
    metrics.update(source='live', estimated_kpis=estimated, measured_at=str(row['Time']).strip())
    return metrics


class Publisher:
    def __init__(self):
        self._producer = None
        self._lock = threading.Lock()  # the folder and HTTP threads take turns

    def send(self, readings: list) -> None:
        """Returns only when the broker has stored every reading; raises otherwise."""
        errors = []

        def delivered(error, _message):
            if error is not None:
                errors.append(str(error))

        with self._lock:
            if self._producer is None:
                self._producer = Producer({'bootstrap.servers': config.KAFKA_BROKER, 'acks': 'all',
                                           # Not idempotent: a Kafka restart would then disable the producer.
                                           # A repeated reading does no harm, cell and time identify it.
                                           'max.in.flight.requests.per.connection': 1, 'message.timeout.ms': 15000})
            try:
                for reading in readings:
                    while True:
                        try:
                            self._producer.produce(config.KAFKA_TOPIC, key=reading['cell_id'].encode(),
                                                   value=json.dumps(reading).encode(), callback=delivered)
                            break
                        except BufferError:
                            self._producer.poll(0.5)
                left = self._producer.flush(20)
            except (KafkaException, SystemError) as e:  # SystemError: how the client library raises from flush()
                self._producer = None
                raise KafkaException(str(e)) from e
            if left or errors:
                self._producer = None
                raise KafkaException(f'{left + len(errors)} of {len(readings)} readings not stored: {errors[:1]}')


def parse_file(path: Path) -> list:
    with open(path, newline='', encoding='utf-8-sig') as f:
        header = f.readline()
        f.seek(0)
        reader = csv.DictReader(f, delimiter=';' if header.count(';') > header.count(',') else ',')
        readings = []
        for number, row in enumerate(reader, start=2):
            try:
                readings.append(parse_row(row))
            except ValueError as e:
                raise ValueError(f'line {number}: {e}') from None
    if not readings:
        raise ValueError('the file has no rows')
    return readings


def take_file(path: Path, publisher: Publisher) -> str:
    """A file is taken whole or not at all, so it can be corrected and dropped again."""
    try:
        readings = parse_file(path)
    except (ValueError, csv.Error) as e:  # UnicodeDecodeError is a ValueError
        (INCOMING / 'rejected' / f'{path.name}.reason.txt').write_text(str(e), encoding='utf-8')
        path.replace(INCOMING / 'rejected' / path.name)
        logger.error(f'{path.name} rejected: {e}')
        return 'rejected'
    publisher.send(readings)
    path.replace(INCOMING / 'processed' / path.name)
    logger.info(f'{path.name}: {len(readings)} readings sent')
    return 'processed'


def watch_folder(publisher: Publisher) -> None:
    sizes = {}
    while not stop.wait(2):
        try:
            Path(HEARTBEAT_FILE).write_text(str(int(time.time())))
            for path in sorted(INCOMING.glob('*.csv')):
                size = path.stat().st_size
                if sizes.get(path) == size:  # unchanged since the last look: fully copied
                    sizes.pop(path)
                    take_file(path, publisher)
                else:
                    sizes[path] = size
        except (OSError, KafkaException) as e:
            logger.error(f'Will retry: {type(e).__name__}: {e}')


def handler(publisher: Publisher):
    class Handler(BaseHTTPRequestHandler):
        def answer(self, status: int, body: dict) -> None:
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            self.answer(200 if self.path == '/health' else 404, {'status': 'healthy' if self.path == '/health' else 'not found'})

        def do_POST(self):
            if self.path != '/telemetry':
                return self.answer(404, {'detail': 'not found'})
            if not API_KEY or not hmac.compare_digest(self.headers.get('X-API-Key', '').encode(), API_KEY.encode()):
                return self.answer(401, {'detail': 'Missing or invalid X-API-Key header'})
            length = int(self.headers.get('Content-Length') or 0)
            if not 0 < length <= MAX_BODY:
                return self.answer(413, {'detail': f'Body must be 1 to {MAX_BODY} bytes'})
            try:
                rows = json.loads(self.rfile.read(length))
            except ValueError:
                return self.answer(422, {'detail': 'Body is not JSON'})
            if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
                return self.answer(422, {'detail': 'Body must be a list of objects'})
            good, rejected = [], []
            for i, row in enumerate(rows):
                try:
                    good.append(parse_row(row))
                except ValueError as e:
                    rejected.append({'index': i, 'error': str(e)})
            try:
                publisher.send(good)
            except KafkaException as e:
                logger.error(f'HTTP batch not stored: {e}')
                return self.answer(503, {'detail': 'Kafka is unavailable, send the batch again'})
            self.answer(200, {'accepted': len(good), 'rejected': rejected})

        def log_message(self, *_):
            pass
    return Handler


def main() -> None:
    for name in ('processed', 'rejected'):
        (INCOMING / name).mkdir(parents=True, exist_ok=True)
    publisher = Publisher()
    server = ThreadingHTTPServer(('0.0.0.0', PORT), handler(publisher))
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    threading.Thread(target=server.serve_forever, daemon=True).start()
    logger.info(f'Waiting for CSV files in {INCOMING} and POST /telemetry on port {PORT}')
    watch_folder(publisher)
    server.shutdown()


if __name__ == '__main__':
    main()
