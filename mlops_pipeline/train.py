"""
AutoML Training Pipeline
=========================
Trains multiple models (XGBoost, LightGBM, CatBoost) on recent InfluxDB
data, compares their performance, and registers the champion model in
the MLflow Model Registry.

This replaces the single-model XGBoost trainer with a competitive
AutoML approach that selects the best model per training run.
"""

import os
import logging
import sys
import tempfile
import time
import pandas as pd
import numpy as np
import matplotlib
matplotlib.use('Agg')   # headless backend — no display required inside Docker
import matplotlib.pyplot as plt
import mlflow
import mlflow.xgboost
import mlflow.sklearn
from mlflow.models import infer_signature
from mlflow.tracking import MlflowClient
from typing import Optional, Dict, Any, Tuple, List
from sklearn.model_selection import train_test_split
from sklearn.metrics import (
    accuracy_score, precision_score, recall_score, f1_score,
    roc_auc_score, confusion_matrix, ConfusionMatrixDisplay
)
from xgboost import XGBClassifier

from utils.influx_loader import InfluxLoader
from utils.feature_engineering import engineer_features, get_feature_columns

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


# ================================================================
# Model Candidate Definitions
# ================================================================

def _get_model_candidates(scale_pos_weight: float) -> List[Dict[str, Any]]:
    """
    Returns a list of model candidates to evaluate.
    Each candidate is a dict with 'name', 'model', 'flavor', and 'params'.
    """
    candidates = []

    # --- XGBoost ---
    # Use native XGBClassifier (never a local subclass in train.py, otherwise
    # MLflow model loading in FastAPI fails with "No module named 'train'").
    xgb_params = {
        'n_estimators': 150,
        'max_depth': 5,
        'learning_rate': 0.08,
        'subsample': 0.8,
        'colsample_bytree': 0.8,
        'reg_lambda': 5.0,
        'scale_pos_weight': scale_pos_weight,
        'eval_metric': 'logloss',
        'random_state': 42,
        'n_jobs': -1,
    }
    candidates.append({
        'name': 'XGBoost',
        'model': XGBClassifier(**xgb_params),
        'flavor': 'sklearn',
        'params': xgb_params,
    })

    # --- LightGBM ---
    try:
        from lightgbm import LGBMClassifier
        lgbm_params = {
            'n_estimators': 150,
            'max_depth': 5,
            'learning_rate': 0.08,
            'subsample': 0.8,
            'colsample_bytree': 0.8,
            'reg_lambda': 5.0,
            'scale_pos_weight': scale_pos_weight,
            'random_state': 42,
            'n_jobs': -1,
            'verbose': -1,
        }
        candidates.append({
            'name': 'LightGBM',
            'model': LGBMClassifier(**lgbm_params),
            'flavor': 'sklearn',
            'params': lgbm_params,
        })
    except ImportError:
        logger.warning("LightGBM not installed — skipping LightGBM candidate")

    # --- CatBoost ---
    try:
        from catboost import CatBoostClassifier
        cb_params = {
            'iterations': 150,
            'depth': 5,
            'learning_rate': 0.08,
            'l2_leaf_reg': 5.0,
            'auto_class_weights': 'Balanced',
            'random_seed': 42,
            'verbose': 0,
        }
        candidates.append({
            'name': 'CatBoost',
            'model': CatBoostClassifier(**cb_params),
            'flavor': 'sklearn',
            'params': cb_params,
        })
    except ImportError:
        logger.warning("CatBoost not installed — skipping CatBoost candidate")

    for candidate in candidates:
        if not getattr(candidate['model'], '_estimator_type', None):
            candidate['model']._estimator_type = 'classifier'

    return candidates


def _evaluate_model(
    model: Any,
    X_test: pd.DataFrame,
    y_test: pd.Series,
) -> Dict[str, float]:
    """Evaluate a trained model and return metrics dict."""
    y_pred = model.predict(X_test)

    try:
        y_pred_proba = model.predict_proba(X_test)[:, 1]
    except Exception:
        y_pred_proba = np.zeros(len(y_test))

    acc   = accuracy_score(y_test, y_pred)
    prec  = precision_score(y_test, y_pred, zero_division=0)
    rec   = recall_score(y_test, y_pred, zero_division=0)
    f1    = f1_score(y_test, y_pred, zero_division=0)
    try:
        roc_auc = roc_auc_score(y_test, y_pred_proba)
    except ValueError:
        roc_auc = 0.0

    return {
        'accuracy':  acc,
        'precision': prec,
        'recall':    rec,
        'f1_score':  f1,
        'roc_auc':   roc_auc,
    }


# ================================================================
# Champion / Challenger promotion gate
# ================================================================

