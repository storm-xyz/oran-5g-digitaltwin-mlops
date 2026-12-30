"""
Dataset upload and background training service.
Handles streaming CSV uploads, validation, and auto-training via MLflow & XGBoost.
"""

import os
import csv
import uuid
import logging
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional, Tuple
import numpy as np
import pandas as pd
from fastapi import HTTPException, UploadFile, BackgroundTasks

from core.config import (
    UPLOAD_DIR, MAX_UPLOAD_BYTES, UPLOAD_CHUNK_SIZE,
    MIN_TRAINING_ROWS, MLFLOW_TRACKING_URI, MODEL_NAME, EXPERIMENT_NAME
)
from core.state import upload_status, model_manager, shap_explainer

logger = logging.getLogger(__name__)

# Map raw telecom dataset headers (e.g., Dataset_Clean_ML.csv) to canonical names
TELECOM_HEADER_MAP = {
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
    'CSFB_SR': 'csfb_sr',
}

CANONICAL_FEATURE_COLUMNS = [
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


TIMESTAMP_CANDIDATES = ('timestamp', 'Time', 'time', 'datetime', 'DateTime', 'date', 'Date')
GROUP_CANDIDATES = ('cell_id', 'Cell_Name', 'cell_name', 'enodeb', 'eNodeB_Name', 'gnb_id')


def _detect_time_and_group_columns(df_raw: pd.DataFrame) -> Tuple[Optional[pd.Series], Optional[pd.Series]]:
    """Detects valid timestamp and/or cell/group series from raw uploaded CSV."""
    ts_series = None
    for col in TIMESTAMP_CANDIDATES:
        if col in df_raw.columns:
            parsed = pd.to_datetime(df_raw[col], errors='coerce')
            if parsed.notna().mean() >= 0.80 and parsed.nunique() >= 4:
                ts_series = parsed
                break

    grp_series = None
    for col in GROUP_CANDIDATES:
        if col in df_raw.columns:
            s = df_raw[col].astype(str)
            if s.nunique() >= 2:
                grp_series = s
                break
    return ts_series, grp_series


def split_uploaded_dataset(
    df_raw: pd.DataFrame,
    X: pd.DataFrame,
    y: pd.Series,
    train_frac: float = 0.60,
    val_frac: float = 0.15,
    gate_frac: float = 0.15,
) -> Dict[str, Any]:
    """
    Splits uploaded CSV into 4 strictly disjoint slices (zero test reuse):
      fit (60%) / val (15%) / promotion_gate (15%) / final_test (10%)

    Strategy selection:
      1. `temporal_cell_aware_4way` / `temporal_4way`: when parseable timestamps exist,
         sorts strictly chronologically (mergesort preserving cell order on ties) so
         no future readings leak into fit/val/gate.
      2. `group_cell_aware_4way`: when no timestamp exists but >=4 cell/group IDs exist,
         partitions whole cell groups across fit/val/gate/final_test (zero cell leakage).
      3. `stratified_iid_4way`: fallback ONLY for generic non-temporal tabular CSVs
         lacking both timestamps and cell IDs.
    """
    from sklearn.model_selection import train_test_split

    ts_series, grp_series = _detect_time_and_group_columns(df_raw)
    n = len(X)

    if ts_series is not None:
        strategy = "temporal_cell_aware_4way" if grp_series is not None else "temporal_4way"
        order = np.argsort(ts_series.fillna(ts_series.min()).to_numpy(dtype='datetime64[ns]'), kind='mergesort')
        Xo = X.iloc[order].reset_index(drop=True)
        yo = y.iloc[order].reset_index(drop=True)
        i1 = max(1, int(n * train_frac))
        i2 = max(i1 + 1, int(n * (train_frac + val_frac)))
        i3 = max(i2 + 1, min(n - 1, int(n * (train_frac + val_frac + gate_frac))))
        return {
            "strategy": strategy,
            "X_fit": Xo.iloc[:i1], "y_fit": yo.iloc[:i1],
            "X_val": Xo.iloc[i1:i2], "y_val": yo.iloc[i1:i2],
            "X_gate": Xo.iloc[i2:i3], "y_gate": yo.iloc[i2:i3],
            "X_final_test": Xo.iloc[i3:], "y_final_test": yo.iloc[i3:],
        }

    if grp_series is not None and grp_series.nunique() >= 8:
        rng = np.random.default_rng(42)
        unique_groups = np.array(sorted(grp_series.unique()))
        rng.shuffle(unique_groups)
        ng = len(unique_groups)
        g1 = max(1, int(ng * train_frac))
        g2 = max(g1 + 1, int(ng * (train_frac + val_frac)))
        g3 = max(g2 + 1, min(ng - 1, int(ng * (train_frac + val_frac + gate_frac))))
        fit_g = set(unique_groups[:g1])
        val_g = set(unique_groups[g1:g2])
        gate_g = set(unique_groups[g2:g3])
        test_g = set(unique_groups[g3:])
        m_fit = grp_series.isin(fit_g).to_numpy()
        m_val = grp_series.isin(val_g).to_numpy()
        m_gate = grp_series.isin(gate_g).to_numpy()
        m_test = grp_series.isin(test_g).to_numpy()
        if y.iloc[m_fit].nunique() >= 2:
            return {
                "strategy": "group_cell_aware_4way",
                "X_fit": X.iloc[m_fit].reset_index(drop=True), "y_fit": y.iloc[m_fit].reset_index(drop=True),
                "X_val": X.iloc[m_val].reset_index(drop=True), "y_val": y.iloc[m_val].reset_index(drop=True),
                "X_gate": X.iloc[m_gate].reset_index(drop=True), "y_gate": y.iloc[m_gate].reset_index(drop=True),
                "X_final_test": X.iloc[m_test].reset_index(drop=True), "y_final_test": y.iloc[m_test].reset_index(drop=True),
            }

    # Generic i.i.d. tabular CSV fallback (no timestamps and no multi-cell groups)
    def _safe_split(Xa, ya, test_frac):
        strat = ya if (ya.sum() >= 2 and (ya == 0).sum() >= 2) else None
        return train_test_split(Xa, ya, test_size=test_frac, stratify=strat, random_state=42)

    X_rem, X_final, y_rem, y_final = _safe_split(X, y, 1.0 - (train_frac + val_frac + gate_frac))
    gate_rel = gate_frac / (train_frac + val_frac + gate_frac)
    X_fitval, X_gate, y_fitval, y_gate = _safe_split(X_rem, y_rem, gate_rel)
    val_rel = val_frac / (train_frac + val_frac)
    X_fit, X_val, y_fit, y_val = _safe_split(X_fitval, y_fitval, val_rel)
    return {
        "strategy": "stratified_iid_4way",
        "X_fit": X_fit.reset_index(drop=True), "y_fit": y_fit.reset_index(drop=True),
        "X_val": X_val.reset_index(drop=True), "y_val": y_val.reset_index(drop=True),
        "X_gate": X_gate.reset_index(drop=True), "y_gate": y_gate.reset_index(drop=True),
        "X_final_test": X_final.reset_index(drop=True), "y_final_test": y_final.reset_index(drop=True),
    }


def _normalize_telecom_dataframe(df: pd.DataFrame) -> tuple[pd.DataFrame, bool]:
    """
    Normalizes raw telecom CSV columns and computes the canonical 31-feature contract
    when 5G KPI columns are present. Returns (prepared_df, is_telecom_contract).
    """
    df = df.rename(columns={k: v for k, v in TELECOM_HEADER_MAP.items() if k in df.columns}).copy()
    telecom_signals = {'prb_util_dl', 'kpi_dcr', 'kpi_rrc_sr', 'dl_throughput_mbps', 'sinr_avg'}
    is_telecom = bool(telecom_signals & set(df.columns))
    if not is_telecom:
        return df, False

    defaults = {
        'prb_util_dl': 40.0, 'prb_util_ul': 25.0, 'cqi_avg': 11.0,
        'rsrp_avg': -85.0, 'rsrq_avg': -9.0, 'sinr_avg': 18.0,
        'connected_ues': 50.0, 'dl_throughput_mbps': 15.0, 'ul_throughput_mbps': 2.0,
        'latency_ms': 10.0, 'packet_loss_rate': 0.0, 'handover_success_rate': 99.0,
        'kpi_rrc_sr': 99.9, 'kpi_dcr': 0.0, 'kpi_erab_sr': 99.9,
        'cell_availability': 100.0, 'csfb_sr': 100.0,
        'kpi_hosr_inter_freq': 100.0, 'kpi_hosr_inter_rat': 100.0,
    }
    for col, val in defaults.items():
        if col not in df.columns:
            df[col] = val
        else:
            df[col] = pd.to_numeric(df[col], errors='coerce').fillna(val)

    # Derive target if caller left default 'is_anomaly' and raw dataset didn't bundle it
    if 'is_anomaly' not in df.columns:
        df['is_anomaly'] = (
            (df['kpi_dcr'] > 0.05) |
            (df['kpi_rrc_sr'] < 99.0) |
            (df['cell_availability'] < 99.0) |
            (df['handover_success_rate'] < 95.0)
        ).astype(int)

    X = model_manager._prepare_features(df, offline=True)
    for col in CANONICAL_FEATURE_COLUMNS:
        if col not in X.columns:
            X[col] = 0.0
    X = X[CANONICAL_FEATURE_COLUMNS].astype(float)
    X['is_anomaly'] = pd.to_numeric(df['is_anomaly'], errors='coerce').fillna(0).astype(int)
    return X, True


def background_train_from_csv(filepath: str, target_column: str, delimiter: str = ','):
    """Background task: train model from uploaded CSV file."""
    try:
        upload_status["status"] = "training"
        upload_status["message"] = "Training model on uploaded data..."
        logger.info(f"Starting training from uploaded CSV: {filepath}")

        df = pd.read_csv(filepath, sep=delimiter)
        logger.info(f"Loaded {len(df)} rows, {len(df.columns)} columns from upload")

        df_norm, is_telecom_contract = _normalize_telecom_dataframe(df)
        effective_target = 'is_anomaly' if (is_telecom_contract and target_column == 'is_anomaly') else target_column

        if is_telecom_contract and effective_target == 'is_anomaly':
            y = df_norm['is_anomaly']
            X = df_norm[CANONICAL_FEATURE_COLUMNS]
            dropped_cols = [c for c in df.columns if c not in CANONICAL_FEATURE_COLUMNS and c != target_column]
        else:
            if target_column not in df.columns:
                upload_status["status"] = "error"
                upload_status["message"] = f"Target column '{target_column}' not found in data. Available: {list(df.columns)}"
                return

            if len(df) < MIN_TRAINING_ROWS:
                upload_status["status"] = "error"
                upload_status["message"] = f"Need at least {MIN_TRAINING_ROWS} rows to train, got {len(df)}"
                return

            y = pd.to_numeric(df[target_column], errors='coerce').fillna(0).astype(int)
            X = df.drop(columns=[target_column], errors='ignore')
            non_numeric = X.select_dtypes(include=['object', 'string', 'datetime']).columns
            dropped_cols = list(non_numeric)
            X = X.drop(columns=non_numeric, errors='ignore').astype(float).fillna(0)

        if len(X) < MIN_TRAINING_ROWS:
            upload_status["status"] = "error"
            upload_status["message"] = f"Need at least {MIN_TRAINING_ROWS} rows to train, got {len(X)}"
            return

        if X.empty or len(X.columns) == 0:
            upload_status["status"] = "error"
            upload_status["message"] = "No numeric features found in the data after removing text columns"
            return

        n_pos = int(y.sum())
        n_neg = int((y == 0).sum())
        logger.info(f"Dataset: {len(X)} rows | Features: {len(X.columns)} | Positive: {n_pos} | Negative: {n_neg}")

        if n_pos == 0 or n_neg == 0:
            upload_status["status"] = "error"
            upload_status["message"] = f"Need both classes (0 and 1) in target. Got positive={n_pos}, negative={n_neg}"
            return

        import mlflow
        import mlflow.xgboost
        import mlflow.sklearn
        from sklearn.metrics import accuracy_score, f1_score as sklearn_f1, precision_score, recall_score
        from xgboost import XGBClassifier

        mlflow.set_tracking_uri(MLFLOW_TRACKING_URI)
        mlflow.set_experiment(EXPERIMENT_NAME if is_telecom_contract else f"{EXPERIMENT_NAME}_custom")

        splits = split_uploaded_dataset(df, X, y)
        split_strategy = splits["strategy"]
        X_fit, y_fit = splits["X_fit"], splits["y_fit"]
        X_val, y_val = splits["X_val"], splits["y_val"]
        X_gate, y_gate = splits["X_gate"], splits["y_gate"]
        X_test, y_test = splits["X_final_test"], splits["y_final_test"]

        if y_fit.nunique() < 2:
            upload_status["status"] = "error"
            upload_status["message"] = f"Training slice ({split_strategy}) has only one class; upload a broader window."
            return

        n_pos_fit = int(y_fit.sum())
        n_neg_fit = int((y_fit == 0).sum())
        scale_pos_weight = n_neg_fit / max(n_pos_fit, 1)

        # Plain XGBClassifier (no function-local subclass): a local class cannot
        # be unpickled later, which made upload-path models unscorable by the
        # Champion/Challenger gate and by mlflow.sklearn.load_model.
        ScikitXGBClassifier = XGBClassifier

        with mlflow.start_run(run_name="csv_upload_training") as run:
            xgb_params = {
                'n_estimators': 150, 'max_depth': 6, 'learning_rate': 0.1,
                'subsample': 0.8, 'colsample_bytree': 0.8,
                'scale_pos_weight': scale_pos_weight,
                'eval_metric': 'logloss', 'random_state': 42, 'n_jobs': -1,
            }
            model = ScikitXGBClassifier(**xgb_params)
            eval_sets = [(X_val, y_val)] if len(X_val) > 0 and y_val.nunique() >= 2 else None
            if eval_sets:
                model.fit(X_fit, y_fit, eval_set=eval_sets, verbose=False)
            else:
                model.fit(X_fit, y_fit, verbose=False)

            # Promotion Gate Holdout metrics (used ONLY for Champion/Challenger comparison)
            y_gate_pred = model.predict(X_gate)
            gate_f1 = float(sklearn_f1(y_gate, y_gate_pred, zero_division=0))

            # Untouched Final Scientific Test metrics (reported to user/MLflow, NEVER used in gate)
            y_pred = model.predict(X_test)
            acc = accuracy_score(y_test, y_pred)
            f1 = sklearn_f1(y_test, y_pred, zero_division=0)
            prec = precision_score(y_test, y_pred, zero_division=0)
            rec = recall_score(y_test, y_pred, zero_division=0)

            metrics = {
                'accuracy': acc, 'f1_score': f1, 'precision': prec, 'recall': rec,
                'gate_f1_score': gate_f1, 'final_test_f1_score': f1,
            }
            mlflow.log_params(xgb_params)
            mlflow.log_params({
                'source': 'csv_upload',
                'split_strategy': split_strategy,
                'filename': upload_status.get('filename', 'unknown'),
                'train_rows': len(X_fit), 'val_rows': len(X_val),
                'gate_holdout_rows': len(X_gate), 'test_rows': len(X_test),
                'n_features': len(X.columns), 'dropped_columns': str(dropped_cols),
                'telecom_contract': is_telecom_contract,
            })
            mlflow.log_metrics(metrics)
            mlflow.set_tag("model_type", "XGBoost")
            mlflow.set_tag("retrain_reason", "csv_upload")
            # Same flavor as mlops_pipeline/train.py, so every registered version
            # loads the same way (sklearn API, feature_names_in_, predict_proba).
            mlflow.sklearn.log_model(model, artifact_path='model')

            run_id = run.info.run_id

        # Only promote to live @champion when the uploaded CSV matches the 31-feature 5G contract
        reload_success = False
        gate_decision = "not_evaluated"
        if is_telecom_contract:
            promoted = False
            try:
                from mlflow.tracking import MlflowClient
                client = MlflowClient()
                mv = mlflow.register_model(f"runs:/{run_id}/model", MODEL_NAME)
                client.set_model_version_tag(MODEL_NAME, str(mv.version), "model_type", "XGBoost")
                client.set_model_version_tag(MODEL_NAME, str(mv.version), "retrain_reason", "csv_upload")

                # Champion/Challenger gate: score the live champion on the same test slice.
                incumbent_f1 = None
                try:
                    inc = client.get_model_version_by_alias(MODEL_NAME, "champion")
                except Exception:
                    inc = None
                if inc is not None:
                    try:
                        inc_uri = f"models:/{MODEL_NAME}/{inc.version}"
                        try:
                            inc_model = mlflow.sklearn.load_model(inc_uri)
                        except Exception:
                            # Older versions logged with another flavor: load like model_loader does.
                            pyf = mlflow.pyfunc.load_model(inc_uri)
                            inc_model = getattr(pyf, '_model_impl', None) or pyf
                            if not hasattr(inc_model, 'predict'):
                                inc_model = pyf
                        cols = list(getattr(inc_model, 'feature_names_in_', X_gate.columns))
                        incumbent_f1 = float(sklearn_f1(
                            y_gate, inc_model.predict(X_gate.reindex(columns=cols, fill_value=0.0)),
                            zero_division=0))
                    except Exception as e:
                        incumbent_f1 = float('inf')  # unscorable incumbent is never replaced blindly
                        logger.warning(f"Could not score champion v{inc.version}: {e}")

                min_delta = float(os.getenv("PROMOTION_MIN_DELTA", "0.0"))
                min_f1 = float(os.getenv("PROMOTION_MIN_F1", "0.0"))
                if gate_f1 < min_f1:
                    promoted = False
                    gate_decision = f"rejected_below_floor (gate_F1={gate_f1:.4f} < {min_f1:.4f})"
                else:
                    promoted = incumbent_f1 is None or gate_f1 >= incumbent_f1 + min_delta
                    gate_decision = (
                        "promoted_no_incumbent" if incumbent_f1 is None
                        else ("promoted_better" if promoted else f"rejected_worse (champion gate_F1={incumbent_f1:.4f})")
                    )
                client.set_model_version_tag(MODEL_NAME, str(mv.version), "gate_decision", gate_decision)
                if promoted:
                    client.set_registered_model_alias(MODEL_NAME, "champion", str(mv.version))
                    logger.info(f"Promoted uploaded-CSV model v{mv.version} to 'champion' ({gate_decision})")
                else:
                    client.set_registered_model_alias(MODEL_NAME, "challenger", str(mv.version))
                    logger.warning(f"Uploaded-CSV model v{mv.version} NOT promoted: {gate_decision}")
            except Exception as reg_err:
                logger.warning(f"Model registration failed (non-fatal): {reg_err}")

            if promoted:
                reload_success = model_manager.load_model()
                if reload_success:
                    raw_model = model_manager.get_raw_model()
                    if raw_model:
                        shap_explainer.update_model(raw_model, model_manager.model_version or "")
        else:
            logger.info("Custom CSV schema did not match 5G 31-feature contract; logged to MLflow without replacing live @champion.")

        upload_status["status"] = "ready"
        upload_status["message"] = (
            f"Training complete! Accuracy: {acc:.1%}, F1: {f1:.1%}, "
            f"Precision: {prec:.1%}, Recall: {rec:.1%}"
            + ("" if is_telecom_contract else " (Custom schema: logged to MLflow, live 5G champion kept intact)")
        )
        upload_status["training_result"] = {
            "accuracy": round(acc, 4),
            "f1_score": round(f1, 4),
            "final_test_f1_score": round(f1, 4),
            "gate_f1_score": round(gate_f1, 4),
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "split_strategy": split_strategy,
            "features_used": list(X.columns),
            "dropped_columns": dropped_cols,
            "train_rows": len(X_fit),
            "val_rows": len(X_val),
            "gate_holdout_rows": len(X_gate),
            "test_rows": len(X_test),
            "model_reloaded": reload_success,
            "promotion_gate": gate_decision,
        }
        logger.info(f"CSV upload training complete: {upload_status['message']}")

    except Exception as e:
        logger.error(f"CSV upload training failed: {e}", exc_info=True)
        upload_status["status"] = "error"
        upload_status["message"] = f"Training failed: {str(e)}"


async def handle_csv_upload(
    file: UploadFile,
    target_column: str,
    background_tasks: BackgroundTasks
) -> Dict[str, Any]:
    """Streams an uploaded CSV to disk, validates schema, and schedules background training."""
    if not file.filename or not file.filename.lower().endswith('.csv'):
        raise HTTPException(status_code=400, detail="Only CSV files are supported")

    save_path = os.path.join(
        UPLOAD_DIR,
        f"upload_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}.csv"
    )
    total_bytes = 0
    try:
        with open(save_path, 'wb') as out_fh:
            while True:
                chunk = await file.read(UPLOAD_CHUNK_SIZE)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > MAX_UPLOAD_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail=f"File is too large. Maximum upload size is {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.",
                    )
                out_fh.write(chunk)
    except HTTPException:
        if os.path.exists(save_path):
            os.remove(save_path)
        raise

    try:
        with open(save_path, 'r', encoding='utf-8', errors='replace') as f:
            first_line = f.readline()
            delimiter = ';' if ';' in first_line and ',' not in first_line else ','
            f.seek(0)
            reader = csv.DictReader(f, delimiter=delimiter)
            fieldnames = reader.fieldnames
            row_count = sum(1 for _ in reader)
    except Exception as e:
        if os.path.exists(save_path):
            os.remove(save_path)
        raise HTTPException(status_code=400, detail=f"Invalid CSV format: {str(e)}")

    if row_count < MIN_TRAINING_ROWS:
        os.remove(save_path)
        raise HTTPException(
            status_code=400,
            detail=f"CSV has only {row_count} rows. Need at least {MIN_TRAINING_ROWS}.",
        )

    if not fieldnames:
        os.remove(save_path)
        raise HTTPException(status_code=400, detail="CSV has no column headers")

    upload_status.update({
        "last_upload": save_path,
        "filename": file.filename,
        "rows": row_count,
        "columns": len(fieldnames),
        "column_names": list(fieldnames),
        "status": "processing",
        "message": f"File '{file.filename}' uploaded ({row_count} rows, {len(fieldnames)} columns). Starting training...",
        "training_result": None,
        "uploaded_at": datetime.now(timezone.utc).isoformat(),
    })

    background_tasks.add_task(background_train_from_csv, save_path, target_column, delimiter)

    return {
        "status": "accepted",
        "message": f"File '{file.filename}' uploaded successfully. Training started in background.",
        "filename": file.filename,
        "rows": row_count,
        "columns": len(fieldnames),
        "column_names": list(fieldnames),
        "target_column": target_column,
    }
