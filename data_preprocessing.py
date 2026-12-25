#!/usr/bin/env python3
"""
================================================================================
Standalone 5G Telemetry Data Cleaning & Preprocessing Script
Project: 5G O-RAN Digital Twin MLOps Pipeline
================================================================================
This script is COMPLETELY STANDALONE and will NOT alter or affect any project files.
It uses Python standard libraries (csv, math, datetime) so it runs instantly on 
any system without requiring external packages.

Output:
    - Generates 'cleaned_dataset_output.csv' containing the fully cleaned data.
================================================================================
"""

import os
import csv
import math
from datetime import datetime

# 3GPP Physical Bounds for 5G KPIs
BOUNDS = {
    'prb_util_dl': (0.0, 100.0),
    'prb_util_ul': (0.0, 100.0),
    'kpi_rrc_sr': (0.0, 100.0),
    'kpi_erab_sr': (0.0, 100.0),
    'cell_availability': (0.0, 100.0),
    'csfb_sr': (0.0, 100.0),
    'handover_success_rate': (0.0, 100.0),
    'kpi_dcr': (0.0, 100.0),
    'packet_loss_rate': (0.0, 1.0),
    'cqi_avg': (1.0, 15.0),
    'rsrp_avg': (-140.0, -44.0),
    'rsrq_avg': (-20.0, 0.0),
    'sinr_avg': (-10.0, 40.0),
    'latency_ms': (0.0, 1000.0)
}

DEFAULTS = {
    'kpi_rrc_sr': 99.9, 'kpi_dcr': 0.0, 'kpi_erab_sr': 99.9,
    'cell_availability': 100.0, 'csfb_sr': 100.0, 'kpi_hosr_inter_freq': 100.0,
    'kpi_hosr_inter_rat': 100.0, 'handover_success_rate': 99.0,
    'prb_util_dl': 40.0, 'prb_util_ul': 25.0, 'cqi_avg': 11.0,
    'rsrp_avg': -85.0, 'rsrq_avg': -9.0, 'sinr_avg': 18.0,
    'connected_ues': 50.0, 'dl_throughput_mbps': 15.0, 'ul_throughput_mbps': 2.0,
    'latency_ms': 10.0, 'packet_loss_rate': 0.0
}

HEADER_MAP = {
    'Time': 'timestamp',
    'Cell_Name': 'cell_id',
    'eNodeB_Name': 'gnb_id',
    'KPI_RRC_SR': 'kpi_rrc_sr',
    'KPI_DCR': 'kpi_dcr',
    'KPI_ERAB_SR': 'kpi_erab_sr',
    'KPI_Thrp_DL_Mbps': 'dl_throughput_mbps',
    'KPI_Thrp_UL_Mbps': 'ul_throughput_mbps',
    'KPI_HOSR': 'handover_success_rate',
    'KPI_HOSR_InterFreq': 'kpi_hosr_inter_freq',
    'KPI_HOSR_InterRAT': 'kpi_hosr_inter_rat',
    'Cell_Availability': 'cell_availability',
    'CSFB_SR': 'csfb_sr'
}

def parse_float(val, default_val=0.0):
    try:
        if val is None or str(val).strip() == '':
            return default_val
        return float(val)
    except ValueError:
        return default_val

def clip_value(col, val):
    if col in BOUNDS:
        min_v, max_v = BOUNDS[col]
        return max(min_v, min(max_v, val))
    return val

