"""
SHAP Root Cause Analyzer
=========================
Explains model predictions by decomposing them into per-feature
contributions using SHAP (SHapley Additive exPlanations).

When an anomaly is detected, SHAP tells us *why* — e.g.:
  PRB Utilization → 75%
  SINR            → 12%
  Connected UEs   → 10%
  Latency         → 3%
"""

import logging
import threading
import warnings
import numpy as np
import pandas as pd
from typing import Optional, Dict, Any

logger = logging.getLogger(__name__)

# Feature name → human-readable label for the dashboard
FEATURE_LABELS = {
    'prb_util_dl': 'PRB Usage (DL)',
    'prb_util_ul': 'PRB Usage (UL)',
    'cqi_avg': 'Signal Quality (CQI)',
    'rsrp_avg': 'Signal Strength (RSRP)',
    'rsrq_avg': 'Signal Quality (RSRQ)',
    'sinr_avg': 'Interference Ratio (SINR)',
    'connected_ues': 'Connected Users',
    'dl_throughput_mbps': 'Download Speed',
    'ul_throughput_mbps': 'Upload Speed',
    'latency_ms': 'Latency',
    'packet_loss_rate': 'Packet Loss',
    'handover_success_rate': 'Handover Success',
    'kpi_rrc_sr': 'RRC Setup Success',
    'kpi_dcr': 'Call Drop Rate',
    'kpi_erab_sr': 'E-RAB Setup Success',
    'cell_availability': 'Cell Availability',
    'csfb_sr': 'CSFB Success Rate',
    'kpi_hosr_inter_freq': 'Inter-Freq Handover',
    'kpi_hosr_inter_rat': 'Inter-RAT Handover',
    'dl_ul_ratio': 'DL/UL Ratio',
    'rrc_erab_interaction': 'RRC×E-RAB Score',
    'network_stress_index': 'Network Stress Index',
    'hour_sin': 'Time of Day (sin)',
    'hour_cos': 'Time of Day (cos)',
}

# Attribute chain that MLflow wraps a trained estimator in, outermost first.
# Probed with getattr() instead of isinstance() on purpose: PyFuncModel's
# flavor wrappers (_SklearnModelWrapper and friends) are private classes whose
# names and module paths move between MLflow releases, so importing them would
# make this code version-locked. Attribute names have been far more stable.
_WRAPPER_ATTRS = (
    '_model_impl',    # mlflow.pyfunc.PyFuncModel  → flavor-specific wrapper
    'sklearn_model',  # mlflow.sklearn._SklearnModelWrapper → native estimator
    'python_model',   # some MLflow versions nest a PythonModel in between
)

# Peeling is bounded — the chain above is 3 deep in the worst case observed, so
# 8 leaves room for a Pipeline plus future layers without ever looping forever.
_MAX_UNWRAP_DEPTH = 8


def _class_path(obj: Any) -> str:
    """Fully qualified class name of obj, for log lines (e.g. xgboost.sklearn.XGBClassifier)."""
    cls = type(obj)
    return f"{cls.__module__}.{cls.__qualname__}"


def _safe_getattr(obj: Any, attr: str) -> Any:
    """
    getattr() with a None default that also survives a raising property.
    Some MLflow wrappers expose lazily-loading attributes; a layer that blows
    up while being probed should count as absent, not abort the whole unwrap.
    """
    try:
        return getattr(obj, attr, None)
    except Exception:
        return None


def _unwrap_native_model(model: Any) -> Any:
    """
    Peels MLflow/sklearn wrappers off `model` until the native estimator shows.

    shap.TreeExplainer only accepts a native tree model (XGBoost, LightGBM,
    CatBoost, or an sklearn tree ensemble). Nothing loaded through MLflow
    arrives in that form:

      * mlflow.pyfunc.load_model() hands back a PyFuncModel that keeps the
        flavor wrapper in ._model_impl;
      * the sklearn flavor's wrapper holds the real estimator in
        .sklearn_model — this is the layer that produced
        "Model type not yet supported by TreeExplainer: _SklearnModelWrapper";
      * some MLflow versions insert a .python_model between the two;
      * a sklearn Pipeline hides the estimator in its final step, so the
        scaler/encoder steps have to be stepped over as well.

    The loop is bounded and tracks object identity because a wrapper with a
    forwarding __getattr__ can hand back itself — or a cycle — indefinitely.
    Returns the innermost object found, which may still be a wrapper if the
    layers are unfamiliar; the caller treats a TreeExplainer rejection as a
    non-fatal failure.
    """
    current = model
    seen = {id(current)}

    for _ in range(_MAX_UNWRAP_DEPTH):
        nxt = None

        for attr in _WRAPPER_ATTRS:
            candidate = _safe_getattr(current, attr)
            if candidate is not None and candidate is not current:
                nxt = candidate
                break

        if nxt is None:
            # sklearn Pipeline: the estimator is the last step. _final_estimator
            # is the documented shortcut; .steps is the portable fallback.
            steps = _safe_getattr(current, 'steps')
            if steps:
                candidate = _safe_getattr(current, '_final_estimator')
                if candidate is None:
                    try:
                        candidate = steps[-1][1]
                    except Exception:
                        candidate = None
                if candidate is not None and candidate is not current:
                    nxt = candidate

        if nxt is None or id(nxt) in seen:
            break

        current = nxt
        seen.add(id(current))

    return current