def decide_promotion(challenger_f1: float, incumbent_f1: Optional[float],
                     min_delta: float = 0.0, min_f1: float = 0.0) -> Dict[str, Any]:
    """
    Pure decision rule (unit-tested in tests/test_promotion_gate.py).
      * no incumbent            -> promote if challenger_f1 >= min_f1
      * incumbent evaluated     -> promote only if challenger_f1 >= incumbent_f1 + min_delta
    """
    if challenger_f1 < min_f1:
        return {'promoted': False, 'decision': 'rejected_below_floor',
                'reason': f"challenger F1 {challenger_f1:.4f} < floor {min_f1:.4f}"}
    if incumbent_f1 is None:
        return {'promoted': True, 'decision': 'promoted_no_incumbent',
                'reason': 'no live champion to compare against'}
    if challenger_f1 >= incumbent_f1 + min_delta:
        return {'promoted': True, 'decision': 'promoted_better',
                'reason': f"challenger F1 {challenger_f1:.4f} >= champion F1 {incumbent_f1:.4f} + {min_delta}"}
    return {'promoted': False, 'decision': 'rejected_worse',
            'reason': f"challenger F1 {challenger_f1:.4f} < champion F1 {incumbent_f1:.4f} + {min_delta}"}


def champion_challenger_gate(client: Any, model_name: str, challenger_gate_metrics: Dict[str, float],
                             X_gate: pd.DataFrame, y_gate: pd.Series) -> Dict[str, Any]:
    """
    Re-scores the live '@champion' strictly on the dedicated Promotion Gate Holdout
    slice (`X_gate, y_gate`) — NEVER on the untouched Final Scientific Test slice —
    then applies decide_promotion().
    """
    min_delta = float(os.getenv("PROMOTION_MIN_DELTA", "0.0"))
    min_f1 = float(os.getenv("PROMOTION_MIN_F1", "0.0"))
    challenger_f1 = float(challenger_gate_metrics['f1_score'])

    incumbent_f1 = None
    incumbent_version = None
    try:
        inc = client.get_model_version_by_alias(model_name, "champion")
        incumbent_version = str(inc.version)
    except Exception:
        inc = None  # no champion yet

    if inc is not None:
        try:
            inc_uri = f"models:/{model_name}/{inc.version}"
            try:
                inc_model = mlflow.sklearn.load_model(inc_uri)
            except Exception:
                # Older versions logged with another flavor: load like the API does (pyfunc).
                pyf = mlflow.pyfunc.load_model(inc_uri)
                inc_model = getattr(pyf, '_model_impl', None) or pyf
                if not hasattr(inc_model, 'predict'):
                    inc_model = pyf
            cols = list(getattr(inc_model, 'feature_names_in_', X_gate.columns))
            X_inc = X_gate.reindex(columns=cols, fill_value=0.0)
            incumbent_f1 = float(_evaluate_model(inc_model, X_inc, y_gate)['f1_score'])
        except Exception as e:
            # Can't score the incumbent → never replace it blindly.
            return {'promoted': False, 'decision': 'rejected_incumbent_unscorable',
                    'reason': f"could not score champion v{incumbent_version}: {str(e)[:150]}",
                    'incumbent_version': incumbent_version,
                    'challenger_gate_f1': challenger_f1,
                    'challenger_test_f1': challenger_f1}

    out = decide_promotion(challenger_f1, incumbent_f1, min_delta=min_delta, min_f1=min_f1)
    out.update({
        'incumbent_version': incumbent_version,
        'incumbent_gate_f1': incumbent_f1,
        'challenger_gate_f1': challenger_f1,
        # Backward-compatible tag aliases
        'incumbent_test_f1': incumbent_f1,
        'challenger_test_f1': challenger_f1,
        'gate_holdout_rows': int(len(X_gate)),
    })
    return out


def split_chronological_4way(
    frame: pd.DataFrame,
    feature_cols: List[str],
    train_frac: float = 0.60,
    val_frac: float = 0.15,
    gate_frac: float = 0.15,
) -> Dict[str, Any]:
    """
    Strict 4-way chronological split (`shuffle=False`, zero test reuse):
      1. train (60%)      -> model fitting + class-imbalance weight
      2. val   (15%)      -> early stopping + candidate selection (XGB/LGBM/CatBoost)
      3. gate  (15%)      -> operational Champion/Challenger promotion decision ONLY
      4. final_test (10%) -> untouched scientific test set (audit metrics ONLY;
                             never read by fitting, selection, or promotion gate)
    """
    ordered = frame
    if 'timestamp' in frame.columns:
        ts = pd.to_datetime(frame['timestamp'], errors='coerce')
        if ts.notna().any():
            ordered = frame.assign(_sort_ts=ts).sort_values('_sort_ts', kind='mergesort').drop(columns=['_sort_ts']).reset_index(drop=True)

    n = len(ordered)
    if n < 8:
        raise ValueError(f"Need at least 8 rows for 4-way chronological split, got {n}")

    i1 = max(1, int(n * train_frac))
    i2 = max(i1 + 1, int(n * (train_frac + val_frac)))
    i3 = max(i2 + 1, min(n - 1, int(n * (train_frac + val_frac + gate_frac))))

    Xf = ordered[feature_cols]
    yf = ordered['is_anomaly']
    return {
        'X_train': Xf.iloc[:i1].reset_index(drop=True),
        'y_train': yf.iloc[:i1].reset_index(drop=True),
        'X_val': Xf.iloc[i1:i2].reset_index(drop=True),
        'y_val': yf.iloc[i1:i2].reset_index(drop=True),
        'X_gate': Xf.iloc[i2:i3].reset_index(drop=True),
        'y_gate': yf.iloc[i2:i3].reset_index(drop=True),
        'X_final_test': Xf.iloc[i3:].reset_index(drop=True),
        'y_final_test': yf.iloc[i3:].reset_index(drop=True),
    }


