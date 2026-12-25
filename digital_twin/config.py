import os
import json
import logging

logger = logging.getLogger(__name__)

KAFKA_BROKER = os.getenv('KAFKA_BROKER', 'kafka:9092')
KAFKA_TOPIC = os.getenv('KAFKA_TOPIC', '5g_metrics')
PUBLISH_INTERVAL_SEC = float(os.getenv('PUBLISH_INTERVAL_SEC', '2'))
NUM_CELLS = int(os.getenv('NUM_CELLS', '3'))
ANOMALY_PROBABILITY = float(os.getenv('ANOMALY_PROBABILITY', '0.05'))  # <-- تم إضافة هذا السطر

def _default_cell_ids(count: int):
    """Builds the default cell id list, e.g. ['cell_001', 'cell_002', 'cell_003']."""
    return [f'cell_{i:03d}' for i in range(1, count + 1)]


# Cell IDs can be overridden by environment variable, falling back to a list
# generated from NUM_CELLS.
cell_ids_env = os.getenv('CELL_IDS')
CELL_IDS = None
if cell_ids_env:
    try:
        parsed = json.loads(cell_ids_env)
    except json.JSONDecodeError:
        parsed = None
    if isinstance(parsed, list) and parsed:
        CELL_IDS = [str(cell) for cell in parsed]
    else:
        # Not valid JSON, or JSON that is not a non-empty list (e.g. "3" or {}).
        # Fall back to comma-separated parsing rather than silently accepting it.
        if parsed is not None:
            logger.warning(
                f"CELL_IDS={cell_ids_env!r} parsed as {type(parsed).__name__}, not a list. "
                "Falling back to comma-separated parsing."
            )
        CELL_IDS = [cell.strip() for cell in cell_ids_env.split(',') if cell.strip()]

if not CELL_IDS:
    CELL_IDS = _default_cell_ids(NUM_CELLS)

GNB_ID = os.getenv('GNB_ID', 'gnb_oran_01')
USE_REAL_DATASET = os.getenv('USE_REAL_DATASET', 'true').lower() in ('true', '1', 'yes')

# Documented in-container location for the mounted dataset. The dataset is ~334 MB
# and is deliberately NOT copied into the image; it must be bind-mounted.
CONTAINER_DATASET_PATH = '/data/Dataset_Clean_ML.csv'
# Repository-root location, used when running on the host outside Docker.
REPO_DATASET_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'Dataset_Clean_ML.csv'
)


def _resolve_dataset_path() -> str:
    """
    Resolves the dataset path so it is correct both inside the container and on
    the host. An explicit DATASET_PATH always wins; otherwise the first existing
    candidate is used, falling back to the documented container path.
    """
    explicit = os.getenv('DATASET_PATH')
    if explicit:
        return explicit
    for candidate in (REPO_DATASET_PATH, CONTAINER_DATASET_PATH, '/app/Dataset_Clean_ML.csv'):
        if os.path.exists(candidate):
            return candidate
    return CONTAINER_DATASET_PATH


DATASET_PATH = _resolve_dataset_path()

if USE_REAL_DATASET and not os.path.exists(DATASET_PATH):
    logger.warning(
        f"USE_REAL_DATASET is enabled but no dataset was found at {DATASET_PATH!r}. "
        f"Bind-mount Dataset_Clean_ML.csv to {CONTAINER_DATASET_PATH} (or set DATASET_PATH). "
        "The twin will fall back to synthetic simulation."
    )

KPI_BASELINES = {
    'prb_util_dl': {'mean': 40, 'std': 15, 'min': 5, 'max': 95},
    'prb_util_ul': {'mean': 25, 'std': 10, 'min': 3, 'max': 80},
    'cqi_avg': {'mean': 11, 'std': 2.5, 'min': 1, 'max': 15},
    'rsrp_avg': {'mean': -85, 'std': 10, 'min': -130, 'max': -50},
    'rsrq_avg': {'mean': -9, 'std': 3, 'min': -20, 'max': -3},
    'sinr_avg': {'mean': 18, 'std': 6, 'min': -5, 'max': 30},
    'connected_ues': {'mean': 80, 'std': 30, 'min': 5, 'max': 400},
    'dl_throughput_mbps': {'mean': 150, 'std': 60, 'min': 5, 'max': 800},
    'ul_throughput_mbps': {'mean': 35, 'std': 15, 'min': 2, 'max': 150},
    'latency_ms': {'mean': 10, 'std': 4, 'min': 2, 'max': 100},
    'packet_loss_rate': {'mean': 0.05, 'std': 0.03, 'min': 0, 'max': 15},
    'handover_success_rate': {'mean': 99, 'std': 0.5, 'min': 70, 'max': 100},

    # Real Telecom Dataset KPIs
    'kpi_rrc_sr': {'mean': 99.8, 'std': 0.5, 'min': 80, 'max': 100},
    'kpi_dcr': {'mean': 0.01, 'std': 0.05, 'min': 0, 'max': 10},
    'kpi_erab_sr': {'mean': 99.8, 'std': 0.5, 'min': 80, 'max': 100},
    'kpi_hosr': {'mean': 99.5, 'std': 1.0, 'min': 70, 'max': 100},
    'cell_availability': {'mean': 100.0, 'std': 1.0, 'min': 0, 'max': 100}
}
