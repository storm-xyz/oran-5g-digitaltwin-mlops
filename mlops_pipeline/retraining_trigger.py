"""
Adaptive Retraining Trigger
=============================
Monitors model health using the Adaptive Decision Engine and triggers
retraining only when conditions warrant it (accuracy drop, data drift,
or prediction error rate exceeding thresholds).

Replaces the previous fixed-schedule approach with intelligent,
condition-based retraining.
"""

import os
import time
import signal
import sys
import logging
import threading
import requests
import mlflow
from datetime import datetime, timezone

from train import train_model
from drift_detector import DriftDetector
from decision_engine import AdaptiveDecisionEngine, RetrainingEvent
from notifier import notify_event
from utils.influx_loader import InfluxLoader

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# Global flag for graceful shutdown
running = True

# ---------------------------------------------------------------------
# Container heartbeat
# The compose healthcheck for this service only looks at the mtime of this
# file and calls the container unhealthy once it is older than 120s. This
# process spends nearly all of its time waiting (DRIFT_CHECK_INTERVAL_SEC is
# 300s by default), so every long wait has to keep refreshing the file —
# otherwise a perfectly healthy service would flap to unhealthy once per
# evaluation cycle. /tmp is used because the container runs unprivileged.
# ---------------------------------------------------------------------
HEARTBEAT_FILE = os.getenv("HEARTBEAT_FILE", "/tmp/mlops_heartbeat")

# Slice length for long waits. It has to be far below the healthcheck's 120s
# staleness threshold, and below Docker's 10s default stop grace period so a
# SIGTERM arriving mid-slice is acted on before SIGKILL lands.
SLEEP_SLICE_SEC = 5

# ---------------------------------------------------------------------
# Retraining guard
# A training run is long; this makes sure two of them can never overlap
# and that successful runs are spaced out. The AdaptiveDecisionEngine
# cooldown is the primary throttle — this is the backstop that also covers
# any caller that bypasses the engine.
# ---------------------------------------------------------------------
_retraining_lock = threading.Lock()
_last_retraining_success_ts = 0.0
MIN_RETRAINING_INTERVAL_SEC = int(os.getenv("MIN_RETRAINING_INTERVAL_SEC", "600"))

# Returned when the guard refused to start a run (distinct from a failed run,
# which returns None and should be recorded as a failure event).
SKIPPED = object()


def _train_with_guard(data_minutes: int, retrain_reason: str, enforce_interval: bool = True):
    """
    Runs train_model() behind a non-blocking lock plus a minimum-interval
    throttle.

    Returns:
        the train_model() result dict on success, None on training failure,
        or SKIPPED when the guard declined to start the run.
    """
    global _last_retraining_success_ts

    if not _retraining_lock.acquire(blocking=False):
        logger.warning("Retraining already in progress — skipping this trigger.")
        return SKIPPED

    try:
        # Only successful runs advance the clock, so a failed attempt can be
        # retried immediately instead of being locked out for the interval.
        if enforce_interval and _last_retraining_success_ts:
            elapsed = time.time() - _last_retraining_success_ts
            if elapsed < MIN_RETRAINING_INTERVAL_SEC:
                logger.info(
                    f"Retraining throttled — only {elapsed:.0f}s since the last successful "
                    f"run (minimum {MIN_RETRAINING_INTERVAL_SEC}s)."
                )
                return SKIPPED

        result = train_model(data_minutes=data_minutes, retrain_reason=retrain_reason)
        if result:
            _last_retraining_success_ts = time.time()
        return result
    finally:
        _retraining_lock.release()


def signal_handler(sig, frame):
    global running
    logger.info("Shutdown signal received. Exiting gracefully...")
    running = False


def _touch_heartbeat() -> None:
    """
    Refreshes the heartbeat file the container healthcheck watches.

    Deliberately best-effort: liveness reporting must never be able to take
    down the monitoring loop, so a failed write is logged at debug level and
    swallowed. Worst case the container is reported unhealthy, which is the
    honest outcome if this process cannot even write to /tmp.
    """
    try:
        with open(HEARTBEAT_FILE, "w") as f:
            f.write(str(time.time()))
    except Exception as e:
        logger.debug(f"Could not update heartbeat file {HEARTBEAT_FILE}: {e}")