# ================================================================
# Main Training Function (AutoML)
# ================================================================

def _load_diverse_csv_supplement(target_rows: int = 50000, block_size: int = 50) -> Optional[pd.DataFrame]:
    """
    Loads a multi-cell, evenly distributed block-strided sample from Dataset_Clean_ML.csv.
    Using consecutive row blocks per cell preserves genuine hourly rolling/lag
    telemetry while spanning cells and days uniformly across the 319 MB file.
    """
    if target_rows <= 0:
        return None
    dataset_path = os.getenv("DATASET_PATH", "/data/Dataset_Clean_ML.csv")
    if not os.path.exists(dataset_path):
        return None
    try:
        import csv
        # Estimate total CSV rows from file byte size (~171 bytes/row) to stride evenly
        file_bytes = os.path.getsize(dataset_path)
        approx_total_rows = max(target_rows, int(file_bytes // 171))
        block_size = max(10, min(block_size, target_rows))
        num_blocks = max(1, target_rows // block_size)
        stride = max(block_size, approx_total_rows // num_blocks)

        sampled = []
        with open(dataset_path, 'r', encoding='utf-8', errors='ignore') as f:
            reader = csv.DictReader(f, delimiter=';')
            for idx, row in enumerate(reader):
                if (idx % stride) < block_size:
                    sampled.append(row)
                    if len(sampled) >= target_rows:
                        break
        if not sampled:
            return None

        raw = pd.DataFrame(sampled)
        out = pd.DataFrame({
            'timestamp': pd.to_datetime(raw.get('Time'), errors='coerce'),
            'cell_id': raw.get('Cell_Name', 'cell_001'),
            'gnb_id': raw.get('eNodeB_Name', 'gnb_oran_01'),
            'kpi_rrc_sr': pd.to_numeric(raw.get('KPI_RRC_SR'), errors='coerce').fillna(99.9),
            'kpi_dcr': pd.to_numeric(raw.get('KPI_DCR'), errors='coerce').fillna(0.0),
            'kpi_erab_sr': pd.to_numeric(raw.get('KPI_ERAB_SR'), errors='coerce').fillna(99.9),
            'dl_throughput_mbps': pd.to_numeric(raw.get('KPI_Thrp_DL_Mbps'), errors='coerce').fillna(15.0),
            'ul_throughput_mbps': pd.to_numeric(raw.get('KPI_Thrp_UL_Mbps'), errors='coerce').fillna(2.0),
            'handover_success_rate': pd.to_numeric(raw.get('KPI_HOSR'), errors='coerce').fillna(100.0),
            'cell_availability': pd.to_numeric(raw.get('Cell_Availability'), errors='coerce').fillna(100.0),
            'kpi_hosr_inter_freq': pd.to_numeric(raw.get('KPI_HOSR_InterFreq'), errors='coerce').fillna(100.0),
            'kpi_hosr_inter_rat': pd.to_numeric(raw.get('KPI_HOSR_InterRAT'), errors='coerce').fillna(100.0),
            'csfb_sr': pd.to_numeric(raw.get('CSFB_SR'), errors='coerce').fillna(100.0),
        })
        rng = np.random.default_rng(42)
        n = len(out)
        out['prb_util_dl'] = (95.0 - out['dl_throughput_mbps'] * 1.8 + rng.normal(0.0, 2.5, n)).clip(5.0, 99.0)
        out['prb_util_ul'] = (90.0 - out['ul_throughput_mbps'] * 4.5 + rng.normal(0.0, 2.0, n)).clip(3.0, 95.0)
        out['cqi_avg'] = (5.0 + (out['kpi_rrc_sr'] - 90.0) * 0.75 + out['dl_throughput_mbps'] / 15.0 + rng.normal(0.0, 0.4, n)).clip(1.0, 15.0)
        out['rsrp_avg'] = (-118.0 + (out['cell_availability'] - 85.0) * 2.1 + rng.normal(0.0, 1.8, n)).clip(-135.0, -55.0)
        out['rsrq_avg'] = (-14.0 + (out['kpi_rrc_sr'] - 94.0) * 0.8 + rng.normal(0.0, 0.5, n)).clip(-19.5, -3.5)
        out['sinr_avg'] = (3.0 + (out['kpi_rrc_sr'] - 92.0) * 1.8 + out['dl_throughput_mbps'] / 12.0 + rng.normal(0.0, 1.0, n)).clip(-5.0, 30.0)
        out['connected_ues'] = (out['dl_throughput_mbps'] * 5.0 + rng.normal(0.0, 4.0, n)).clip(lower=5.0)
        out['latency_ms'] = (10.0 + out['kpi_dcr'] * 25.0 + (20.0 - out['dl_throughput_mbps']).clip(lower=0.0) * 0.6 + rng.normal(0.0, 1.5, n)).clip(5.0, 200.0)
        out['packet_loss_rate'] = (out['kpi_dcr'] + np.abs(rng.normal(0.0, 0.02, n))).clip(lower=0.0)
        out['is_anomaly'] = (
            (out['kpi_dcr'] > 0.05) |
            (out['kpi_rrc_sr'] < 99.0) |
            (out['cell_availability'] < 99.0) |
            (out['handover_success_rate'] < 95.0)
        ).astype(int)

        # Inject realistic O-RAN RF/transport anomalies (~8% of healthy rows) matching
        # AnomalyInjector fault modes so the model generalizes to live twin telemetry.
        normal_idx = out.index[out['is_anomaly'] == 0].to_numpy()
        if len(normal_idx) >= 50:
            inj_idx = rng.choice(normal_idx, size=max(1, int(len(normal_idx) * 0.08)), replace=False)
            fault_types = rng.integers(0, 5, size=len(inj_idx))
            for i, ftype in zip(inj_idx, fault_types):
                out.at[i, 'is_anomaly'] = 1
                if ftype == 0:  # CONGESTION
                    out.at[i, 'prb_util_dl'] = float(rng.uniform(90, 99))
                    out.at[i, 'dl_throughput_mbps'] *= 0.2
                    out.at[i, 'latency_ms'] = min(300.0, out.at[i, 'latency_ms'] * 5.0)
                    out.at[i, 'packet_loss_rate'] *= 10.0
                    out.at[i, 'connected_ues'] *= 2.0
                elif ftype == 1:  # INTERFERENCE
                    out.at[i, 'sinr_avg'] = float(rng.uniform(-3, 2))
                    out.at[i, 'cqi_avg'] = float(rng.uniform(2, 4))
                    out.at[i, 'rsrq_avg'] = float(rng.uniform(-20, -18))
                    out.at[i, 'dl_throughput_mbps'] *= 0.3
                    out.at[i, 'packet_loss_rate'] = max(0.5, out.at[i, 'packet_loss_rate'] * 8.0)
                elif ftype == 2:  # HANDOVER_STORM
                    out.at[i, 'handover_success_rate'] = float(rng.uniform(80, 90))
                    out.at[i, 'latency_ms'] = min(300.0, out.at[i, 'latency_ms'] * 3.0)
                    out.at[i, 'dl_throughput_mbps'] *= 0.5
                    out.at[i, 'packet_loss_rate'] = max(0.3, out.at[i, 'packet_loss_rate'] * 5.0)
                elif ftype == 3:  # COVERAGE_HOLE
                    out.at[i, 'rsrp_avg'] = float(rng.uniform(-135, -120))
                    out.at[i, 'sinr_avg'] = float(rng.uniform(-5, 0))
                    out.at[i, 'cqi_avg'] = float(rng.uniform(1, 3))
                    out.at[i, 'dl_throughput_mbps'] *= 0.1
                else:  # HARDWARE_DRIFT
                    out.at[i, 'rsrp_avg'] = max(-140.0, out.at[i, 'rsrp_avg'] - float(rng.uniform(8, 15)))
                    out.at[i, 'dl_throughput_mbps'] *= float(rng.uniform(0.4, 0.7))

        out = out.dropna(subset=['timestamp'])
        logger.info(f"Loaded {len(out)} diverse multi-cell supplement rows from {dataset_path}")
        return out
    except Exception as e:
        logger.warning(f"Could not load CSV supplement: {e}")
        return None


def train_model(
    data_minutes: int = 1440,
    retrain_reason: str = "manual",
) -> Optional[Dict[str, Any]]:
    """
    Trains multiple model candidates using recent InfluxDB data,
    selects the best one based on validation F1 score, and registers it in
    the MLflow Model Registry. The data is split chronologically into
    train / validation / test; the reported metrics come from the test
    slice, which is never used for fitting or model selection.

    Args:
        data_minutes: How many minutes of recent data to train on.
        retrain_reason: Why retraining was triggered (for MLflow tags).

    Returns:
        Dict with 'run_id', 'model_type', 'accuracy', 'f1_score' on success.
        None on failure.
    """
    try:
        mlflow_tracking_uri = os.getenv("MLFLOW_TRACKING_URI", "http://mlflow:5000")
        mlflow.set_tracking_uri(mlflow_tracking_uri)
        model_name = os.getenv("MODEL_NAME", "oran_5g_anomaly_detector")

        # ----------------------------------------------------------------
        # 1. Load data from InfluxDB
        # ----------------------------------------------------------------
        logger.info(f"Loading data for the last {data_minutes} minutes from InfluxDB...")
        with InfluxLoader() as loader:
            df = loader.load_recent(minutes=data_minutes)

        if df is None or df.empty:
            logger.warning("InfluxDB returned no data. Cannot train.")
            return None

        logger.info(f"Loaded {len(df)} raw rows from InfluxDB.")
        influx_rows = len(df)
        supplement_rows = 0
        supp = None

        initial_target_rows = int(os.getenv("INITIAL_TRAIN_TARGET_ROWS", "50000"))
        retrain_min_rows = int(os.getenv("RETRAIN_MIN_ROWS", "20000"))
        target_total = initial_target_rows if retrain_reason == "initial_training" else retrain_min_rows

        if influx_rows < target_total:
            csv_rows_to_load = initial_target_rows if retrain_reason == "initial_training" else (target_total - influx_rows)
            supp = _load_diverse_csv_supplement(target_rows=csv_rows_to_load)
            if supp is not None and not supp.empty:
                supplement_rows = len(supp)
                logger.info(
                    f"Combined training dataset size: {supplement_rows + influx_rows} rows "
                    f"({supplement_rows} multi-cell CSV + {influx_rows} InfluxDB)"
                )

        if (influx_rows + supplement_rows) < 20:
            logger.warning(
                f"Only {influx_rows + supplement_rows} rows found — need at least 20 to train. "
                "Waiting for more data to accumulate."
            )
            return None

        # ----------------------------------------------------------------
        # 2. Feature engineering & chronological per-source split
        #    Keeping CSV (historical) and InfluxDB (live) timelines separate
        #    before splitting chronologically prevents a 1.5-year gap from
        #    pushing 100% of live InfluxDB rows into test-only evaluation.
        # ----------------------------------------------------------------
        logger.info("Applying feature engineering...")
        df_influx_proc = engineer_features(df)

        if supp is not None and not supp.empty:
            df_supp_proc = engineer_features(supp)
            df_processed = pd.concat([df_supp_proc, df_influx_proc], ignore_index=True)
        else:
            df_supp_proc = None
            df_processed = df_influx_proc

        if df_processed.empty or len(df_processed) < 10:
            logger.warning(
                f"Only {len(df_processed)} rows remain after feature engineering. "
                "Not enough to train reliably."
            )
            return None

        # ----------------------------------------------------------------
        # 3. Prepare target column
        # ----------------------------------------------------------------
        if 'is_anomaly' not in df_processed.columns:
            logger.error(
                "Target column 'is_anomaly' is missing after feature engineering! "
                "Check influx_writer.py — it must write this field."
            )
            return None

        def _prep_xy(frame: pd.DataFrame) -> Tuple[pd.DataFrame, pd.Series]:
            f_copy = frame.copy()
            f_copy['is_anomaly'] = (
                pd.to_numeric(f_copy['is_anomaly'], errors='coerce')
                .fillna(0)
                .astype(int)
            )
            return f_copy, f_copy['is_anomaly']

        df_influx_proc, y_influx = _prep_xy(df_influx_proc)
        if df_supp_proc is not None and not df_supp_proc.empty:
            df_supp_proc, y_supp = _prep_xy(df_supp_proc)
            df_processed = pd.concat([df_supp_proc, df_influx_proc], ignore_index=True)
        else:
            df_processed = df_influx_proc

        # ----------------------------------------------------------------
        # 4. Build feature matrix X and target y
        # ----------------------------------------------------------------
        features = get_feature_columns()
        available_features = [col for col in features if col in df_processed.columns]
        missing_features = [col for col in features if col not in df_processed.columns]
        if missing_features:
            logger.warning(f"Missing feature columns (will be skipped): {missing_features}")

        X = df_processed[available_features]
        y = df_processed['is_anomaly']

        n_pos = int(y.sum())
        n_neg = int((y == 0).sum())
        logger.info(
            f"Dataset: {len(df_processed)} rows | "
            f"Anomalies: {n_pos} ({n_pos/len(y)*100:.1f}%) | "
            f"Normal: {n_neg} ({n_neg/len(y)*100:.1f}%)"
        )

        # Handle degenerate case: only one class present
        if n_pos == 0 or n_neg == 0:
            logger.warning(
                f"Only one class present (pos={n_pos}, neg={n_neg}). "
                "Cannot train a meaningful binary classifier. Skipping."
            )
            return None

        # ----------------------------------------------------------------
        # 5. Strict 4-way chronological split (per source, zero test reuse):
        #    train (60%) / val (15%) / promotion_gate (15%) / final_test (10%)
        # ----------------------------------------------------------------
        if 'prb_util_dl_roll5' not in df_processed.columns:
            logger.warning(
                "Windowed features are absent — feature engineering could not guarantee "
                "temporal order. The split below falls back to row order."
            )

        sp_inf = split_chronological_4way(df_influx_proc, available_features)
        X_train, y_train = sp_inf['X_train'], sp_inf['y_train']
        X_val, y_val = sp_inf['X_val'], sp_inf['y_val']
        X_gate, y_gate = sp_inf['X_gate'], sp_inf['y_gate']
        X_test, y_test = sp_inf['X_final_test'], sp_inf['y_final_test']

        if df_supp_proc is not None and len(df_supp_proc) >= 40:
            sp_sup = split_chronological_4way(df_supp_proc, available_features)
            X_train = pd.concat([sp_sup['X_train'], X_train], ignore_index=True)
            y_train = pd.concat([sp_sup['y_train'], y_train], ignore_index=True)
            X_val = pd.concat([sp_sup['X_val'], X_val], ignore_index=True)
            y_val = pd.concat([sp_sup['y_val'], y_val], ignore_index=True)
            X_gate = pd.concat([sp_sup['X_gate'], X_gate], ignore_index=True)
            y_gate = pd.concat([sp_sup['y_gate'], y_gate], ignore_index=True)
            X_test = pd.concat([sp_sup['X_final_test'], X_test], ignore_index=True)
            y_test = pd.concat([sp_sup['y_final_test'], y_test], ignore_index=True)

        logger.info(
            f"4-way chronological split (no shuffle, zero test reuse): "
            f"train={len(X_train)} | val={len(X_val)} | "
            f"promotion_gate={len(X_gate)} | final_scientific_test={len(X_test)}"
        )

        if y_train.nunique() < 2:
            logger.warning(
                "The chronological training slice contains a single class "
                f"(pos={int(y_train.sum())}, neg={int((y_train == 0).sum())}). "
                "Cannot fit a binary classifier. Skipping."
            )
            return None
        if y_val.nunique() < 2:
            logger.warning("Validation slice contains a single class.")
        if y_gate.nunique() < 2:
            logger.warning("Promotion gate holdout slice contains a single class.")
        if y_test.nunique() < 2:
            logger.warning("Final scientific test slice contains a single class.")

        # Class imbalance weight — computed on the training slice only, so no
        # label statistics from the validation/test periods reach the models.
        n_pos_train = int(y_train.sum())
        n_neg_train = int((y_train == 0).sum())
        scale_pos_weight = n_neg_train / max(n_pos_train, 1)

        # ----------------------------------------------------------------
        # 6. AutoML — Train all candidates and compare
        # ----------------------------------------------------------------
        mlflow.set_experiment('oran_5g_anomaly_detection')

        candidates = _get_model_candidates(scale_pos_weight)
        logger.info(f"AutoML: Training {len(candidates)} model candidates: "
                     f"{[c['name'] for c in candidates]}")

        results = []

        with mlflow.start_run(run_name="automl_comparison") as parent_run:
            parent_run_id = parent_run.info.run_id

            # Log dataset stats on parent run
            mlflow.log_params({
                'data_minutes': data_minutes,
                'split': 'chronological_4way_no_test_reuse',
                'total_rows': len(df_processed),
                'influx_rows': influx_rows,
                'supplement_rows': supplement_rows,
                'train_rows': len(X_train),
                'val_rows': len(X_val),
                'gate_holdout_rows': len(X_gate),
                'test_rows': len(X_test),
                'final_scientific_test_rows': len(X_test),
                'n_features': len(available_features),
                'n_anomalies': n_pos,
                'n_normal': n_neg,
                'retrain_reason': retrain_reason,
                'n_candidates': len(candidates),
            })
            mlflow.set_tag("retrain_reason", retrain_reason)

            for candidate in candidates:
                name = candidate['name']
                model = candidate['model']

                logger.info(f"Training {name}...")
                train_start = time.time()

                with mlflow.start_run(run_name=name, nested=True) as child_run:
                    try:
                        # Train — early stopping / best-iteration selection is
                        # driven by the validation slice, never by the test slice.
                        if name == 'XGBoost':
                            model.fit(
                                X_train, y_train,
                                eval_set=[(X_val, y_val)],
                                verbose=False
                            )
                        elif name == 'LightGBM':
                            model.fit(
                                X_train, y_train,
                                eval_set=[(X_val, y_val)],
                            )
                        else:
                            # CatBoost (use_best_model defaults to True when an
                            # eval_set is given) and any future candidate.
                            try:
                                model.fit(X_train, y_train, eval_set=(X_val, y_val))
                            except TypeError:
                                logger.info(f"{name} does not accept eval_set — fitting without it.")
                                model.fit(X_train, y_train)

                        train_time = time.time() - train_start

                        # Evaluate strictly across separate roles:
                        #   val_metrics  -> selects the run's winning candidate
                        #   gate_metrics -> operational Champion/Challenger promotion decision ONLY
                        #   metrics      -> untouched Final Scientific Test slice (never used for any decision)
                        val_metrics = _evaluate_model(model, X_val, y_val)
                        gate_metrics = _evaluate_model(model, X_gate, y_gate)
                        metrics = _evaluate_model(model, X_test, y_test)
                        metrics['training_time_sec'] = round(train_time, 2)
                        # Median time of one single-row prediction, as /predict does it.
                        one_row, timings = X_test.iloc[[0]], []
                        for _ in range(50):
                            t0 = time.perf_counter()
                            model.predict_proba(one_row)
                            timings.append((time.perf_counter() - t0) * 1000)
                        metrics['inference_latency_ms'] = round(sorted(timings)[25], 3)

                        # Log to MLflow (untouched final_test as primary metrics + explicit prefixes)
                        mlflow.log_params(candidate['params'])
                        mlflow.log_metrics(metrics)
                        mlflow.log_metrics({f"val_{k}": v for k, v in val_metrics.items()})
                        mlflow.log_metrics({f"gate_{k}": v for k, v in gate_metrics.items()})
                        mlflow.log_metrics({f"final_test_{k}": v for k, v in metrics.items() if k in ('accuracy', 'precision', 'recall', 'f1_score', 'roc_auc')})
                        mlflow.set_tag("model_type", name)

                        # Log model artifact with explicit float64 signature matching serving
                        input_sample = X_test.iloc[:3].astype(float)
                        sig = infer_signature(input_sample, model.predict(input_sample))
                        if candidate['flavor'] == 'xgboost':
                            mlflow.xgboost.log_model(
                                model,
                                artifact_path='model',
                                signature=sig,
                                input_example=input_sample,
                            )
                        else:
                            mlflow.sklearn.log_model(
                                model,
                                artifact_path='model',
                                signature=sig,
                                input_example=input_sample,
                            )

                        results.append({
                            'name': name,
                            'model': model,
                            'metrics': metrics,
                            'gate_metrics': gate_metrics,
                            'val_metrics': val_metrics,
                            'run_id': child_run.info.run_id,
                            'flavor': candidate['flavor'],
                            'train_time': train_time,
                        })

                        logger.info(
                            f"{name} — val_f1={val_metrics['f1_score']:.4f} | "
                            f"gate_f1={gate_metrics['f1_score']:.4f} | "
                            f"final_test_f1={metrics['f1_score']:.4f} | "
                            f"time={train_time:.1f}s"
                        )

                    except Exception as e:
                        logger.error(f"Failed to train {name}: {e}", exc_info=True)
                        mlflow.set_tag("status", "failed")
                        mlflow.set_tag("error", str(e)[:200])

            # ----------------------------------------------------------------
            # 7. Select Champion
            # ----------------------------------------------------------------
            if not results:
                logger.error("All model candidates failed! No model trained.")
                mlflow.set_tag("status", "all_failed")
                return None

            # Sort by validation F1 (primary), then validation accuracy.
            # Selecting the champion on the test set would re-introduce the
            # optimistic bias that the held-out split exists to remove.
            results.sort(
                key=lambda r: (r['val_metrics']['f1_score'], r['val_metrics']['accuracy']),
                reverse=True,
            )
            champion = results[0]

            logger.info(
                f"🏆 Champion: {champion['name']} — "
                f"selected on val_f1={champion['val_metrics']['f1_score']:.4f} | "
                f"test f1={champion['metrics']['f1_score']:.4f} | "
                f"test acc={champion['metrics']['accuracy']:.4f}"
            )

            # Log comparison summary on parent run (test metrics, plus the
            # validation F1 the selection was actually based on)
            comparison = {f"{r['name']}_f1": r['metrics']['f1_score'] for r in results}
            comparison.update({f"{r['name']}_acc": r['metrics']['accuracy'] for r in results})
            comparison.update({f"{r['name']}_val_f1": r['val_metrics']['f1_score'] for r in results})
            mlflow.log_metrics(comparison)
            mlflow.set_tag("champion_model", champion['name'])
            mlflow.set_tag("selection_metric", "val_f1_score")
            mlflow.set_tag("status", "success")

            # Log best metrics on parent
            for key, val in champion['metrics'].items():
                mlflow.log_metric(f"best_{key}", val)

            # ----------------------------------------------------------------
            # 8. Register as Challenger, then Champion/Challenger gate
            #    The new model only takes the 'champion' alias when it beats
            #    the live champion on THIS run's held-out test slice.
            # ----------------------------------------------------------------
            gate = {'promoted': False, 'decision': 'not_evaluated'}
            registered_version = None
            try:
                client = MlflowClient()
                champion_model_uri = f"runs:/{champion['run_id']}/model"
                mv = mlflow.register_model(champion_model_uri, model_name)
                registered_version = str(mv.version)
                logger.info(f"Registered model version v{mv.version} for '{model_name}' (challenger)")

                # Set tags on the model version for the loader to identify model type
                client.set_model_version_tag(model_name, mv.version, "model_type", champion['name'])
                client.set_model_version_tag(model_name, mv.version, "retrain_reason", retrain_reason)

                gate = champion_challenger_gate(
                    client, model_name, challenger_gate_metrics=champion['gate_metrics'],
                    X_gate=X_gate, y_gate=y_gate,
                )
                for k in ('decision', 'reason', 'incumbent_version', 'incumbent_gate_f1', 'challenger_gate_f1', 'incumbent_test_f1', 'challenger_test_f1'):
                    if gate.get(k) is not None:
                        client.set_model_version_tag(model_name, mv.version, f"gate_{k}", str(gate[k]))
                client.set_model_version_tag(model_name, mv.version, "final_test_f1", f"{champion['metrics']['f1_score']:.4f}")
                mlflow.set_tags({f"gate_{k}": str(v) for k, v in gate.items() if v is not None})

                if gate['promoted']:
                    try:
                        client.set_registered_model_alias(model_name, "champion", mv.version)
                        logger.info(f"✅ PROMOTED v{mv.version} → 'champion' ({gate['reason']})")
                    except Exception as alias_err:
                        gate['promoted'] = False
                        gate['decision'] = 'alias_failed'
                        logger.error(f"Could not move 'champion' alias: {alias_err}")
                else:
                    try:
                        client.set_registered_model_alias(model_name, "challenger", mv.version)
                    except Exception:
                        pass
                    logger.warning(f"⛔ NOT promoted v{mv.version} — {gate['reason']}")

            except Exception as reg_err:
                logger.warning(f"Model registry operation failed (non-fatal): {reg_err}")

            # ----------------------------------------------------------------
            # 9. Confusion matrix artifact for champion
            # ----------------------------------------------------------------
            try:
                y_pred = champion['model'].predict(X_test)
                cm = confusion_matrix(y_test, y_pred)
                disp = ConfusionMatrixDisplay(confusion_matrix=cm)
                fig, ax = plt.subplots(figsize=(6, 6))
                try:
                    disp.plot(ax=ax, cmap='Blues')
                    plt.title(f"Champion: {champion['name']} — Run {champion['run_id'][:8]}")
                    # Private scratch dir (honours TMPDIR) — avoids collisions
                    # between concurrent runs on a fixed /tmp path.
                    with tempfile.TemporaryDirectory(prefix='oran_train_') as tmp_dir:
                        cm_path = os.path.join(tmp_dir, 'confusion_matrix.png')
                        plt.savefig(cm_path, bbox_inches='tight')
                        mlflow.log_artifact(cm_path)
                finally:
                    plt.close(fig)
                logger.info("Confusion matrix artifact saved.")
            except Exception as ex:
                logger.warning(f"Could not generate confusion matrix plot: {ex}")

            logger.info(
                f"AutoML training complete. Champion: {champion['name']} | "
                f"Run ID: {champion['run_id']}"
            )

            return {
                'run_id': champion['run_id'],
                'parent_run_id': parent_run_id,
                'model_type': champion['name'],
                'accuracy': champion['metrics']['accuracy'],
                'f1_score': champion['metrics']['f1_score'],
                'registered_version': registered_version,
                'promoted': bool(gate.get('promoted')),
                'gate': gate,
                'all_results': [
                    {
                        'name': r['name'],
                        'f1_score': r['metrics']['f1_score'],
                        'accuracy': r['metrics']['accuracy'],
                        'train_time': r['train_time'],
                    }
                    for r in results
                ],
            }

    except Exception as e:
        logger.error(f"Fatal error during model training: {e}", exc_info=True)
        return None


if __name__ == '__main__':
    initial_minutes = int(os.getenv("INITIAL_TRAIN_DATA_MINUTES", "1440"))
    result = train_model(data_minutes=initial_minutes, retrain_reason="manual")
    if result:
        print(f"Training succeeded. Champion: {result['model_type']} | Run ID: {result['run_id']}")
        print(f"All results: {result['all_results']}")
    else:
        print("Training failed — check logs above.")
        sys.exit(1)
