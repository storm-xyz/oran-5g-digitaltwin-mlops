"""
Adaptive Retraining Decision Engine
====================================
Decides whether to retrain the model based on multiple signals:
  • Accuracy drop below threshold
  • Data drift exceeding threshold
  • Prediction error rate above threshold

Instead of a fixed schedule, the engine evaluates conditions each cycle
and only triggers retraining when it is actually needed.
"""

import json
import os
import time
import logging
import requests
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Tuple, Optional, List, Dict, Any

logger = logging.getLogger(__name__)


@dataclass
class RetrainingDecision:
    """Encapsulates a retraining decision with reasoning."""
    should_retrain: bool
    reason: str
    trigger: str           # 'accuracy' | 'drift' | 'error_rate' | 'none'
    details: Dict[str, Any] = field(default_factory=dict)
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


@dataclass
class RetrainingEvent:
    """Record of a retraining event for history tracking."""
    timestamp: str
    trigger: str
    reason: str
    run_id: Optional[str]
    success: bool
    model_type: Optional[str] = None
    accuracy: Optional[float] = None
    f1_score: Optional[float] = None
    # Champion/Challenger outcome — a successful training run is not a deployment.
    promoted: Optional[bool] = None
    gate_decision: Optional[str] = None
    registered_version: Optional[str] = None