def _interruptible_sleep(total_sec: float) -> None:
    """
    Sleeps for total_sec in short slices instead of one long block, for two
    reasons:

      1. Heartbeat freshness — the healthcheck marks the container unhealthy
         once the heartbeat file is older than 120s, while the inter-cycle
         wait here is DRIFT_CHECK_INTERVAL_SEC (300s by default). Refreshing
         on every slice keeps an idle-but-healthy service reporting healthy.
      2. Prompt shutdown — signal_handler() only flips the `running` flag, so
         a single time.sleep(300) would keep the process alive for up to five
         minutes after SIGTERM and let Docker escalate to SIGKILL. Re-checking
         `running` each slice makes the wait return promptly instead.
    """
    deadline = time.time() + total_sec

    while running:
        _touch_heartbeat()
        remaining = deadline - time.time()
        if remaining <= 0:
            break
        time.sleep(min(SLEEP_SLICE_SEC, remaining))


_last_5g_drift_alert_ts = 0.0
_last_5g_error_alert_ts = 0.0
FIVE_G_DRIFT_ALERT_COOLDOWN_SEC = int(os.getenv("FIVE_G_DRIFT_ALERT_COOLDOWN_SEC", "3600"))
FIVE_G_ERROR_ALERT_COOLDOWN_SEC = int(os.getenv("FIVE_G_ERROR_ALERT_COOLDOWN_SEC", "3600"))


def _check_5g_flow_drift(fastapi_url: str) -> None:
    """Runs automated PSI/KS drift + live error_trigger monitoring on the 5G Kafka flow stream."""
    global _last_5g_drift_alert_ts, _last_5g_error_alert_ts
    api_key = os.getenv("API_KEY", "")
    headers = {"X-API-Key": api_key} if api_key else {}
    try:
        r = requests.post(
            f"{fastapi_url}/api/5g/mlops/auto-drift-check?limit=200",
            headers=headers,
            timeout=15,
        )
        if r.status_code != 200:
            logger.debug("5G auto-drift-check returned HTTP %s", r.status_code)
            return
        data = r.json()
        if data.get("status") == "insufficient_data":
            logger.info(
                "5G Flow [Drift]: waiting for >=%s streamed flows with features (%s available).",
                data.get("required"),
                data.get("available_with_features"),
            )
        else:
            share = float(data.get("drift_share", 0.0))
            logger.info(
                "5G Flow [Drift]: %.2f%% (%s/%s features, detected=%s)",
                share * 100.0,
                data.get("drifted_features"),
                data.get("total_features"),
                data.get("drift_detected"),
            )
            if data.get("drift_detected") and (time.time() - _last_5g_drift_alert_ts >= FIVE_G_DRIFT_ALERT_COOLDOWN_SEC):
                _last_5g_drift_alert_ts = time.time()
                notify_event(
                    "5G Flow Drift Detected",
                    f"drifted={data.get('drifted_features')}/{data.get('total_features')} ({share:.1%}) — review /api/5g/mlops/status.",
                    severity="warning",
                )
    except Exception as e:
        logger.debug("5G auto-drift-check skipped (%s)", e)

    # Automated error_trigger check (proven 0.8811 Macro F1 on evolving attack waves!)
    try:
        re = requests.post(
            f"{fastapi_url}/api/5g/mlops/error-trigger-check?limit=150&stage_retrain=true",
            headers=headers,
            timeout=15,
        )
        if re.status_code == 200:
            edata = re.json()
            if edata.get("status") == "checked":
                logger.info(
                    "5G Flow [ErrorTrigger]: error_rate=%.2f%% macro_f1=%.4f fpr=%.2f%% fired=%s staged=%s",
                    float(edata.get("error_rate", 0.0)) * 100.0,
                    float(edata.get("macro_f1", 0.0)),
                    float(edata.get("false_alarm_rate", 0.0)) * 100.0,
                    edata.get("error_trigger_fired"),
                    edata.get("retrain_staged"),
                )
                if edata.get("error_trigger_fired") and (time.time() - _last_5g_error_alert_ts >= FIVE_G_ERROR_ALERT_COOLDOWN_SEC):
                    _last_5g_error_alert_ts = time.time()
                    notify_event(
                        "5G Flow Error Trigger Fired",
                        f"error_rate={edata.get('error_rate'):.1%}, macro_f1={edata.get('macro_f1'):.4f}, "
                        f"baseline_f1={edata.get('baseline_macro_f1'):.4f}, retrain_staged={edata.get('retrain_staged')}",
                        severity="warning",
                    )
    except Exception as e:
        logger.debug("5G error-trigger-check skipped (%s)", e)