def run_standalone_preprocessing():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    input_file = os.path.join(base_dir, 'Dataset_Clean_ML.csv')
    sample_file = os.path.join(base_dir, 'seed_data', 'tractor_kpm_sample.csv')
    output_file = os.path.join(base_dir, 'cleaned_dataset_output.csv')

    print("=" * 70)
    print("🚀 STANDALONE 5G TELEMETRY CLEANING & EXPORT PIPELINE")
    print("=" * 70)

    target_file = input_file if os.path.exists(input_file) else sample_file
    if not os.path.exists(target_file):
        print(f"❌ Error: Dataset file not found at {target_file}")
        return

    print(f"📂 Reading input file: {os.path.basename(target_file)}")

    # Detect delimiter
    delimiter = ';'
    with open(target_file, 'r', encoding='utf-8', errors='ignore') as f:
        first_line = f.readline()
        if ';' not in first_line and ',' in first_line:
            delimiter = ','

    rows = []
    max_rows = int(os.getenv("PREPROCESS_MAX_ROWS", "50000"))
    with open(target_file, 'r', encoding='utf-8', errors='ignore') as f:
        reader = csv.DictReader(f, delimiter=delimiter)
        raw_headers = reader.fieldnames
        for i, row in enumerate(reader):
            rows.append(row)
            if max_rows > 0 and i + 1 >= max_rows:
                break

    print(f"📊 Raw Data Loaded: {len(rows)} rows")

    # Map headers to standard names
    cleaned_headers_map = {h: HEADER_MAP.get(h, h.lower()) for h in raw_headers}

    # Forward fill cache per cell
    last_known_per_cell = {}

    processed_rows = []
    for row in rows:
        cell_id = row.get('Cell_Name') or row.get('cell_id') or 'cell_default'
        if cell_id not in last_known_per_cell:
            last_known_per_cell[cell_id] = {}

        processed = {}

        # 1. Clean & impute raw numeric KPIs
        for orig_h, val in row.items():
            norm_h = cleaned_headers_map[orig_h]

            if norm_h in ['timestamp', 'cell_id', 'gnb_id', 'eNodeB_Function_Name']:
                processed[norm_h] = val
                continue

            # Forward-fill if missing
            default_v = DEFAULTS.get(norm_h, 0.0)
            if val is None or str(val).strip() == '':
                val_num = last_known_per_cell[cell_id].get(norm_h, default_v)
            else:
                val_num = parse_float(val, default_v)
                last_known_per_cell[cell_id][norm_h] = val_num

            # Apply 3GPP Physical Bounds Clipping
            val_num = clip_value(norm_h, val_num)
            processed[norm_h] = val_num

        # 2. Compute Engineered Features
        dl_tp = parse_float(processed.get('dl_throughput_mbps', 15.0))
        ul_tp = parse_float(processed.get('ul_throughput_mbps', 2.0))
        rrc_sr = parse_float(processed.get('kpi_rrc_sr', 99.9))
        dcr = parse_float(processed.get('kpi_dcr', 0.0))
        erab_sr = parse_float(processed.get('kpi_erab_sr', 99.9))
        avail = parse_float(processed.get('cell_availability', 100.0))

        # Cross Telecom Features
        processed['dl_ul_ratio'] = round(dl_tp / (ul_tp + 0.1), 4)
        processed['rrc_erab_interaction'] = round((rrc_sr * erab_sr) / 100.0, 4)
        processed['network_stress_index'] = round((dcr * 50.0) + (100.0 - avail) + (100.0 - rrc_sr), 4)

        # Lag & Rolling approximations
        prev_dcr = last_known_per_cell[cell_id].get('prev_kpi_dcr', dcr)
        prev_dl = last_known_per_cell[cell_id].get('prev_dl_tp', dl_tp)
        processed['kpi_dcr_lag1'] = prev_dcr
        processed['dl_throughput_mbps_lag1'] = prev_dl

        # Cache for next lag
        last_known_per_cell[cell_id]['prev_kpi_dcr'] = dcr
        last_known_per_cell[cell_id]['prev_dl_tp'] = dl_tp

        # Time features (Hour sin/cos)
        ts_str = str(processed.get('timestamp', ''))
        try:
            dt = datetime.fromisoformat(ts_str.replace('Z', ''))
            hour = dt.hour + dt.minute / 60.0
            processed['hour_sin'] = round(math.sin(2 * math.pi * hour / 24.0), 4)
            processed['hour_cos'] = round(math.cos(2 * math.pi * hour / 24.0), 4)
        except Exception:
            processed['hour_sin'] = 0.0
            processed['hour_cos'] = 0.0

        # Anomaly Target Label (aligned with DigitalTwinEngine telecom rules)
        hosr = parse_float(processed.get('handover_success_rate', 100.0), 100.0)
        processed['is_anomaly'] = 1 if (dcr > 0.05 or rrc_sr < 99.0 or avail < 99.0 or hosr < 95.0) else 0

        processed_rows.append(processed)

    # Export to cleaned CSV
    output_fieldnames = list(processed_rows[0].keys())
    with open(output_file, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=output_fieldnames)
        writer.writeheader()
        writer.writerows(processed_rows)

    anomalies_count = sum(r['is_anomaly'] for r in processed_rows)
    print("=" * 70)
    print("✅ PREPROCESSING & CLEANING COMPLETE SUCCESSFULY!")
    print(f"📁 Output File Created: {output_file}")
    print(f"📊 Cleaned Data Rows: {len(processed_rows)}")
    print(f"⚡ Total Features Generated: {len(output_fieldnames)}")
    print(f"🚨 Anomalies Detected in Dataset: {anomalies_count}")
    print("=" * 70)

if __name__ == '__main__':
    run_standalone_preprocessing()
