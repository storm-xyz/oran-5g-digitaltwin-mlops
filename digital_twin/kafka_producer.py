import json
import logging
import os
import signal
import sys
import time
from collections import deque
from datetime import datetime, timezone
from confluent_kafka import Producer, KafkaException

import config
from twin_engine import DigitalTwinEngine
from anomaly_injector import AnomalyInjector
from command_client import from_env
from ran_simulator import RanSimulator

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s'
)
logger = logging.getLogger('kafka_producer')

# Liveness file for the container healthcheck. It is refreshed only when Kafka
# actually acknowledges a produced batch, so "healthy" means records are really
# landing in the topic — not merely that the process is still running. A broker
# outage therefore turns the container unhealthy instead of hiding behind "Up".
HEARTBEAT_FILE = os.getenv('HEARTBEAT_FILE', '/tmp/twin_heartbeat')

# Log a throughput line every N ticks so a silent producer is visible in the log.
PROGRESS_EVERY_TICKS = 30

# Global flag for graceful shutdown
running = True

def signal_handler(sig, frame):
    global running
    logger.info('Graceful shutdown requested.')
    running = False

# Counters for delivery outcomes, so failures are visible rather than silent.
delivery_failures = 0
delivery_successes = 0

# Records the broker did not take, resent after the producer is rebuilt.
undelivered = deque(maxlen=10000)


def touch_heartbeat():
    """
    Refreshes the healthcheck heartbeat file's mtime. Never raises: a heartbeat
    problem must not take down a producer that is otherwise delivering fine.
    """
    try:
        with open(HEARTBEAT_FILE, 'w') as f:
            f.write(str(int(time.time())))
    except OSError as e:
        logger.debug(f'Could not update heartbeat {HEARTBEAT_FILE}: {e}')


def delivery_report(err, msg):
    """
    Called once for each message produced to indicate delivery result.
    Triggered by poll() or flush().
    """
    global delivery_failures, delivery_successes
    if err is not None:
        delivery_failures += 1
        undelivered.append((msg.key(), msg.value()))
        logger.error(
            f'Message delivery failed (total failures: {delivery_failures}): {err}'
        )
    else:
        delivery_successes += 1
        logger.debug(f'Message delivered to {msg.topic()} [{msg.partition()}]')


def produce_with_retry(producer: Producer, topic: str, key: bytes, value: bytes) -> bool:
    """
    Produces a message, handling a full local queue by serving delivery callbacks
    and retrying instead of dropping the record.

    Returns:
        bool: True if the message was enqueued, False if it had to be dropped.
    """
    for attempt in range(3):
        try:
            producer.produce(
                topic=topic,
                key=key,
                value=value,
                callback=delivery_report
            )
            return True
        except BufferError:
            # Local queue is full: drain delivery callbacks to free space, then retry.
            # len() may raise on odd Producer implementations, so never let the
            # error message itself crash the handler.
            try:
                pending = len(producer)
            except (TypeError, NotImplementedError):
                pending = 'unknown'
            logger.warning(
                f'Producer queue full ({pending} messages pending), '
                f'flushing callbacks (attempt {attempt + 1}/3).'
            )
            producer.poll(1.0)
        except KafkaException as e:
            logger.error(f'Failed to produce message: {e}')
            undelivered.append((key, value))
            return False
    logger.error('Dropping message: producer queue still full after 3 attempts.')
    return False

def rebuild_producer(old: Producer, producer_config: dict) -> Producer:
    """
    A fatal error (the broker lost this producer's sequence, e.g. after a Kafka
    restart) disables a Producer for good. Replace it and resend what it still held.
    """
    try:
        old.purge()
        old.flush(1)  # runs the delivery callbacks of the purged records
    except KafkaException as e:
        logger.debug(f'Old producer: {e}')
    producer = Producer(producer_config)
    pending = list(undelivered)
    undelivered.clear()
    logger.warning(f'Producer rebuilt after a fatal error; resending {len(pending)} records.')
    for key, value in pending:
        produce_with_retry(producer, config.KAFKA_TOPIC, key, value)
    return producer