def wait_for_services(fastapi_url: str, max_wait: int = 180):
    """
    Actively waits for MLflow and FastAPI to become reachable before starting.
    Uses polling instead of a blind sleep so startup is faster when services
    are already up.
    """
    services = {
        "MLflow":  os.getenv("MLFLOW_TRACKING_URI", "http://mlflow:5000") + "/health",
        "FastAPI": fastapi_url + "/health",
    }

    logger.info(f"Waiting for dependent services (max {max_wait}s)...")
    deadline = time.time() + max_wait

    for name, url in services.items():
        while time.time() < deadline:
            try:
                resp = requests.get(url, timeout=3)
                if resp.status_code == 200:
                    logger.info(f"✔  {name} is reachable at {url}")
                    break
            except Exception:
                pass
            logger.info(f"   {name} not ready yet, retrying in 5s...")
            # This wait can span the full max_wait window, which is longer than
            # the healthcheck's staleness threshold — keep the beat alive.
            _touch_heartbeat()
            time.sleep(5)
        else:
            logger.warning(f"⚠  {name} did not become reachable in time — proceeding anyway.")


def _has_champion() -> bool:
    """A restart must not train and promote a new model when one is already in service."""
    try:
        name = os.getenv("MODEL_NAME", "oran_5g_anomaly_detector")
        version = mlflow.MlflowClient().get_model_version_by_alias(name, "champion").version
        logger.info(f"Champion v{version} is already registered - no initial training.")
        return True
    except Exception as e:
        logger.info(f"No champion in the registry yet: {e}")
        return False


def _enough_data_in_influx(min_rows: int = 20, minutes: int = 60) -> bool:
    """Quick check: does InfluxDB have enough rows to attempt training?"""
    try:
        with InfluxLoader() as loader:
            df = loader.load_recent(minutes=minutes)
        return df is not None and len(df) >= min_rows
    except Exception as e:
        logger.warning(f"Could not check InfluxDB data availability: {e}")
        return False


def _api_headers() -> dict:
    """Build auth headers for protected FastAPI endpoints."""
    api_key = os.getenv("API_KEY", "").strip()
    return {"X-API-Key": api_key} if api_key else {}


def _notify_fastapi_reload(fastapi_url: str) -> bool:
    """Notify FastAPI to hot-reload the new model."""
    try:
        reload_url = f"{fastapi_url}/reload"
        logger.info(f"Notifying FastAPI to reload model at {reload_url}...")
        resp = requests.post(reload_url, headers=_api_headers(), timeout=10)
        if resp.status_code == 200:
            logger.info("FastAPI model reload successful.")
            return True
        else:
            logger.warning(
                f"FastAPI returned HTTP {resp.status_code} on /reload — "
                "model may not have reloaded."
            )
            return False
    except requests.exceptions.ConnectionError:
        logger.error(
            "Could not reach FastAPI /reload endpoint. "
            "FastAPI will load the new model on next startup."
        )
        return False
    except Exception as e:
        logger.error(f"Unexpected error notifying FastAPI: {e}")
        return False


