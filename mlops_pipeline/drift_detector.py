import logging
import pandas as pd
from typing import Dict, Any, Optional

from utils.influx_loader import InfluxLoader
from utils.feature_engineering import engineer_features

logger = logging.getLogger(__name__)


class DriftDetector:
    """
    Detects statistical data drift between a reference dataset and an
    incoming current dataset using the Evidently library.

    Usage:
        detector = DriftDetector()
        detector.load_reference_from_influx(minutes=120)
        result = detector.check_drift(current_df)
    """

    # KPIs most sensitive to network degradation — used for drift monitoring
    FEATURES_TO_MONITOR = [
        'prb_util_dl',
        'cqi_avg',
        'rsrp_avg',
        'sinr_avg',
        'dl_throughput_mbps',
        'latency_ms',
        'connected_ues',
    ]

    # Proportion of drifted features that triggers retraining
    DRIFT_THRESHOLD = 0.3

    def __init__(self):
        self.reference_data: Optional[pd.DataFrame] = None

    # ------------------------------------------------------------------
    # Reference data management
    # ------------------------------------------------------------------

    def set_reference(self, df: pd.DataFrame) -> None:
        """Set the reference dataset (apply feature engineering if needed)."""
        try:
            if df is None or df.empty:
                logger.warning("set_reference received an empty DataFrame — skipping.")
                return

            # Apply feature engineering if the engineered columns are absent
            if 'prb_util_dl_roll5' not in df.columns:
                df = engineer_features(df)

            valid_features = [f for f in self.FEATURES_TO_MONITOR if f in df.columns]
            if not valid_features:
                logger.warning(
                    "Reference DataFrame is missing all monitored features. "
                    f"Expected columns: {self.FEATURES_TO_MONITOR}"
                )
                self.reference_data = None
                return

            self.reference_data = df[valid_features].dropna().copy()
            logger.info(
                f"Reference data set: {len(self.reference_data)} rows, "
                f"features: {valid_features}"
            )
        except Exception as e:
            logger.error(f"Error setting reference data: {e}", exc_info=True)
            self.reference_data = None

    def load_reference_from_influx(self, minutes: int = 120) -> None:
        """Load reference data from InfluxDB and store it."""
        logger.info(f"Loading reference data from InfluxDB (last {minutes} min)...")
        try:
            with InfluxLoader() as loader:
                df = loader.load_recent(minutes=minutes)
        except Exception as e:
            logger.error(f"Failed to query InfluxDB for reference data: {e}")
            return

        if df is None or df.empty:
            logger.warning("InfluxDB returned no data for reference window.")
            return

        self.set_reference(df)

    # ------------------------------------------------------------------
    # Drift detection
    # ------------------------------------------------------------------

    def check_drift(self, current_df: pd.DataFrame) -> Dict[str, Any]:
        """
        Computes data drift between reference and current data.

        Returns a dict with keys:
          - drift_detected (bool)
          - n_drifted_features (int)
          - total_features (int)
          - drift_share (float, 0–1)
          - details (dict feature → drift_score)
          - error (str, only present on failure)
        """
        # --- Guard clauses ---
        if self.reference_data is None or self.reference_data.empty:
            msg = "No reference data available. Call load_reference_from_influx() first."
            logger.error(msg)
            return {"drift_detected": False, "error": msg}

        if current_df is None or current_df.empty:
            msg = "Current DataFrame is empty — cannot check drift."
            logger.error(msg)
            return {"drift_detected": False, "error": msg}

        try:
            # Apply feature engineering if needed
            if 'prb_util_dl_roll5' not in current_df.columns:
                current_df = engineer_features(current_df)

            # Only keep features present in both DataFrames
            common_features = [
                f for f in self.FEATURES_TO_MONITOR
                if f in current_df.columns and f in self.reference_data.columns
            ]

            if not common_features:
                msg = (
                    "No common monitoring features found between reference and current data. "
                    f"Reference cols: {list(self.reference_data.columns)} | "
                    f"Current cols: {list(current_df.columns)}"
                )
                logger.warning(msg)
                return {"drift_detected": False, "error": msg}

            ref_subset = self.reference_data[common_features].dropna()
            cur_subset = current_df[common_features].dropna()

            # Minimum size for meaningful drift detection
            if len(ref_subset) < 10 or len(cur_subset) < 10:
                msg = (
                    f"Not enough rows for drift check: "
                    f"reference={len(ref_subset)}, current={len(cur_subset)} (need ≥ 10 each)."
                )
                logger.warning(msg)
                return {"drift_detected": False, "error": msg}

            # --- Run Evidently drift report ---
            try:
                from evidently.report import Report
                from evidently.metric_preset import DataDriftPreset
            except ImportError as ie:
                logger.error(f"Evidently is not installed: {ie}")
                return {"drift_detected": False, "error": str(ie)}

            report = Report(metrics=[DataDriftPreset()])
            report.run(reference_data=ref_subset, current_data=cur_subset)
            report_dict = report.as_dict()

            # --- Parse Evidently output (handles v0.4.x and v0.5.x structures) ---
            try:
                drift_result = report_dict['metrics'][0]['result']

                n_drifted = drift_result.get(
                    'number_of_drifted_columns',
                    drift_result.get('n_drifted_features', 0)
                )
                total = drift_result.get(
                    'number_of_columns',
                    drift_result.get('n_features', len(common_features))
                )
                drift_share = drift_result.get(
                    'share_of_drifted_columns',
                    drift_result.get('share_drifted_features', n_drifted / max(total, 1))
                )

                # Per-feature drift scores
                # (DataDriftPreset puts them in its second metric, the drift table)
                drift_by_col = next(
                    (m['result']['drift_by_columns'] for m in report_dict['metrics']
                     if m.get('result', {}).get('drift_by_columns')),
                    drift_result.get('features', {})
                )
                details = {}
                for feat, info in drift_by_col.items():
                    if isinstance(info, dict):
                        score = info.get('drift_score', info.get('stattest_threshold', 0.0))
                    else:
                        score = float(info)
                    details[feat] = round(float(score), 4)

            except (KeyError, IndexError, TypeError) as parse_err:
                logger.warning(
                    f"Could not parse Evidently report structure: {parse_err}. "
                    "Falling back to statistical drift check."
                )
                return self._statistical_fallback(ref_subset, cur_subset, common_features)

            drift_detected = drift_share > self.DRIFT_THRESHOLD

            logger.info(
                f"Drift check complete: {n_drifted}/{total} features drifted "
                f"(share={drift_share:.2%}, threshold={self.DRIFT_THRESHOLD:.0%}) → "
                f"{'⚠ DRIFT' if drift_detected else '✔ OK'}"
            )

            return {
                "drift_detected": drift_detected,
                "n_drifted_features": n_drifted,
                "total_features": total,
                "drift_share": round(drift_share, 4),
                "details": details,
            }

        except Exception as e:
            logger.error(f"Unexpected error during drift check: {e}", exc_info=True)
            return {"drift_detected": False, "error": str(e)}

    # ------------------------------------------------------------------
    # Statistical fallback (KS test) when Evidently parsing fails
    # ------------------------------------------------------------------

    def _statistical_fallback(
        self,
        ref: pd.DataFrame,
        cur: pd.DataFrame,
        features: list,
    ) -> Dict[str, Any]:
        """
        Simple Kolmogorov-Smirnov drift test as a fallback when the
        Evidently report structure cannot be parsed.
        """
        from scipy.stats import ks_2samp

        logger.info("Running KS-test fallback drift detection...")
        details = {}
        n_drifted = 0
        ks_threshold = 0.05  # p-value threshold

        for feat in features:
            try:
                stat, pval = ks_2samp(ref[feat].dropna(), cur[feat].dropna())
                drifted = pval < ks_threshold
                details[feat] = round(float(stat), 4)
                if drifted:
                    n_drifted += 1
            except Exception:
                pass

        total = len(features)
        drift_share = n_drifted / max(total, 1)
        drift_detected = drift_share > self.DRIFT_THRESHOLD

        logger.info(
            f"KS fallback — {n_drifted}/{total} features drifted "
            f"(share={drift_share:.2%}) → {'⚠ DRIFT' if drift_detected else '✔ OK'}"
        )

        return {
            "drift_detected": drift_detected,
            "n_drifted_features": n_drifted,
            "total_features": total,
            "drift_share": round(drift_share, 4),
            "details": details,
            "method": "ks_fallback",
        }
