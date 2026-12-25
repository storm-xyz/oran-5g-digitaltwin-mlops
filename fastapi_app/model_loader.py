"""
Model Manager with Version Control & Rollback
================================================
Manages model loading from MLflow with full version tracking, rollback
capability, and multi-model type support (XGBoost, LightGBM, CatBoost).
"""

import os
from typing import Tuple, Optional, List, Dict, Any
import threading
import logging
import numpy as np
import pandas as pd
import mlflow
from datetime import datetime, timezone

from online_features import online_feature_store, offline_transform

logger = logging.getLogger(__name__)


class ModelManager:
    def __init__(self):
        self.tracking_uri = os.getenv("MLFLOW_TRACKING_URI", "http://mlflow:5000")
        self.model_name = "oran_5g_anomaly_detector"
        self.model = None
        self.model_version = None
        self.model_type = None          # 'XGBoost', 'LightGBM', 'CatBoost'
        self.run_id = None
        self.model_stage = None
        self.last_reload_time = None
        self.model_metrics = None
        self._lock = threading.Lock()

        # Version control
        self._version_history: List[Dict[str, Any]] = []
        self._max_history = 50

        # Retraining history (synced from MLOps pipeline)
        self._retraining_history: List[Dict[str, Any]] = []
        self._engine_stats: Dict[str, Any] = {}

        # Drift status (synced from MLOps pipeline)
        self._drift_status: Dict[str, Any] = {}

        mlflow.set_tracking_uri(self.tracking_uri)

    def load_model(self) -> bool:
        with self._lock:
            try:
                logger.info(f"Connecting to MLflow tracking URI: {self.tracking_uri}")
                client = mlflow.MlflowClient()

                loaded = False
                old_version = self.model_version

                # 1. Try champion alias (MLflow 2.x preferred).
                # search_model_versions() does not surface aliases (MLflow
                # 2.19), so resolve the alias explicitly.
                champion = None
                try:
                    champion = client.get_model_version_by_alias(self.model_name, "champion")
                except Exception as e1:
                    logger.warning(f"Champion alias not found: {e1}")

                if champion is not None:
                    # A champion exists: serve it or nothing new. Falling back to
                    # "latest version" here could serve a model the gate rejected.
                    model_uri = f"models:/{self.model_name}/{champion.version}"
                    logger.info(f"Loading champion: {model_uri}")
                    self.model = mlflow.pyfunc.load_model(model_uri)  # raises -> old model stays
                    self.model_version = champion.version
                    self.run_id = champion.run_id
                    self.model_stage = "Production (champion)"
                    tags = getattr(champion, 'tags', {}) or {}
                    self.model_type = tags.get("model_type", "XGBoost")
                    loaded = True
                elif self.model is not None:
                    logger.warning("Champion alias unavailable; keeping the model already being served.")
                    return False

                # 2. Try Production stage (legacy MLflow)
                if not loaded:
                    try:
                        model_uri = f"models:/{self.model_name}/Production"
                        logger.info(f"Attempting to load model from Production stage: {model_uri}")
                        self.model = mlflow.pyfunc.load_model(model_uri)
                        versions = client.get_latest_versions(self.model_name, stages=["Production"])
                        if versions:
                            version_info = versions[0]
                            self.model_version = version_info.version
                            self.run_id = version_info.run_id
                            self.model_stage = "Production"
                            tags = getattr(version_info, 'tags', {}) or {}
                            self.model_type = tags.get("model_type", "XGBoost")
                        loaded = True
                        logger.info(f"Loaded model from Production stage (type={self.model_type}).")
                    except Exception as e2:
                        logger.warning(f"Production stage not found: {e2}")

                # 3. Fallback: load latest registered version
                if not loaded:
                    try:
                        all_versions = [
                            v for v in client.search_model_versions(f"name='{self.model_name}'")
                            if not str((getattr(v, 'tags', None) or {}).get("gate_decision", "")).startswith("rejected")
                        ]
                        if all_versions:
                            all_versions_sorted = sorted(all_versions, key=lambda v: int(v.version), reverse=True)
                            latest = all_versions_sorted[0]
                            model_uri = f"models:/{self.model_name}/{latest.version}"
                            logger.info(f"Attempting to load latest version: {model_uri}")
                            self.model = mlflow.pyfunc.load_model(model_uri)
                            self.model_version = latest.version
                            self.run_id = latest.run_id
                            self.model_stage = latest.current_stage or "None"
                            tags = getattr(latest, 'tags', {}) or {}
                            self.model_type = tags.get("model_type", "XGBoost")
                            loaded = True
                            logger.info(f"Loaded model version {latest.version} as fallback (type={self.model_type}).")
                        else:
                            logger.warning(f"No registered versions found for '{self.model_name}'.")
                    except Exception as e3:
                        logger.warning(f"Fallback load failed: {e3}")

                if not loaded:
                    return False

                # Fetch run metrics
                if self.run_id:
                    try:
                        run = client.get_run(self.run_id)
                        self.model_metrics = run.data.metrics
                    except Exception:
                        pass

                self.last_reload_time = datetime.now(timezone.utc).isoformat()

                # Record in version history
                if self.model_version != old_version:
                    self._record_version_change()

                logger.info(
                    f"Successfully loaded model {self.model_name} "
                    f"version {self.model_version} (type={self.model_type})"
                )
                return True

            except Exception as e:
                logger.error(f"Failed to load model from MLflow: {e}")
                return False

    def version_exists(self, version: str) -> bool:
        """True/False from the registry; raises when the registry cannot be reached."""
        found = mlflow.MlflowClient().search_model_versions(f"name='{self.model_name}'")
        return any(str(v.version) == str(version) for v in found)

    def rollback(self, target_version: str) -> bool:
        """
        Rollback to a specific model version.

        Args:
            target_version: The MLflow model version number to rollback to.

        Returns:
            True if rollback succeeded, False otherwise.
        """
        with self._lock:
            try:
                client = mlflow.MlflowClient()
                model_uri = f"models:/{self.model_name}/{target_version}"
                logger.info(f"Rolling back to model version {target_version}: {model_uri}")

                old_version = self.model_version

                # Load into a local reference — the live model is only swapped in
                # once the version metadata has been resolved successfully.
                new_model = mlflow.pyfunc.load_model(model_uri)

                # Get version metadata
                target_mv = None
                mv_list = client.search_model_versions(f"name='{self.model_name}'")
                for mv in mv_list:
                    if str(mv.version) == str(target_version):
                        target_mv = mv
                        break

                if target_mv is None:
                    logger.error(
                        f"Rollback aborted: version {target_version} not found in the "
                        f"registry for '{self.model_name}'. Live model left unchanged."
                    )
                    return False

                tags = getattr(target_mv, 'tags', {}) or {}
                new_run_id = target_mv.run_id
                new_model_type = tags.get("model_type", "XGBoost")

                # Fetch metrics (non-fatal if unavailable)
                new_metrics = self.model_metrics
                if new_run_id:
                    try:
                        run = client.get_run(new_run_id)
                        new_metrics = run.data.metrics
                    except Exception:
                        pass

                # Persist first: if the alias cannot move, fail loudly instead of
                # serving a version that the next restart would silently undo.
                client.set_registered_model_alias(self.model_name, "champion", target_version)

                # Metadata resolved — swap the live model and its metadata together
                self.model = new_model
                self.model_version = target_mv.version
                self.run_id = new_run_id
                self.model_stage = f"Rollback (from v{old_version})"
                self.model_type = new_model_type
                self.model_metrics = new_metrics
                self.last_reload_time = datetime.now(timezone.utc).isoformat()

                # Record version change
                self._record_version_change(is_rollback=True, rollback_from=old_version)

                logger.info(
                    f"Rollback successful: v{old_version} → v{target_version} "
                    f"(type={self.model_type})"
                )
                return True

            except Exception as e:
                logger.error(f"Rollback to version {target_version} failed: {e}")
                return False

    def predict(self, features: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        # Snapshot the model reference instead of holding the load lock across
        # inference — swaps replace the reference atomically, so the request keeps
        # using a consistent model without blocking (or being blocked by) a reload.
        model = self.model
        if model is None:
            raise RuntimeError("Model is not loaded")

        # Predict labels
        predictions = model.predict(features)

        # Predict probabilities if supported
        probabilities = None
        try:
            if hasattr(model, "_model_impl") and hasattr(model._model_impl, "predict_proba"):
                probabilities = model._model_impl.predict_proba(features)
            elif hasattr(model, "predict_proba"):
                probabilities = model.predict_proba(features)
        except Exception as e:
            logger.debug(f"predict_proba not available: {e}")

        if probabilities is None:
            probabilities = np.array([[1.0 - float(p), float(p)] for p in predictions])

        return predictions, probabilities

    def _prepare_features(self, df: pd.DataFrame, model: Any = None,
                          update_state: bool = False, cached: bool = False,
                          offline: bool = False) -> pd.DataFrame:
        """Preprocesses input dataframe to calculate engineered features and drop non-numeric columns like cell_id/gnb_id.

        update_state: append these rows to each cell's window history (real inference only).
        cached:       reuse the window values already computed for each cell's latest committed row.
        """
        # Use the caller's model snapshot so feature selection matches the model
        # that will actually run the prediction, even if a reload lands mid-request.
        if model is None:
            model = self.model
        df = df.copy()

        # Window features (roll5/std5/lag1) from the real per-cell history, with
        # the same math as training — replaces the old "current value" stand-ins.
        # offline=True: a historical table (CSV upload) — own sorted history,
        # never mixed with the live per-cell buffer.
        if offline:
            df = offline_transform(df)
        else:
            df = online_feature_store.transform(df, commit=update_state, cached=cached)

        # Calculate engineered features if raw KPIs exist
        if 'dl_throughput_mbps' in df.columns and 'ul_throughput_mbps' in df.columns:
            df['dl_ul_ratio'] = df['dl_throughput_mbps'] / (df['ul_throughput_mbps'] + 0.1)
        if 'kpi_rrc_sr' in df.columns and 'kpi_erab_sr' in df.columns:
            df['rrc_erab_interaction'] = (df['kpi_rrc_sr'].fillna(99.9) * df['kpi_erab_sr'].fillna(99.9)) / 100.0
        if 'kpi_dcr' in df.columns and 'cell_availability' in df.columns and 'kpi_rrc_sr' in df.columns:
            df['network_stress_index'] = (df['kpi_dcr'].fillna(0) * 50.0) + (100.0 - df['cell_availability'].fillna(100.0)) + (100.0 - df['kpi_rrc_sr'].fillna(99.9))

        # Temporal features — from the measurement's own timestamp when the
        # caller sends one (as training does), else from the arrival time.
        ts = None
        if 'timestamp' in df.columns:
            ts = pd.to_datetime(df['timestamp'], errors='coerce', utc=True)
        now = datetime.now(timezone.utc)
        if ts is not None and ts.notna().any():
            ts = ts.fillna(pd.Timestamp(now))
            hours = ts.dt.hour + ts.dt.minute / 60.0
        else:
            hours = now.hour + now.minute / 60.0
        if 'source_hour' in df.columns:  # replayed data: hour of the original measurement
            hours = pd.to_numeric(df['source_hour'], errors='coerce').fillna(
                pd.Series(hours, index=df.index))
        if 'hour_sin' not in df.columns:
            df['hour_sin'] = np.sin(2 * np.pi * hours / 24.0)
        if 'hour_cos' not in df.columns:
            df['hour_cos'] = np.cos(2 * np.pi * hours / 24.0)

        # Defaults for optional KPIs that older clients may not send
        defaults = {
            'kpi_hosr_inter_freq': 100.0,
            'kpi_hosr_inter_rat': 100.0,
            'csfb_sr': 100.0
        }
        for col, default_val in defaults.items():
            if col not in df.columns:
                df[col] = default_val

        # Expected feature columns
        feature_columns = [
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

        try:
            if hasattr(model, "feature_names_in_"):
                cols_to_use = list(model.feature_names_in_)
            elif hasattr(model, "_model_impl") and hasattr(model._model_impl, "feature_names_in_"):
                cols_to_use = list(model._model_impl.feature_names_in_)
            else:
                cols_to_use = [c for c in feature_columns if c in df.columns]
        except Exception:
            cols_to_use = [c for c in feature_columns if c in df.columns]

        if not cols_to_use:
            # Fallback: drop object/string columns explicitly
            non_numeric = df.select_dtypes(include=['object', 'string', 'datetime']).columns
            X = df.drop(columns=non_numeric, errors='ignore').astype(float)
            return X

        for col in cols_to_use:
            if col not in df.columns:
                df[col] = 0.0

        X = df[cols_to_use].astype(float)
        return X

    def predict_df(self, df: pd.DataFrame, update_state: bool = False) -> Tuple[np.ndarray, np.ndarray]:
        predictions, probabilities, _ = self.predict_df_with_features(df, update_state=update_state)
        return predictions, probabilities

    def predict_df_with_features(self, df: pd.DataFrame, update_state: bool = False) -> Tuple[np.ndarray, np.ndarray, pd.DataFrame]:
        """Predicts and also returns the exact feature matrix used (for SHAP)."""
        # See predict(): snapshot the model reference rather than holding the
        # load lock across CPU-bound inference.
        model = self.model
        if model is None:
            raise RuntimeError("Model is not loaded")

        X = self._prepare_features(df, model, update_state=update_state)
        predictions = model.predict(X)
        probabilities = None
        try:
            if hasattr(model, "_model_impl") and hasattr(model._model_impl, "predict_proba"):
                probabilities = model._model_impl.predict_proba(X)
            elif hasattr(model, "predict_proba"):
                probabilities = model.predict_proba(X)
        except Exception:
            pass

        if probabilities is None:
            probabilities = np.array([[1.0 - float(p), float(p)] for p in predictions])

        return predictions, probabilities, X

    def get_prepared_features(self, df: pd.DataFrame, cached: bool = False) -> pd.DataFrame:
        """Public accessor for prepared feature matrix (used by SHAP explainer)."""
        return self._prepare_features(df, cached=cached)

    def get_raw_model(self) -> Any:
        """Get the underlying model (unwrapped from MLflow pyfunc) for SHAP."""
        if self.model is None:
            return None
        if hasattr(self.model, '_model_impl'):
            return self.model._model_impl
        return self.model

    def get_info(self) -> dict:
        with self._lock:
            version = self.model_version or ("v1.0.0-heuristic" if not self.is_loaded else "v1.0.0")
            run_id = self.run_id or ("run-oran-fallback" if not self.is_loaded else "N/A")
            stage = self.model_stage or ("Production (Rule-Based)" if not self.is_loaded else "Production")
            return {
                "model_name": self.model_name,
                "model_version": version,
                "model_type": self.model_type or ("Rule-Based" if not self.is_loaded else "XGBoost"),
                "run_id": run_id,
                "stage": stage,
                "last_reload_time": self.last_reload_time or datetime.now(timezone.utc).isoformat(),
                "metrics": self.model_metrics,
                "is_loaded": self.is_loaded
            }

    # ------------------------------------------------------------------
    # Version History & Retraining History
    # ------------------------------------------------------------------

    def _record_version_change(self, is_rollback: bool = False, rollback_from: str = None):
        """Record a version change in the history."""
        entry = {
            "version": self.model_version,
            "model_type": self.model_type,
            "run_id": self.run_id,
            "stage": self.model_stage,
            "loaded_at": self.last_reload_time,
            "metrics": dict(self.model_metrics) if self.model_metrics else {},
            "is_rollback": is_rollback,
            "rollback_from": rollback_from,
        }
        self._version_history.append(entry)
        if len(self._version_history) > self._max_history:
            self._version_history = self._version_history[-self._max_history:]

    def get_version_history(self) -> List[Dict[str, Any]]:
        """Return the version history (most recent first)."""
        return list(reversed(self._version_history))

    def get_all_registered_versions(self) -> List[Dict[str, Any]]:
        """Query MLflow for all registered model versions."""
        try:
            client = mlflow.MlflowClient()
            versions = client.search_model_versions(f"name='{self.model_name}'")
            # MLflow's search_model_versions() omits aliases in 2.19; read the
            # authoritative alias -> version map from the registered model.
            version_aliases: Dict[str, List[str]] = {}
            try:
                reg = client.get_registered_model(self.model_name)
                for alias, ver in (getattr(reg, "aliases", None) or {}).items():
                    version_aliases.setdefault(str(ver), []).append(str(alias))
            except Exception:
                pass
            result = []
            for v in sorted(versions, key=lambda x: int(x.version), reverse=True):
                # Fetch run metrics
                metrics = {}
                try:
                    run = client.get_run(v.run_id)
                    metrics = run.data.metrics
                except Exception:
                    pass

                tags = getattr(v, 'tags', {}) or {}
                aliases = sorted(set(list(v.aliases or []) + version_aliases.get(str(v.version), [])))
                result.append({
                    "version": v.version,
                    "run_id": v.run_id,
                    "stage": v.current_stage or "None",
                    "model_type": tags.get("model_type", "XGBoost"),
                    "retrain_reason": tags.get("retrain_reason", "unknown"),
                    "created_at": v.creation_timestamp,
                    "is_current": v.version == self.model_version,
                    "aliases": aliases,
                    "metrics": {
                        "accuracy": metrics.get("accuracy") or metrics.get("best_accuracy"),
                        "f1_score": metrics.get("f1_score") or metrics.get("best_f1_score"),
                        "precision": metrics.get("precision") or metrics.get("best_precision"),
                        "recall": metrics.get("recall") or metrics.get("best_recall"),
                    },
                })
            return result
        except Exception as e:
            logger.error(f"Failed to query MLflow model versions: {e}")
            return []

    def sync_retraining_data(self, retraining_history: List[Dict], engine_stats: Dict):
        """Sync retraining history and engine stats from MLOps pipeline."""
        self._retraining_history = retraining_history or []
        self._engine_stats = engine_stats or {}

    def get_retraining_history(self) -> List[Dict[str, Any]]:
        """Return the retraining history."""
        return self._retraining_history

    def get_engine_stats(self) -> Dict[str, Any]:
        """Return decision engine stats."""
        return self._engine_stats

    def set_drift_status(self, drift_status: Dict[str, Any]):
        """Update drift status from external source."""
        self._drift_status = drift_status

    def get_drift_status(self) -> Dict[str, Any]:
        """Return current drift status."""
        return self._drift_status

    @property
    def is_loaded(self) -> bool:
        return self.model is not None
