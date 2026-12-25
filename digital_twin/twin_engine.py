import os
import csv
import datetime
import math
import random
import logging
from typing import List, Dict, Any, Iterator, Optional
import config

logger = logging.getLogger(__name__)

# Dataset_Clean_ML.csv is semicolon-separated, not comma-separated.
DATASET_DELIMITER = ';'


class _RowCursor:
    """
    An independent streaming read position inside the dataset.

    Holds one open file handle and yields a single row at a time, so memory stays
    flat regardless of file size. At EOF it rewinds to the first data row, which
    makes the replay loop forever.

    Each cursor starts at a different byte offset. The dataset is grouped by cell
    (every hour of ABECOUTA_e1, then the next cell, ...), so spreading the cursors
    across the file makes one tick emit rows from *different* cells. That matters:
    InfluxDB keys a point by measurement+tags+time, so several rows carrying the
    same cell_id at the same tick timestamp would silently collapse into one
    stored point instead of three.
    """

    def __init__(self, filepath: str, fieldnames: List[str], start_offset: int):
        self.filepath = filepath
        self.fieldnames = fieldnames
        self.start_offset = start_offset
        # Binary mode: byte offsets are only meaningful on a binary stream, since
        # text-mode seek() accepts opaque cookies from tell() rather than
        # arbitrary positions.
        self._fh = open(filepath, 'rb')
        self._reader: Optional[Iterator[Dict[str, Any]]] = None
        self.rows_served = 0
        self.wraps = 0
        self._seek(start_offset)

    @staticmethod
    def _decoded_lines(fh) -> Iterator[str]:
        """Feeds the csv module decoded text lines from a binary handle."""
        for raw in fh:
            yield raw.decode('utf-8', errors='ignore')

    def _seek(self, offset: int):
        """
        Positions the cursor at `offset`, discarding the partial line the offset
        almost certainly lands inside, then rebuilds the reader. Because the
        header line is never re-read, fieldnames are passed in explicitly.
        """
        self._fh.seek(offset)
        self._fh.readline()  # drop the partial line (or the header when offset == 0)
        self._reader = csv.DictReader(
            self._decoded_lines(self._fh),
            fieldnames=self.fieldnames,
            delimiter=DATASET_DELIMITER,
        )

    def next_row(self) -> Optional[Dict[str, Any]]:
        """
        Returns the next data row, rewinding at EOF. Returns None only if the file
        yields no readable row even after one rewind.
        """
        for _ in range(2):  # at most one rewind before giving up
            try:
                row = next(self._reader)
            except StopIteration:
                self.wraps += 1
                self._seek(0)
                continue
            except (OSError, ValueError) as e:
                logger.error(f"Read error on dataset cursor: {e}")
                return None
            self.rows_served += 1
            return row
        return None

    def close(self):
        try:
            self._fh.close()
        except OSError:
            pass


