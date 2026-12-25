import logging
import numpy as np
import pandas as pd
from typing import List

logger = logging.getLogger(__name__)

def engineer_features(df: pd.DataFrame) -> pd.DataFrame:
    """
    Applies feature engineering to cell metrics data (both synthetic and real Dataset_Clean_ML.csv).
    """
    if df.empty:
        return df

    df = df.copy()

    # ------------------------------------------------------------------
    # Temporal ordering check
    # Rolling/lag features are only meaningful when the rows are sorted in
    # time *within* each cell. Both a cell key and a usable timestamp are
    # required — otherwise the windowed features are skipped entirely rather
    # than being computed (silently wrong) over insertion order.
    # ------------------------------------------------------------------
    cell_col = 'cell_id' if 'cell_id' in df.columns else ('Cell_Name' if 'Cell_Name' in df.columns else None)

    has_timestamp = 'timestamp' in df.columns
    if has_timestamp:
        df['timestamp'] = pd.to_datetime(df['timestamp'], errors='coerce')

    temporal_ok = False
    skip_reason = None
    if not has_timestamp:
        skip_reason = "no 'timestamp' column"
    elif cell_col is None:
        skip_reason = "no 'cell_id'/'Cell_Name' column to group windows per cell"
    else:
        n_bad = int(df['timestamp'].isna().sum())
        if n_bad:
            skip_reason = f"{n_bad}/{len(df)} rows have an unparseable 'timestamp'"
        else:
            temporal_ok = True

    if temporal_ok:
        # mergesort == stable, so equal timestamps keep their arrival order
        df = df.sort_values([cell_col, 'timestamp'], kind='mergesort').reset_index(drop=True)

    numeric_cols = [
        'prb_util_dl', 'prb_util_ul', 'cqi_avg', 'rsrp_avg', 'rsrq_avg', 
        'sinr_avg', 'connected_ues', 'dl_throughput_mbps', 'ul_throughput_mbps', 
        'latency_ms', 'packet_loss_rate', 'handover_success_rate',
        'kpi_rrc_sr', 'kpi_dcr', 'kpi_erab_sr', 'cell_availability', 'csfb_sr',
        'kpi_hosr_inter_freq', 'kpi_hosr_inter_rat'
    ]
    
    for col in numeric_cols:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors='coerce')

    # Fill defaults for optional telecom metrics if missing
    defaults = {
        'kpi_rrc_sr': 99.9,
        'kpi_dcr': 0.0,
        'kpi_erab_sr': 99.9,
        'cell_availability': 100.0,
        'csfb_sr': 100.0,
        'kpi_hosr_inter_freq': 100.0,
        'kpi_hosr_inter_rat': 100.0,
        'prb_util_dl': 40.0,
        'prb_util_ul': 25.0,
        'cqi_avg': 11.0,
        'rsrp_avg': -85.0,
        'rsrq_avg': -9.0,
        'sinr_avg': 18.0,
        'connected_ues': 50.0,
        'dl_throughput_mbps': 15.0,
        'ul_throughput_mbps': 2.0,
        'latency_ms': 10.0,
        'packet_loss_rate': 0.0,
        'handover_success_rate': 99.0
    }
    for col, default_val in defaults.items():
        if col not in df.columns:
            df[col] = default_val
        else:
            df[col] = df[col].fillna(default_val)

    # Group by cell for rolling and lag features — only when the per-cell
    # temporal order is guaranteed, so windows never straddle cell boundaries
    # and never run over out-of-order rows.
    if temporal_ok:
        grouped = df.groupby(cell_col, sort=False)

        # Rolling & Lag Features
        df['kpi_dcr_roll5'] = grouped['kpi_dcr'].transform(lambda x: x.rolling(5, min_periods=1).mean())
        df['kpi_rrc_sr_roll5'] = grouped['kpi_rrc_sr'].transform(lambda x: x.rolling(5, min_periods=1).mean())
        df['dl_throughput_mbps_roll5'] = grouped['dl_throughput_mbps'].transform(lambda x: x.rolling(5, min_periods=1).mean())
        df['dl_throughput_mbps_std5'] = grouped['dl_throughput_mbps'].transform(lambda x: x.rolling(5, min_periods=1).std()).fillna(0)
        df['dl_throughput_mbps_lag1'] = grouped['dl_throughput_mbps'].shift(1).fillna(df['dl_throughput_mbps'])
        df['kpi_dcr_lag1'] = grouped['kpi_dcr'].shift(1).fillna(df['kpi_dcr'])
        df['prb_util_dl_roll5'] = grouped['prb_util_dl'].transform(lambda x: x.rolling(5, min_periods=1).mean())

        # Restore a globally chronological row order so downstream consumers
        # can make time-based train/test splits. The windowed values above are
        # index-aligned, so reordering rows does not change them.
        df = df.sort_values('timestamp', kind='mergesort').reset_index(drop=True)
    else:
        logger.warning(
            f"Skipping rolling/lag features ({skip_reason}) — temporal order cannot be "
            "guaranteed, so *_roll5/*_std5/*_lag1 would be wrong in time."
        )

    # Cross features
    df['dl_ul_ratio'] = df['dl_throughput_mbps'] / (df['ul_throughput_mbps'] + 0.1)
    df['rrc_erab_interaction'] = df['kpi_rrc_sr'] * df['kpi_erab_sr'] / 100.0
    df['network_stress_index'] = (df['kpi_dcr'] * 50.0) + (100.0 - df['cell_availability']) + (100.0 - df['kpi_rrc_sr'])

    # Temporal features
    if 'timestamp' in df.columns and pd.api.types.is_datetime64_any_dtype(df['timestamp']):
        hours = df['timestamp'].dt.hour + df['timestamp'].dt.minute / 60.0
        if 'source_hour' in df.columns:  # replayed data: hour of the original measurement
            hours = pd.to_numeric(df['source_hour'], errors='coerce').fillna(hours)
        df['hour_sin'] = np.sin(2 * np.pi * hours / 24.0)
        df['hour_cos'] = np.cos(2 * np.pi * hours / 24.0)
    else:
        df['hour_sin'] = 0.0
        df['hour_cos'] = 0.0

    df = df.fillna(0)

    # Drop non-feature identifier columns (but KEEP is_anomaly — it's the training target)
    columns_to_drop = [
        'timestamp', 'source_hour', 'cell_id', 'Cell_Name', 'gnb_id',
        'eNodeB_Name', 'eNodeB_Function_Name', 'anomaly_type',
        # InfluxDB internal columns
        '_start', '_stop', '_measurement', 'result', 'table',
    ]
    df = df.drop(columns=[col for col in columns_to_drop if col in df.columns], errors='ignore')

    return df

def get_feature_columns() -> List[str]:
    """Returns the list of all feature column names (excluding is_anomaly)."""
    return [
        'prb_util_dl', 'prb_util_ul', 'cqi_avg', 'rsrp_avg', 'rsrq_avg', 
        'sinr_avg', 'connected_ues', 'dl_throughput_mbps', 'ul_throughput_mbps', 
        'latency_ms', 'packet_loss_rate', 'handover_success_rate',
        'kpi_rrc_sr', 'kpi_dcr', 'kpi_erab_sr', 'cell_availability', 'csfb_sr',
        'kpi_hosr_inter_freq', 'kpi_hosr_inter_rat',
        'kpi_dcr_roll5', 'kpi_rrc_sr_roll5', 'dl_throughput_mbps_roll5',
        'dl_throughput_mbps_std5', 'dl_throughput_mbps_lag1', 'kpi_dcr_lag1',
        'prb_util_dl_roll5', 'dl_ul_ratio', 'rrc_erab_interaction',
        'network_stress_index', 'hour_sin', 'hour_cos'
    ]
