import random
import logging
from typing import Dict, Any

logger = logging.getLogger(__name__)

# An entry untouched for this many ticks is considered stale and dropped. In
# replay mode cell_id comes from the high-cardinality Cell_Name column, so most
# cells are never seen again and would otherwise leak.
MAX_IDLE_TICKS = 200
# Hard ceiling on tracked cells; the least recently seen entries are evicted.
MAX_TRACKED_CELLS = 1000
# How often (in ticks) to sweep for stale entries.
PRUNE_INTERVAL_TICKS = 100


class AnomalyInjector:
    """
    Injects synthetic anomalies into the cell metrics.
    """
    def __init__(self, probability: float):
        self.probability = probability
        self.active_anomalies: Dict[str, Dict[str, Any]] = {}
        self.tick = 0
        self.anomaly_types = [
            'CONGESTION',
            'INTERFERENCE',
            'HANDOVER_STORM',
            'COVERAGE_HOLE',
            'HARDWARE_DRIFT'
        ]

    def _prune(self):
        """
        Drops anomaly entries that have not been touched recently and enforces a
        hard cap, so active_anomalies cannot grow without bound.
        """
        stale = [
            cell for cell, anomaly in self.active_anomalies.items()
            if self.tick - anomaly['last_seen'] > MAX_IDLE_TICKS
        ]
        for cell in stale:
            del self.active_anomalies[cell]

        overflow = len(self.active_anomalies) - MAX_TRACKED_CELLS
        if overflow > 0:
            # Evict the least recently seen entries first.
            oldest = sorted(self.active_anomalies.items(), key=lambda kv: kv[1]['last_seen'])
            for cell, _ in oldest[:overflow]:
                del self.active_anomalies[cell]

        if stale or overflow > 0:
            logger.debug(
                f"Pruned anomaly tracker: {len(stale)} stale, {max(0, overflow)} evicted, "
                f"{len(self.active_anomalies)} remaining."
            )

    def maybe_inject(self, cell_id: str, metrics: Dict[str, Any]) -> Dict[str, Any]:
        """
        Potentially injects an anomaly or continues an existing one for a cell.
        Modifies metrics in-place.

        Records that already carry a ground-truth anomaly label (replayed real
        dataset rows) are returned untouched so the real labels are preserved.
        """
        self.tick += 1
        if self.tick % PRUNE_INTERVAL_TICKS == 0:
            self._prune()

        # Preserve ground-truth labels coming from the real dataset replay.
        if metrics.get('is_anomaly') and metrics.get('anomaly_type'):
            return metrics

        # Check active anomaly
        if cell_id in self.active_anomalies:
            anomaly = self.active_anomalies[cell_id]
            anomaly['duration'] -= 1
            anomaly['last_seen'] = self.tick
            if anomaly['duration'] <= 0:
                del self.active_anomalies[cell_id]
            else:
                self._apply_anomaly(anomaly['type'], metrics, self._progress(anomaly))
                return metrics

        # Potentially start new anomaly
        if random.random() < self.probability:
            anomaly_type = random.choice(self.anomaly_types)
            duration = random.randint(5, 20)
            anomaly = {
                'type': anomaly_type,
                'duration': duration,
                'total_duration': duration,
                'last_seen': self.tick
            }
            self.active_anomalies[cell_id] = anomaly
            self._apply_anomaly(anomaly_type, metrics, self._progress(anomaly))

        return metrics

    @staticmethod
    def _progress(anomaly: Dict[str, Any]) -> float:
        """
        Fraction of the anomaly that has elapsed, from 0.0 at onset to 1.0 at the end.
        """
        total = anomaly.get('total_duration') or 1
        elapsed = total - anomaly['duration']
        return max(0.0, min(1.0, elapsed / total))

    def _apply_anomaly(self, anomaly_type: str, metrics: Dict[str, Any], progress: float = 1.0):
        metrics['is_anomaly'] = True
        metrics['anomaly_type'] = anomaly_type

        if anomaly_type == 'CONGESTION':
            metrics['prb_util_dl'] = random.uniform(90, 99)
            metrics['dl_throughput_mbps'] *= 0.2
            metrics['latency_ms'] *= 5
            metrics['packet_loss_rate'] *= 10
            metrics['connected_ues'] *= 2
        elif anomaly_type == 'INTERFERENCE':
            metrics['sinr_avg'] = random.uniform(-3, 2)
            metrics['cqi_avg'] = random.uniform(2, 4)
            metrics['rsrq_avg'] = random.uniform(-20, -18)
            metrics['dl_throughput_mbps'] *= 0.3
            metrics['packet_loss_rate'] *= 8
        elif anomaly_type == 'HANDOVER_STORM':
            metrics['handover_success_rate'] = random.uniform(80, 90)
            metrics['latency_ms'] *= 3
            metrics['dl_throughput_mbps'] *= 0.5
            metrics['packet_loss_rate'] *= 5
        elif anomaly_type == 'COVERAGE_HOLE':
            metrics['rsrp_avg'] = random.uniform(-135, -120)
            metrics['sinr_avg'] = random.uniform(-5, 0)
            metrics['cqi_avg'] = random.uniform(1, 3)
            metrics['dl_throughput_mbps'] *= 0.1
        elif anomaly_type == 'HARDWARE_DRIFT':
            # Gradual degradation that deepens as the anomaly progresses:
            # RSRP sags by up to 15 dB and throughput decays to ~40% at the end.
            metrics['rsrp_avg'] -= 15.0 * progress
            metrics['dl_throughput_mbps'] *= (1.0 - 0.6 * progress)