class DatasetReplayer:
    """
    Streams rows from the real telecom dataset Dataset_Clean_ML.csv in real time.

    The dataset is ~334 MB (~2.2 M rows). Reading it eagerly with
    list(csv.DictReader(...)) costs several GB of Python dict objects and gets the
    container OOM-killed on a 4 GB Docker VM, so rows are pulled one at a time
    from `num_cursors` independent cursors instead. Memory is O(cursors), not
    O(rows).
    """

    def __init__(self, filepath: str, num_cursors: int = 3):
        self.filepath = filepath
        self.num_cursors = max(1, num_cursors)
        self.cursors: List[_RowCursor] = []
        self.fieldnames: List[str] = []
        self.available = False
        self._open_cursors()

    def _read_header(self) -> Optional[List[str]]:
        """Reads just the header line, without touching the rest of the file."""
        try:
            with open(self.filepath, 'r', encoding='utf-8', errors='ignore') as f:
                header_line = f.readline()
        except OSError as e:
            logger.error(f"Could not read dataset header from {self.filepath}: {e}")
            return None
        if not header_line.strip():
            logger.error(f"Dataset {self.filepath} is empty; no header row.")
            return None
        return next(csv.reader([header_line], delimiter=DATASET_DELIMITER))

    def _open_cursors(self):
        """Opens one streaming cursor per cell slot, staggered across the file."""
        if not os.path.exists(self.filepath):
            logger.warning(
                f"USE_REAL_DATASET is enabled but dataset not found at {self.filepath}. "
                f"Falling back to synthetic simulation."
            )
            return

        size = os.path.getsize(self.filepath)
        logger.info(
            f"Streaming real telecom dataset: {self.filepath} "
            f"({size / (1024 * 1024):.1f} MB, {self.num_cursors} cursor(s), streamed not preloaded)"
        )

        fieldnames = self._read_header()
        if not fieldnames:
            return
        self.fieldnames = fieldnames

        for i in range(self.num_cursors):
            offset = (size // self.num_cursors) * i
            try:
                self.cursors.append(_RowCursor(self.filepath, fieldnames, offset))
            except OSError as e:
                logger.error(f"Could not open dataset cursor at offset {offset}: {e}")

        self.available = bool(self.cursors)
        if self.available:
            logger.info(
                f"Dataset ready: {len(self.cursors)} cursor(s), "
                f"{len(fieldnames)} columns: {', '.join(fieldnames[:6])}..."
            )

    @property
    def rows_served(self) -> int:
        """Total rows replayed across all cursors, for progress logging."""
        return sum(c.rows_served for c in self.cursors)

    def close(self):
        """Closes every open dataset file handle."""
        for cursor in self.cursors:
            cursor.close()
        self.cursors = []
        self.available = False

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()
        return False

    def get_next_batch(self, count: int = 3) -> List[Dict[str, Any]]:
        """Pulls one row per cursor, round-robin if count exceeds the cursor count."""
        if not self.cursors:
            return []

        batch = []
        for i in range(count):
            row = self.cursors[i % len(self.cursors)].next_row()
            if row is None:
                continue

            current_time = datetime.datetime.now(datetime.timezone.utc)

            try:
                kpi_rrc_sr = float(row.get('KPI_RRC_SR', 99.9) or 99.9)
                kpi_dcr = float(row.get('KPI_DCR', 0.0) or 0.0)
                kpi_erab_sr = float(row.get('KPI_ERAB_SR', 99.9) or 99.9)
                dl_tput = float(row.get('KPI_Thrp_DL_Mbps', 15.0) or 15.0)
                ul_tput = float(row.get('KPI_Thrp_UL_Mbps', 2.0) or 2.0)
                kpi_hosr = float(row.get('KPI_HOSR', 100.0) or 100.0)
                cell_avail = float(row.get('Cell_Availability', 100.0) or 100.0)
                hosr_interfreq = float(row.get('KPI_HOSR_InterFreq', 100.0) or 100.0)
                hosr_interrat = float(row.get('KPI_HOSR_InterRAT', 100.0) or 100.0)
                csfb_sr = float(row.get('CSFB_SR', 100.0) or 100.0)
            except ValueError:
                continue

            # Telecom Anomaly Rules
            is_anomaly = bool(kpi_dcr > 0.05 or kpi_rrc_sr < 99.0 or cell_avail < 99.0 or kpi_hosr < 95.0)
            anomaly_type = None
            if cell_avail < 99.0:
                anomaly_type = 'CELL_OUTAGE'
            elif kpi_dcr > 0.05:
                anomaly_type = 'CALL_DROP'
            elif kpi_rrc_sr < 99.0:
                anomaly_type = 'RRC_FAILURE'
            elif kpi_hosr < 95.0:
                anomaly_type = 'HANDOVER_FAILURE'

            # Hour of day of the original measurement: the model's time features
            # must describe when the KPIs were measured, not when they are replayed.
            try:
                measured = datetime.datetime.fromisoformat(str(row.get('Time', '')).strip())
                source_hour = measured.hour + measured.minute / 60.0
            except ValueError:
                source_hour = None

            cell_metrics = {
                'timestamp': current_time.isoformat(),
                'source_hour': source_hour,
                'cell_id': row.get('Cell_Name', 'cell_001'),
                'gnb_id': row.get('eNodeB_Name', 'gnb_oran_01'),
                'kpi_rrc_sr': kpi_rrc_sr,
                'kpi_dcr': kpi_dcr,
                'kpi_erab_sr': kpi_erab_sr,
                'dl_throughput_mbps': dl_tput,
                'ul_throughput_mbps': ul_tput,
                'handover_success_rate': kpi_hosr,
                'kpi_hosr_inter_freq': hosr_interfreq,
                'kpi_hosr_inter_rat': hosr_interrat,
                'cell_availability': cell_avail,
                'csfb_sr': csfb_sr,

                # Smoothly correlated radio KPIs (avoids binary step cliffs)
                'prb_util_dl': round(float(min(99.0, max(5.0, 95.0 - (dl_tput * 1.8) + random.uniform(-3.0, 3.0)))), 2),
                'prb_util_ul': round(float(min(95.0, max(3.0, 90.0 - (ul_tput * 4.5) + random.uniform(-2.5, 2.5)))), 2),
                'cqi_avg': round(float(max(1.0, min(15.0, 5.0 + (kpi_rrc_sr - 90.0) * 0.75 + (dl_tput / 15.0) + random.uniform(-0.8, 0.8)))), 1),
                'rsrp_avg': round(float(max(-135.0, min(-55.0, -118.0 + (cell_avail - 85.0) * 2.1 + random.uniform(-2.5, 2.5)))), 1),
                'rsrq_avg': round(float(max(-19.5, min(-3.5, -14.0 + (kpi_rrc_sr - 94.0) * 0.8 + random.uniform(-1.0, 1.0)))), 1),
                'sinr_avg': round(float(max(-5.0, min(30.0, 3.0 + (kpi_rrc_sr - 92.0) * 1.8 + (dl_tput / 12.0) + random.uniform(-1.5, 1.5)))), 1),
                'connected_ues': int(max(10, dl_tput * 5 + random.randint(-5, 5))),
                'latency_ms': round(float(max(5.0, min(200.0, 10.0 + (kpi_dcr * 25.0) + max(0.0, 20.0 - dl_tput) * 0.6 + random.uniform(-1.5, 2.5)))), 1),
                'packet_loss_rate': round(float(max(0.0, kpi_dcr + random.uniform(0.0, 0.02))), 4),
                'is_anomaly': is_anomaly,
                'anomaly_type': anomaly_type
            }
            batch.append(cell_metrics)
        return batch


class DigitalTwinEngine:
    """
    Simulates or replays the behavior of 5G/4G network cells over time.
    """
    def __init__(self, cell_ids: List[str], gnb_id: str):
        self.cell_ids = cell_ids
        self.gnb_id = gnb_id
        self.time_step = 0
        # One streaming cursor per cell, so a single tick yields rows from
        # different cells rather than the same cell repeated.
        self.replayer = (
            DatasetReplayer(config.DATASET_PATH, num_cursors=len(cell_ids))
            if config.USE_REAL_DATASET else None
        )
        self.state: Dict[str, Dict[str, Any]] = {}
        
        # Initialize synthetic state for each cell
        for cell in self.cell_ids:
            self.state[cell] = {
                'connected_ues': config.KPI_BASELINES['connected_ues']['mean'],
                'prb_util_dl': config.KPI_BASELINES['prb_util_dl']['mean'],
                'prb_util_ul': config.KPI_BASELINES['prb_util_ul']['mean'],
                'rsrp_avg': config.KPI_BASELINES['rsrp_avg']['mean'],
                'rsrq_avg': config.KPI_BASELINES['rsrq_avg']['mean'],
                'sinr_avg': config.KPI_BASELINES['sinr_avg']['mean'],
                'cqi_avg': config.KPI_BASELINES['cqi_avg']['mean'],
                'dl_throughput_mbps': config.KPI_BASELINES['dl_throughput_mbps']['mean'],
                'ul_throughput_mbps': config.KPI_BASELINES['ul_throughput_mbps']['mean'],
                'latency_ms': config.KPI_BASELINES['latency_ms']['mean'],
                'packet_loss_rate': config.KPI_BASELINES['packet_loss_rate']['mean'],
                'handover_success_rate': config.KPI_BASELINES['handover_success_rate']['mean'],
                'kpi_rrc_sr': 99.9,
                'kpi_dcr': 0.0,
                'kpi_erab_sr': 99.9,
                'cell_availability': 100.0,
                'csfb_sr': 100.0
            }

    def close(self):
        """
        Releases resources held by the engine (the replay dataset file handle).
        """
        if self.replayer is not None:
            self.replayer.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()
        return False

    def generate_tick(self) -> List[Dict[str, Any]]:
        """
        Advances the simulation or replay by one tick and returns the metrics for all cells.
        """
        if self.replayer and self.replayer.available:
            batch = self.replayer.get_next_batch(count=len(self.cell_ids))
            if batch:
                return batch

        # Fallback to synthetic stateful simulation
        self.time_step += 1
        current_time = datetime.datetime.now(datetime.timezone.utc)
        hour = (self.time_step % 24)
        base_load = 0.5 + 0.3 * math.sin(2 * math.pi * hour / 24 - math.pi / 2)
        
        metrics = []
        for cell_id in self.cell_ids:
            prev = self.state[cell_id]
            connected_ues = max(config.KPI_BASELINES['connected_ues']['min'],
                                config.KPI_BASELINES['connected_ues']['max'] * base_load + random.uniform(-10, 10))
            
            rsrp_mean = config.KPI_BASELINES['rsrp_avg']['mean']
            rsrp_val = prev['rsrp_avg'] + random.uniform(-2, 2) + 0.1 * (rsrp_mean - prev['rsrp_avg'])
            rsrp_val = max(config.KPI_BASELINES['rsrp_avg']['min'], min(config.KPI_BASELINES['rsrp_avg']['max'], rsrp_val))
            
            interference = random.uniform(-2, 2)
            sinr_val = rsrp_val + 103 + interference
            rsrq_val = rsrp_val + 76 + interference
            cqi_val = max(1, min(15, round((sinr_val + 6.7) / 2.55)))
            
            max_ues = config.KPI_BASELINES['connected_ues']['max']
            prb_dl = max(config.KPI_BASELINES['prb_util_dl']['min'],
                         min(config.KPI_BASELINES['prb_util_dl']['max'], (connected_ues / max_ues) * 80 + random.uniform(-5, 5)))
            prb_ul = max(config.KPI_BASELINES['prb_util_ul']['min'],
                         min(config.KPI_BASELINES['prb_util_ul']['max'], prb_dl * 0.55 + random.uniform(-5, 5)))
            
            dl_tput = max(config.KPI_BASELINES['dl_throughput_mbps']['min'],
                          config.KPI_BASELINES['dl_throughput_mbps']['max'] * max(0.1, (1 - prb_dl / 120.0)) * (cqi_val / 15.0))
            ul_tput = max(config.KPI_BASELINES['ul_throughput_mbps']['min'], dl_tput * 0.25 + random.uniform(-5, 5))
            
            latency = config.KPI_BASELINES['latency_ms']['min'] * (1 + (prb_dl / 100.0) ** 2 * 5)
            packet_loss = min(config.KPI_BASELINES['packet_loss_rate']['max'],
                              config.KPI_BASELINES['packet_loss_rate']['min'] * (1 + max(0, prb_dl - 70) * 0.1))
            ho_succ = max(config.KPI_BASELINES['handover_success_rate']['min'],
                          99.5 - max(0, (prb_dl - 60) * 0.1) - max(0, (-rsrp_val - 100) * 0.2))
            
            new_state = {
                'connected_ues': 0.7 * prev['connected_ues'] + 0.3 * connected_ues,
                'prb_util_dl': 0.7 * prev['prb_util_dl'] + 0.3 * prb_dl,
                'prb_util_ul': 0.7 * prev['prb_util_ul'] + 0.3 * prb_ul,
                'rsrp_avg': 0.7 * prev['rsrp_avg'] + 0.3 * rsrp_val,
                'rsrq_avg': 0.7 * prev['rsrq_avg'] + 0.3 * rsrq_val,
                'sinr_avg': 0.7 * prev['sinr_avg'] + 0.3 * sinr_val,
                'cqi_avg': 0.7 * prev['cqi_avg'] + 0.3 * cqi_val,
                'dl_throughput_mbps': 0.7 * prev['dl_throughput_mbps'] + 0.3 * dl_tput,
                'ul_throughput_mbps': 0.7 * prev['ul_throughput_mbps'] + 0.3 * ul_tput,
                'latency_ms': 0.7 * prev['latency_ms'] + 0.3 * latency,
                'packet_loss_rate': 0.7 * prev['packet_loss_rate'] + 0.3 * packet_loss,
                'handover_success_rate': 0.7 * prev['handover_success_rate'] + 0.3 * ho_succ,
                'kpi_rrc_sr': 99.9,
                'kpi_dcr': packet_loss,
                'kpi_erab_sr': 99.9,
                'cell_availability': 100.0,
                'csfb_sr': 100.0
            }
            self.state[cell_id] = new_state
            
            cell_metrics = {
                'timestamp': current_time.isoformat(),
                'cell_id': cell_id,
                'gnb_id': self.gnb_id,
                'is_anomaly': False,
                'anomaly_type': None
            }
            cell_metrics.update(new_state)
            metrics.append(cell_metrics)
            
        return metrics