class AdaptiveDecisionEngine:
    """
    Evaluates multiple signals to decide if model retraining is needed.

    Signals checked (in order of priority):
      1. Accuracy — if current model accuracy drops below threshold
      2. Drift — if data drift share exceeds threshold
      3. Error Rate — if recent prediction error rate is too high

    A cooldown period prevents retraining storms.
    """

    def __init__(self):
        # Configurable thresholds via environment variables
        self.accuracy_threshold = float(os.getenv("RETRAIN_ACCURACY_THRESHOLD", "0.85"))
        self.drift_threshold = float(os.getenv("RETRAIN_DRIFT_THRESHOLD", "0.30"))
        self.error_rate_threshold = float(os.getenv("RETRAIN_ERROR_RATE_THRESHOLD", "0.15"))
        self.cooldown_minutes = int(os.getenv("RETRAIN_COOLDOWN_MINUTES", "10"))

        # State tracking
        self._last_retrain_time: Optional[float] = None
        self._retraining_history: List[RetrainingEvent] = []
        self._consecutive_skips: int = 0
        self._total_decisions: int = 0
        self._total_retrains: int = 0
        # History survives a restart; so does the cooldown derived from it.
        self._history_file = os.getenv("RETRAIN_HISTORY_FILE", "")
        self._load_history()

        logger.info(
            f"AdaptiveDecisionEngine initialized — "
            f"accuracy_threshold={self.accuracy_threshold}, "
            f"drift_threshold={self.drift_threshold}, "
            f"error_rate_threshold={self.error_rate_threshold}, "
            f"cooldown={self.cooldown_minutes}min"
        )

    # ------------------------------------------------------------------
    # Core decision logic
    # ------------------------------------------------------------------

    def evaluate(
        self,
        accuracy: Optional[float] = None,
        drift_share: Optional[float] = None,
        error_rate: Optional[float] = None,
    ) -> RetrainingDecision:
        """
        Evaluate all signals and decide whether to retrain.

        Args:
            accuracy:    Current model accuracy (0-1). None = unknown.
            drift_share: Share of drifted features (0-1). None = not checked.
            error_rate:  Recent prediction error rate (0-1), *measured* from live
                         prediction outcomes. None = unknown. Never pass a value
                         derived from `accuracy` (e.g. 1 - accuracy): it cannot
                         fire without the accuracy signal firing first, so the
                         resulting "error rate" reason would be misleading.

        Returns:
            RetrainingDecision with should_retrain, reason, and trigger type.
        """
        self._total_decisions += 1

        # --- Cooldown check ---
        if self._is_in_cooldown():
            remaining = self._cooldown_remaining_seconds()
            return RetrainingDecision(
                should_retrain=False,
                reason=f"In cooldown period ({remaining:.0f}s remaining)",
                trigger="cooldown",
                details={"cooldown_remaining_seconds": remaining},
            )

        # --- Signal 1: Accuracy Drop ---
        if accuracy is not None and accuracy < self.accuracy_threshold:
            self._consecutive_skips = 0
            return RetrainingDecision(
                should_retrain=True,
                reason=(
                    f"Model accuracy ({accuracy:.2%}) dropped below "
                    f"threshold ({self.accuracy_threshold:.2%})"
                ),
                trigger="accuracy",
                details={"current_accuracy": accuracy, "threshold": self.accuracy_threshold},
            )

        # --- Signal 2: Data Drift ---
        if drift_share is not None and drift_share > self.drift_threshold:
            self._consecutive_skips = 0
            return RetrainingDecision(
                should_retrain=True,
                reason=(
                    f"Data drift ({drift_share:.2%}) exceeds "
                    f"threshold ({self.drift_threshold:.2%})"
                ),
                trigger="drift",
                details={"drift_share": drift_share, "threshold": self.drift_threshold},
            )

        # --- Signal 3: Prediction Error Rate ---
        if error_rate is not None and error_rate > self.error_rate_threshold:
            self._consecutive_skips = 0
            return RetrainingDecision(
                should_retrain=True,
                reason=(
                    f"Prediction error rate ({error_rate:.2%}) exceeds "
                    f"threshold ({self.error_rate_threshold:.2%})"
                ),
                trigger="error_rate",
                details={"error_rate": error_rate, "threshold": self.error_rate_threshold},
            )

        # --- All signals OK ---
        self._consecutive_skips += 1
        return RetrainingDecision(
            should_retrain=False,
            reason="All signals within normal range — no retraining needed",
            trigger="none",
            details={
                "accuracy": accuracy,
                "drift_share": drift_share,
                "error_rate": error_rate,
                "consecutive_skips": self._consecutive_skips,
            },
        )

    # ------------------------------------------------------------------
    # Retraining event recording
    # ------------------------------------------------------------------

    def record_retrain(self, event: RetrainingEvent) -> None:
        """Record a retraining event and update cooldown."""
        self._retraining_history.append(event)
        if event.success:
            self._last_retrain_time = time.time()
            self._total_retrains += 1
        # Keep last 50 events
        if len(self._retraining_history) > 50:
            self._retraining_history = self._retraining_history[-50:]
        self._save_history()

        logger.info(
            f"Retraining event recorded — "
            f"trigger={event.trigger}, success={event.success}, "
            f"run_id={event.run_id}"
        )

    def _load_history(self) -> None:
        if not self._history_file or not os.path.exists(self._history_file):
            return
        try:
            with open(self._history_file, encoding="utf-8") as f:
                events = [RetrainingEvent(**e) for e in json.load(f)]
            done = [datetime.fromisoformat(e.timestamp).timestamp() for e in events if e.success]
        except (OSError, ValueError, TypeError) as e:
            logger.warning(f"Ignoring unreadable retraining history: {e}")
            return
        self._retraining_history = events
        self._total_retrains = len(done)
        self._last_retrain_time = max(done) if done else None

    def _save_history(self) -> None:
        if not self._history_file:
            return
        try:
            os.makedirs(os.path.dirname(self._history_file), exist_ok=True)
            tmp = f"{self._history_file}.tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump([asdict(e) for e in self._retraining_history], f)
            os.replace(tmp, self._history_file)
        except OSError as e:
            logger.warning(f"Could not save retraining history: {e}")

    def get_retraining_history(self) -> List[Dict[str, Any]]:
        """Return the retraining history as a list of dicts."""
        return [
            {
                "timestamp": e.timestamp,
                "trigger": e.trigger,
                "reason": e.reason,
                "run_id": e.run_id,
                "success": e.success,
                "model_type": e.model_type,
                "accuracy": e.accuracy,
                "f1_score": e.f1_score,
                "promoted": e.promoted,
                "gate_decision": e.gate_decision,
                "registered_version": e.registered_version,
            }
            for e in reversed(self._retraining_history)
        ]

    def get_stats(self) -> Dict[str, Any]:
        """Return decision engine statistics."""
        return {
            "total_decisions": self._total_decisions,
            "total_retrains": self._total_retrains,
            "consecutive_skips": self._consecutive_skips,
            "last_retrain_time": (
                datetime.fromtimestamp(self._last_retrain_time, tz=timezone.utc).isoformat()
                if self._last_retrain_time else None
            ),
            "in_cooldown": self._is_in_cooldown(),
            "thresholds": {
                "accuracy": self.accuracy_threshold,
                "drift": self.drift_threshold,
                "error_rate": self.error_rate_threshold,
                "cooldown_minutes": self.cooldown_minutes,
            },
        }

    # ------------------------------------------------------------------
    # Helper: fetch current model accuracy from FastAPI
    # ------------------------------------------------------------------

    @staticmethod
    def fetch_model_accuracy(fastapi_url: str) -> Optional[float]:
        """Query FastAPI /api/models/status for current model accuracy."""
        try:
            resp = requests.get(f"{fastapi_url}/api/models/status", timeout=5,
                                headers={"X-API-Key": os.getenv("API_KEY", "").strip()})
            if resp.status_code == 200:
                data = resp.json()
                acc = data.get("accuracy")
                if acc is not None:
                    return float(acc)
        except Exception as e:
            logger.debug(f"Could not fetch model accuracy from FastAPI: {e}")
        return None

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _is_in_cooldown(self) -> bool:
        """Check if we're still within the cooldown window."""
        if self._last_retrain_time is None:
            return False
        elapsed = time.time() - self._last_retrain_time
        return elapsed < (self.cooldown_minutes * 60)

    def _cooldown_remaining_seconds(self) -> float:
        """How many seconds remain in the cooldown."""
        if self._last_retrain_time is None:
            return 0.0
        elapsed = time.time() - self._last_retrain_time
        remaining = (self.cooldown_minutes * 60) - elapsed
        return max(0.0, remaining)
