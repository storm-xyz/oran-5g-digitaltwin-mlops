import os
import re
import logging
import pandas as pd
from influxdb_client import InfluxDBClient

logger = logging.getLogger(__name__)

# Bucket names we are willing to interpolate into a Flux query.
_BUCKET_RE = re.compile(r'^[A-Za-z0-9_][A-Za-z0-9_.\-]*$')

# Relative Flux duration: -30m, -2h, -1d, -1h30m ...
_DURATION_RE = re.compile(r'^-?(?:\d+(?:ns|us|ms|s|m|h|d|w|mo|y))+$')

# RFC3339 instant: 2024-01-01T00:00:00Z / 2024-01-01T00:00:00.123+02:00
_RFC3339_RE = re.compile(
    r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$'
)


def _validate_bucket(bucket):
    """Rejects bucket names that are not plain Flux identifiers."""
    if not isinstance(bucket, str) or not _BUCKET_RE.match(bucket):
        raise ValueError(
            f"Invalid INFLUXDB_BUCKET {bucket!r}. Allowed characters: letters, digits, "
            "'_', '.', '-', and it must not start with '.' or '-'."
        )
    return bucket


def _validate_time_bound(value, name):
    """
    Accepts only an RFC3339 instant, a Flux duration, or now()/0 as a range
    bound. Anything else is rejected rather than interpolated into the query.
    """
    if not isinstance(value, str):
        raise ValueError(
            f"InfluxDB range bound '{name}' must be a string, got {type(value).__name__}."
        )
    candidate = value.strip()
    if candidate in ('now()', '0'):
        return candidate
    if _RFC3339_RE.match(candidate) or _DURATION_RE.match(candidate):
        return candidate
    raise ValueError(
        f"Invalid InfluxDB range bound {name}={value!r}. Expected an RFC3339 timestamp "
        "(2024-01-01T00:00:00Z), a Flux duration (-30m, -2h), or 'now()'."
    )


def keep_measured(df: pd.DataFrame) -> pd.DataFrame:
    """
    Training and drift must see measurements only. Leaves out injected and simulated
    faults (SIM_*), load-test cells, and readings with no measurement time, which come
    from scenarios and tests. A purely synthetic twin has no measurement time at all:
    its data is then kept.
    """
    keep = pd.Series(True, index=df.index)
    if 'source_hour' in df.columns and df['source_hour'].notna().any():
        keep &= df['source_hour'].notna()
    if 'anomaly_type' in df.columns:
        keep &= ~df['anomaly_type'].astype(str).str.startswith('SIM_')
    if 'cell_id' in df.columns:
        keep &= ~df['cell_id'].astype(str).str.startswith('loadtest_')
    if not keep.all():
        logger.info(f"Left out {int((~keep).sum())} simulated or test readings.")
    return df[keep].reset_index(drop=True)


class InfluxLoader:
    def __init__(self):
        self.url = os.getenv("INFLUXDB_URL", "http://influxdb:8086")
        self.token = os.getenv("INFLUXDB_TOKEN")
        self.org = os.getenv("INFLUXDB_ORG", "oran_lab")
        self.bucket = _validate_bucket(os.getenv("INFLUXDB_BUCKET", "five_g_metrics"))

        if not self.token:
            raise RuntimeError(
                "INFLUXDB_TOKEN is not set. Supply the InfluxDB API token through the "
                "environment — this loader has no default token."
            )

        self.client = InfluxDBClient(url=self.url, token=self.token, org=self.org)
        self.query_api = self.client.query_api()
        logger.info(f"Initialized InfluxLoader with URL: {self.url}, Org: {self.org}, Bucket: {self.bucket}")

    def load_recent(self, minutes: int = 30) -> pd.DataFrame:
        """Loads data for the past 'minutes' minutes."""
        minutes = int(minutes)
        if minutes <= 0:
            raise ValueError(f"'minutes' must be a positive integer, got {minutes}.")
        query = f'''
            from(bucket: "{self.bucket}")
            |> range(start: -{minutes}m)
            |> filter(fn: (r) => r._measurement == "cell_metrics")
            |> pivot(rowKey:["_time"], columnKey: ["_field"], valueColumn: "_value")
        '''
        return self._execute_query(query)

    def load_range(self, start: str, stop: str) -> pd.DataFrame:
        """Loads data between 'start' and 'stop' timestamps."""
        start = _validate_time_bound(start, 'start')
        stop = _validate_time_bound(stop, 'stop')
        query = f'''
            from(bucket: "{self.bucket}")
            |> range(start: {start}, stop: {stop})
            |> filter(fn: (r) => r._measurement == "cell_metrics")
            |> pivot(rowKey:["_time"], columnKey: ["_field"], valueColumn: "_value")
        '''
        return self._execute_query(query)

    def _execute_query(self, query: str) -> pd.DataFrame:
        try:
            logger.info("Executing InfluxDB query...")
            result = self.query_api.query_data_frame(query)

            # 1. إذا كانت النتيجة قائمة (list)، نتأكد أنها ليست فارغة ثم ندمجها أولاً
            if isinstance(result, list):
                if not result:
                    logger.warning("Query returned empty results.")
                    return pd.DataFrame()
                result = pd.concat(result, ignore_index=True)

            # 2. الآن أصبح result عبارة عن DataFrame ويمكن استخدام .empty بأمان
            if result is None or result.empty:
                logger.warning("Query returned empty results.")
                return pd.DataFrame()

            # Clean up the dataframe
            if '_time' in result.columns:
                result.rename(columns={'_time': 'timestamp'}, inplace=True)
                result['timestamp'] = pd.to_datetime(result['timestamp']).dt.tz_localize(None)

            result = keep_measured(result)
            logger.info(f"Loaded {len(result)} rows from InfluxDB.")
            return result
        except Exception as e:
            logger.error(f"Error querying InfluxDB: {str(e)}")
            return pd.DataFrame()

    def close(self):
        """Closes the InfluxDB client connection (safe to call more than once)."""
        try:
            self.client.close()
        except Exception as e:
            logger.warning(f"Error closing InfluxDB client: {e}")
        else:
            logger.info("InfluxLoader client closed.")

    # Context-manager support so callers can guarantee the client is released
    # even when the query path raises.
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False