def _share_retraining_history(fastapi_url: str, decision_engine: AdaptiveDecisionEngine):
    """Push retraining history to FastAPI for the MLOps dashboard."""
    try:
        history = decision_engine.get_retraining_history()
        stats = decision_engine.get_stats()
        requests.post(
            f"{fastapi_url}/api/mlops/sync",
            json={"retraining_history": history, "engine_stats": stats},
            headers=_api_headers(),
            timeout=5,
        )
    except Exception:
        pass  # Non-critical — dashboard will work without it


def _sync_drift_status(fastapi_url: str, drift_results: dict):
    """Push latest Evidently drift results to FastAPI for the UI dashboard."""
    try:
        payload = {
            **drift_results,
            "last_check": datetime.now(timezone.utc).isoformat(),
        }
        requests.post(
            f"{fastapi_url}/api/drift/sync",
            json=payload,
            headers=_api_headers(),
            timeout=5,
        )
    except Exception:
        pass


def main():
    global running

    # Register signal handlers
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    # First beat before any blocking work, so the healthcheck has a file to
    # look at as soon as the container starts.
    _touch_heartbeat()

    drift_interval_sec = int(os.getenv("DRIFT_CHECK_INTERVAL_SEC", "300"))
    fastapi_url = os.getenv("FASTAPI_URL", "http://fastapi-app:8000")
    mlflow_tracking_uri = os.getenv("MLFLOW_TRACKING_URI", "http://mlflow:5000")
    min_train_rows = int(os.getenv("MIN_TRAIN_ROWS", "200"))
    initial_data_minutes = int(os.getenv("INITIAL_TRAIN_DATA_MINUTES", "1440"))

    mlflow.set_tracking_uri(mlflow_tracking_uri)

    # Initialize Decision Engine
    decision_engine = AdaptiveDecisionEngine()

    # Active readiness wait
    wait_for_services(fastapi_url, max_wait=180)

    # ---------------------------------------------------------------
    # Initial training loop
    # Retry until we have enough live rows in InfluxDB, then train once
    # (combining live telemetry with the multi-cell historical CSV sample).
    # ---------------------------------------------------------------
    initial_train_success = _has_champion()
    if initial_train_success:
        _notify_fastapi_reload(fastapi_url)  # the API may have started before MLflow
        _share_retraining_history(fastapi_url, decision_engine)
    else:
        logger.info("Attempting initial model training...")
    retry_wait = 60

    while running and not initial_train_success:
        if not _enough_data_in_influx(min_rows=min_train_rows, minutes=initial_data_minutes):
            logger.warning(
                f"Not enough data in InfluxDB yet (need ≥ {min_train_rows} rows). "
                f"Retrying in {retry_wait}s..."
            )
            _interruptible_sleep(retry_wait)
            continue

        result = _train_with_guard(data_minutes=initial_data_minutes, retrain_reason="initial_training")
        if result is SKIPPED:
            logger.info("Initial training was declined by the retraining guard — retrying.")
            result = None
        if result:
            run_id = result['run_id']
            logger.info(
                f"Initial training successful — "
                f"Champion: {result['model_type']} | "
                f"F1: {result['f1_score']:.4f} | "
                f"Run ID: {run_id}"
            )
            initial_train_success = True

            # Record the initial training event
            decision_engine.record_retrain(RetrainingEvent(
                timestamp=datetime.now(timezone.utc).isoformat(),
                trigger="initial_training",
                reason="First-time model training on startup",
                run_id=run_id,
                success=True,
                model_type=result['model_type'],
                accuracy=result['accuracy'],
                f1_score=result['f1_score'],
                promoted=bool(result.get('promoted')),
                gate_decision=(result.get('gate') or {}).get('decision'),
                registered_version=result.get('registered_version'),
            ))
            # Reload only when the Champion/Challenger gate moved the alias.
            if result.get('promoted'):
                _notify_fastapi_reload(fastapi_url)
            else:
                logger.warning(f"Initial model not promoted: {result.get('gate', {}).get('reason')}")
            _share_retraining_history(fastapi_url, decision_engine)
        else:
            logger.warning(
                f"Training function returned None (check logs above). "
                f"Retrying in {retry_wait}s..."
            )
            _interruptible_sleep(retry_wait)

    if not running:
        logger.info("Shutdown requested during initial training — exiting.")
        return

    # ---------------------------------------------------------------
    # Setup Drift Detector with reference window
    # ---------------------------------------------------------------
    logger.info("Setting up Drift Detector with reference data (last 120 min)...")
    drift_detector = DriftDetector()
    drift_detector.load_reference_from_influx(minutes=120)

    if drift_detector.reference_data is None or drift_detector.reference_data.empty:
        logger.warning(
            "Reference data is empty — drift detection may be unreliable. "
            "Will retry loading reference before each drift check."
        )
    else:
        try:
            with InfluxLoader() as loader:
                init_cur = loader.load_recent(minutes=30)
            if init_cur is not None and len(init_cur) >= 20:
                init_drift = drift_detector.check_drift(init_cur)
                if "error" not in init_drift:
                    _sync_drift_status(fastapi_url, init_drift)
                    logger.info(
                        f"Initial Drift Check synced: {init_drift.get('n_drifted_features', 0)}/"
                        f"{init_drift.get('total_features', 0)} features"
                    )
        except Exception as e:
            logger.debug(f"Initial drift check skipped: {e}")

    # ---------------------------------------------------------------
    # Main monitoring loop — Adaptive Retraining
    # ---------------------------------------------------------------
    logger.info(
        f"Starting Adaptive MLOps monitoring loop "
        f"(check every {drift_interval_sec}s)..."
    )
    consecutive_failures = 0
    MAX_CONSECUTIVE_FAILURES = 5

    while running:
        try:
            # Sliced sleep: keeps the heartbeat fresh and stays responsive to SIGTERM
            logger.info(f"Sleeping {drift_interval_sec}s until next evaluation cycle...")
            _interruptible_sleep(drift_interval_sec)

            if not running:
                break

            # --- Gather signals for the Decision Engine ---
            logger.info("=== Adaptive Evaluation Cycle ===")
            # Re-sent every cycle: the API keeps this in memory and loses it on restart.
            _share_retraining_history(fastapi_url, decision_engine)
            _touch_heartbeat()

            # Signal 1: Current model accuracy
            accuracy = decision_engine.fetch_model_accuracy(fastapi_url)
            if accuracy is not None:
                logger.info(f"Signal [Accuracy]: {accuracy:.4f}")
            else:
                logger.info("Signal [Accuracy]: unavailable")

            # Signal 2: Data drift
            drift_share = None
            logger.info("Loading current data window (last 30 min) for drift check...")
            with InfluxLoader() as loader:
                current_df = loader.load_recent(minutes=30)

            if current_df is None or len(current_df) < 20:
                logger.info(
                    f"Not enough current data for drift check "
                    f"({len(current_df) if current_df is not None else 0} rows). Skipping drift signal."
                )
            else:
                # Lazy reload reference if missing
                if drift_detector.reference_data is None or drift_detector.reference_data.empty:
                    logger.info("Reference data missing — reloading from InfluxDB...")
                    drift_detector.load_reference_from_influx(minutes=120)

                if drift_detector.reference_data is not None and not drift_detector.reference_data.empty:
                    drift_results = drift_detector.check_drift(current_df)

                    if "error" in drift_results:
                        logger.warning(f"Drift check error: {drift_results['error']}")
                        consecutive_failures += 1
                        if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                            logger.error(
                                f"Drift detector failed {consecutive_failures} times in a row. "
                                "Reloading reference data and resetting counter."
                            )
                            drift_detector.load_reference_from_influx(minutes=120)
                            consecutive_failures = 0
                    else:
                        consecutive_failures = 0
                        drift_share = drift_results.get("drift_share", 0)
                        _sync_drift_status(fastapi_url, drift_results)
                        logger.info(
                            f"Signal [Drift]: {drift_share:.2%} "
                            f"({drift_results.get('n_drifted_features', '?')}/"
                            f"{drift_results.get('total_features', '?')} features)"
                        )

            # Signal 3: Prediction error rate — deliberately NOT sent.
            # The only figure available here is the model's reported accuracy,
            # and `1 - accuracy` can never cross its threshold without the
            # accuracy signal above having fired first. Feeding it in produced
            # a dead branch with a misleading "prediction error rate" reason.
            # Pass a real measured error rate here once live prediction
            # outcomes (predictions vs. observed labels) are available.

            # --- Automated 5G flow drift monitoring (records Prometheus oran_5g_drift_share + alerts) ---
            _check_5g_flow_drift(fastapi_url)

            # --- Decision Engine Evaluation ---
            decision = decision_engine.evaluate(
                accuracy=accuracy,
                drift_share=drift_share,
            )

            logger.info(
                f"Decision: {'⚠ RETRAIN' if decision.should_retrain else '✔ SKIP'} "
                f"| Trigger: {decision.trigger} "
                f"| Reason: {decision.reason}"
            )

            # --- Execute retraining if decided ---
            if decision.should_retrain:
                logger.warning(f"⚠  ADAPTIVE RETRAINING triggered — {decision.reason}")

                result = _train_with_guard(
                    data_minutes=120,
                    retrain_reason=f"{decision.trigger}: {decision.reason}",
                )

                if result is SKIPPED:
                    logger.info(
                        "Retraining guard declined the run — not recorded as a retraining event."
                    )
                elif result:
                    logger.info(
                        f"Retraining succeeded — "
                        f"Champion: {result['model_type']} | "
                        f"F1: {result['f1_score']:.4f} | "
                        f"Run ID: {result['run_id']}"
                    )

                    # Record success
                    decision_engine.record_retrain(RetrainingEvent(
                        timestamp=datetime.now(timezone.utc).isoformat(),
                        trigger=decision.trigger,
                        reason=decision.reason,
                        run_id=result['run_id'],
                        success=True,
                        model_type=result['model_type'],
                        accuracy=result['accuracy'],
                        f1_score=result['f1_score'],
                        promoted=bool(result.get('promoted')),
                        gate_decision=(result.get('gate') or {}).get('decision'),
                        registered_version=result.get('registered_version'),
                    ))

                    # Only a promoted model changes what is served, so only then
                    # move the drift reference and reload the API. Refreshing the
                    # reference for a rejected challenger would mask ongoing drift.
                    if result.get('promoted'):
                        drift_detector.load_reference_from_influx(minutes=120)
                        _notify_fastapi_reload(fastapi_url)
                        notify_event(
                            "Model Promoted",
                            f"v{result.get('registered_version')} ({result['model_type']}) F1={result['f1_score']:.4f} trigger={decision.trigger}",
                            severity="info",
                        )
                    else:
                        logger.warning(
                            f"Challenger v{result.get('registered_version')} kept out of serving: "
                            f"{result.get('gate', {}).get('reason')}"
                        )
                        notify_event(
                            "Challenger Rejected",
                            f"v{result.get('registered_version')} kept out of serving: {result.get('gate', {}).get('reason')}",
                            severity="warning",
                        )
                else:
                    logger.warning("Retraining returned None. Will try again after next cycle.")

                    # Record failure
                    decision_engine.record_retrain(RetrainingEvent(
                        timestamp=datetime.now(timezone.utc).isoformat(),
                        trigger=decision.trigger,
                        reason=decision.reason,
                        run_id=None,
                        success=False,
                    ))
                    notify_event(
                        "Retraining Failed",
                        f"trigger={decision.trigger} reason={decision.reason}",
                        severity="critical",
                    )

                # Sync history to FastAPI dashboard
                _share_retraining_history(fastapi_url, decision_engine)

            else:
                logger.info(f"✔  No retraining needed — {decision.reason}")

        except Exception as e:
            logger.error(f"Unexpected error in monitoring loop: {e}", exc_info=True)
            # Sliced too: an error storm must not stall the heartbeat or delay shutdown
            _interruptible_sleep(10)

    logger.info("Adaptive MLOps pipeline exiting cleanly.")


if __name__ == '__main__':
    main()