def main():
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    logger.info('Starting O-RAN 5G Digital Twin Producer')
    logger.info(f'Configuration: Broker={config.KAFKA_BROKER}, Topic={config.KAFKA_TOPIC}')
    logger.info(f'Cells={len(config.CELL_IDS)}, Interval={config.PUBLISH_INTERVAL_SEC}s, Anomaly Prob={config.ANOMALY_PROBABILITY}')
    
    producer_config = {
        'bootstrap.servers': config.KAFKA_BROKER,
        # Wait for all in-sync replicas so delivery failures are real failures,
        # not silently dropped records.
        'acks': 'all',
        'enable.idempotence': True
    }

    try:
        producer = Producer(producer_config)
    except Exception as e:
        logger.error(f'Failed to create Kafka producer: {e}')
        sys.exit(1)

    engine = DigitalTwinEngine(config.CELL_IDS, config.GNB_ID)
    injector = AnomalyInjector(config.ANOMALY_PROBABILITY)
    simulator = RanSimulator()
    commands = from_env()

    replay_mode = bool(engine.replayer and engine.replayer.available)
    logger.info(
        f'Source: {"real dataset replay" if replay_mode else "synthetic simulation"}'
    )

    global running
    ticks = 0
    acked_at_last_heartbeat = 0
    try:
        while running:
            # Generate metrics
            cell_metrics_list = engine.generate_tick()

            for command in commands.pending() if commands else ():
                simulator.handle(command)
                logger.info(f"RIC command {command['id']}: {command['type']} {command.get('mode')} on {command['cell_id']}")

            # Random faults first; a cell the RIC acted on is taken over by the simulator.
            for metrics in cell_metrics_list:
                cell_id = metrics['cell_id']
                if cell_id in simulator.cells:
                    active = injector.active_anomalies.pop(cell_id, None)
                    if active:
                        simulator.adopt(cell_id, active['type'], metrics['gnb_id'])
                else:
                    injector.maybe_inject(cell_id, metrics)
            now_iso = datetime.now(timezone.utc).isoformat()

            for metrics in simulator.step(cell_metrics_list, now_iso):
                # Serialize
                json_bytes = json.dumps(metrics).encode('utf-8')

                # Produce (handles a full local queue rather than crashing)
                produce_with_retry(
                    producer,
                    config.KAFKA_TOPIC,
                    str(metrics['cell_id']).encode('utf-8'),
                    json_bytes
                )

            # Serve delivery callback queue
            try:
                producer.poll(0)
            except KafkaException as e:
                logger.error(f'Kafka producer error: {e}')
                if e.args[0].fatal():
                    producer = rebuild_producer(producer, producer_config)

            # Heartbeat only on real progress: the counter advances from the
            # delivery callbacks served above, which fire when the broker has
            # acknowledged the record (acks=all).
            if delivery_successes > acked_at_last_heartbeat:
                acked_at_last_heartbeat = delivery_successes
                touch_heartbeat()

            ticks += 1
            if ticks % PROGRESS_EVERY_TICKS == 0:
                rows = engine.replayer.rows_served if replay_mode else 0
                logger.info(
                    f'Tick {ticks}: delivered={delivery_successes}, '
                    f'failed={delivery_failures}, dataset_rows_replayed={rows}'
                )

            # Wait for next tick
            time.sleep(config.PUBLISH_INTERVAL_SEC)
    finally:
        logger.info('Flushing producer queue before exit...')
        try:
            remaining = producer.flush(timeout=10)
        except KafkaException as e:
            logger.error(f'Flush failed: {e}')
            remaining = len(producer)
        if remaining:
            logger.error(f'{remaining} messages were still undelivered after flush timeout.')
        engine.close()
        if commands:
            commands.close()
        logger.info(
            f'Producer shutdown complete. Delivered={delivery_successes}, '
            f'Failed={delivery_failures}.'
        )

if __name__ == '__main__':
    main()
