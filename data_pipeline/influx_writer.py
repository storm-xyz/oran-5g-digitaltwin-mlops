import os
import time
import logging
from typing import List, Dict, Any
import urllib3
from influxdb_client import InfluxDBClient, Point
from influxdb_client.client.write_api import SYNCHRONOUS
from influxdb_client.rest import ApiException

logger = logging.getLogger(__name__)

MAX_WRITE_ATTEMPTS = 3

# Retryable failures: InfluxDB API errors plus transient network/socket errors
# raised by urllib3 or the OS, which would otherwise bypass the retry loop.
TRANSIENT_WRITE_ERRORS = (ApiException, urllib3.exceptions.HTTPError, OSError)


def coerce_float(record: Dict[str, Any], key: str, default: float) -> float:
    """
    Reads a float field, applying the default only when the key is absent or None.
    A legitimate 0.0 is preserved instead of being replaced by the default.
    """
    value = record.get(key, default)
    if value is None:
        value = default
    try:
        return float(value)
    except (TypeError, ValueError):
        return float(default)


def coerce_int(record: Dict[str, Any], key: str, default: int) -> int:
    """
    Reads an int field, applying the default only when the key is absent or None.
    """
    value = record.get(key, default)
    if value is None:
        value = default
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return int(default)


def coerce_tag(record: Dict[str, Any], key: str, default: str) -> str:
    """
    Reads a tag value, applying the default only when the key is absent or None.
    """
    value = record.get(key, default)
    if value is None:
        value = default
    return str(value)


class InfluxWriter:
    """
    Writer class to handle data ingestion into InfluxDB.
    """
    def __init__(self):
        """
        Initializes the InfluxWriter with configurations from environment variables.
        """
        self.url = os.getenv("INFLUXDB_URL", "http://influxdb:8086")
        self.token = os.getenv("INFLUXDB_TOKEN")
        self.org = os.getenv("INFLUXDB_ORG", "oran_lab")
        self.bucket = os.getenv("INFLUXDB_BUCKET", "five_g_metrics")

        if not self.token:
            raise RuntimeError(
                "INFLUXDB_TOKEN is not set. Set it in the environment before starting "
                "the data pipeline; no token is bundled as a default."
            )

        logger.info(f"Connecting to InfluxDB at {self.url} for bucket {self.bucket}")

        self.client = InfluxDBClient(url=self.url, token=self.token, org=self.org)
        self.write_api = self.client.write_api(write_options=SYNCHRONOUS)

    def write_batch(self, records: List[Dict[str, Any]]) -> bool:
        """
        Writes a batch of records to InfluxDB.
        Includes retry logic with exponential backoff.

        Args:
            records (List[Dict[str, Any]]): The batch of telemetry records to write.

        Returns:
            bool: True if the batch reached InfluxDB, False if every attempt failed.
                  The caller must not commit Kafka offsets when this returns False.
        """
        points = []
        for record in records:
            point = Point("cell_metrics") \
                .tag("cell_id", coerce_tag(record, "cell_id", "cell_unknown")) \
                .tag("gnb_id", coerce_tag(record, "gnb_id", "gnb_oran_01")) \
                .tag("anomaly_type", coerce_tag(record, "anomaly_type", "None")) \
                .field("prb_util_dl", coerce_float(record, "prb_util_dl", 0.0)) \
                .field("prb_util_ul", coerce_float(record, "prb_util_ul", 0.0)) \
                .field("cqi_avg", coerce_float(record, "cqi_avg", 0.0)) \
                .field("rsrp_avg", coerce_float(record, "rsrp_avg", 0.0)) \
                .field("rsrq_avg", coerce_float(record, "rsrq_avg", 0.0)) \
                .field("sinr_avg", coerce_float(record, "sinr_avg", 0.0)) \
                .field("connected_ues", coerce_int(record, "connected_ues", 0)) \
                .field("dl_throughput_mbps", coerce_float(record, "dl_throughput_mbps", 0.0)) \
                .field("ul_throughput_mbps", coerce_float(record, "ul_throughput_mbps", 0.0)) \
                .field("latency_ms", coerce_float(record, "latency_ms", 0.0)) \
                .field("packet_loss_rate", coerce_float(record, "packet_loss_rate", 0.0)) \
                .field("handover_success_rate", coerce_float(record, "handover_success_rate", 0.0)) \
                .field("kpi_rrc_sr", coerce_float(record, "kpi_rrc_sr", 99.9)) \
                .field("kpi_dcr", coerce_float(record, "kpi_dcr", 0.0)) \
                .field("kpi_erab_sr", coerce_float(record, "kpi_erab_sr", 99.9)) \
                .field("cell_availability", coerce_float(record, "cell_availability", 100.0)) \
                .field("csfb_sr", coerce_float(record, "csfb_sr", 100.0)) \
                .field("kpi_hosr_inter_freq", coerce_float(record, "kpi_hosr_inter_freq", 100.0)) \
                .field("kpi_hosr_inter_rat", coerce_float(record, "kpi_hosr_inter_rat", 100.0)) \
                .field("is_anomaly", coerce_int(record, "is_anomaly", 0)) \
                .time(record.get("timestamp"))
            if record.get("source_hour") is not None:
                point.field("source_hour", coerce_float(record, "source_hour", 0.0))
            points.append(point)

        for attempt in range(MAX_WRITE_ATTEMPTS):
            try:
                self.write_api.write(bucket=self.bucket, org=self.org, record=points)
                logger.debug(f"Successfully wrote {len(points)} records to InfluxDB.")
                return True
            except TRANSIENT_WRITE_ERRORS as e:
                logger.error(
                    f"Failed to write to InfluxDB (attempt {attempt + 1}/{MAX_WRITE_ATTEMPTS}): {e}"
                )
                if attempt < MAX_WRITE_ATTEMPTS - 1:
                    time.sleep(2 ** attempt)
        logger.error(
            f"Exhausted retries writing {len(points)} records to InfluxDB. "
            "Batch NOT persisted; offsets will not be committed."
        )
        return False

    def health_check(self) -> bool:
        """
        Pings InfluxDB to check connection health.

        Returns:
            bool: True if healthy, False otherwise.
        """
        try:
            return self.client.ping()
        except Exception as e:
            logger.error(f"InfluxDB health check failed: {e}")
            return False

    def close(self):
        """
        Closes the InfluxDB client and the write API.
        """
        self.write_api.close()
        self.client.close()