class SHAPExplainer:
    """
    Wraps a tree-based model (XGBoost, LightGBM, CatBoost) and provides
    per-feature contribution explanations via SHAP TreeExplainer.
    """

    def __init__(self):
        self._explainer = None
        self._model = None
        self._model_version = None
        # Guards the explainer/model/version triple so readers never observe a
        # half-swapped state while update_model() installs a new explainer.
        self._lock = threading.Lock()

    def update_model(self, model: Any, model_version: str = "") -> bool:
        """
        (Re)initialize the SHAP explainer for a new model.
        Only recreates the explainer if the model version changed.
        """
        if model is None:
            logger.warning("SHAPExplainer.update_model: model is None")
            return False

        with self._lock:
            if self._model_version == model_version and self._explainer is not None:
                return True  # Already up to date

        # Bound outside the try so the failure log can always name the object
        # SHAP actually choked on, even if unwrapping itself is what failed.
        raw_model = model
        try:
            import shap
            # After the import, which resets the filters; the message repeats on every prediction.
            warnings.filterwarnings("ignore", message="LightGBM binary classifier with TreeExplainer")

            # TreeExplainer needs the native estimator; anything still wearing
            # its MLflow wrapper is rejected outright with InvalidModelError.
            raw_model = _unwrap_native_model(model)

            # Build the new explainer *before* touching shared state, then swap
            # the whole triple under the lock so /predict never sees a mismatch.
            new_explainer = shap.TreeExplainer(raw_model)

            with self._lock:
                self._explainer = new_explainer
                self._model = model
                self._model_version = model_version
            logger.info(
                f"SHAP explainer initialized for model version={model_version} "
                f"(unwrapped {_class_path(model)} → {_class_path(raw_model)})"
            )
            return True
        except ImportError:
            logger.error("shap package is not installed. Run: pip install shap")
            return False
        except Exception as e:
            # The previous explainer is left in place — a failed rebuild must not
            # take the working one down with it. Predictions keep being served,
            # just without explanations.
            logger.error(
                f"Failed to create SHAP explainer for {_class_path(raw_model)} "
                f"(unwrapped from {_class_path(model)}): {e}",
                exc_info=True,
            )
            return False

    def explain(
        self,
        X: pd.DataFrame,
        top_k: int = 6,
    ) -> Optional[Dict[str, Any]]:
        """
        Explain a single prediction using SHAP values.

        Args:
            X: DataFrame with a single row (the input features).
            top_k: Number of top contributing features to return.

        Returns:
            Dict with:
              - 'contributions': list of {feature, label, value, percentage}
              - 'base_value': the base prediction value
              - 'prediction_value': the model output for this input
            or None on failure.
        """
        # Take a consistent snapshot under the lock, then compute outside it so
        # concurrent explanations are not serialized behind each other.
        with self._lock:
            explainer = self._explainer

        if explainer is None:
            logger.warning("SHAP explainer not initialized. Call update_model() first.")
            return None

        try:
            shap_values = explainer.shap_values(X)

            # Handle binary classification: take positive class SHAP values
            if isinstance(shap_values, list) and len(shap_values) == 2:
                shap_vals = shap_values[1][0]  # Positive class, first row
            elif isinstance(shap_values, np.ndarray):
                if shap_values.ndim == 3:
                    shap_vals = shap_values[0, :, 1]  # (samples, features, classes)
                elif shap_values.ndim == 2:
                    shap_vals = shap_values[0]  # (samples, features)
                else:
                    shap_vals = shap_values
            else:
                shap_vals = np.array(shap_values).flatten()

            feature_names = list(X.columns)

            # Calculate absolute contributions and percentages
            abs_vals = np.abs(shap_vals)
            total = abs_vals.sum()
            if total == 0:
                total = 1.0  # Avoid division by zero

            # Sort by absolute contribution (descending)
            sorted_indices = np.argsort(abs_vals)[::-1]

            contributions = []
            for idx in sorted_indices[:top_k]:
                feat = feature_names[idx]
                contributions.append({
                    'feature': feat,
                    'label': FEATURE_LABELS.get(feat, feat),
                    'shap_value': round(float(shap_vals[idx]), 4),
                    'percentage': round(float(abs_vals[idx] / total) * 100, 1),
                    'direction': 'increases_risk' if shap_vals[idx] > 0 else 'decreases_risk',
                })

            # Base value
            base_value = 0.0
            if hasattr(explainer, 'expected_value'):
                ev = explainer.expected_value
                if isinstance(ev, (list, np.ndarray)):
                    base_value = float(ev[1]) if len(ev) > 1 else float(ev[0])
                else:
                    base_value = float(ev)

            return {
                'contributions': contributions,
                'base_value': round(base_value, 4),
                'total_features_analyzed': len(feature_names),
            }

        except Exception as e:
            logger.error(f"SHAP explanation failed: {e}", exc_info=True)
            return None

    @property
    def is_ready(self) -> bool:
        """Whether the explainer is initialized and ready."""
        with self._lock:
            return self._explainer is not None
