"""The minute-ahead 5G evaluation must pair exact times and never look ahead."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evaluation"))
from eval_5g_minutes import RF, build, pairs  # noqa: E402


def raw(values, start=1_746_800_000, ue=1.0):
    frame = pd.DataFrame({c: np.asarray(values, float) for c in RF})
    return frame.assign(ue_id=ue, timestamp=[(start + i) * 1000 for i in range(len(values))])


def test_future_value_is_exactly_h_seconds_later_for_the_same_device():
    g = build(pd.concat([raw(range(400)), raw(range(1000, 1400), ue=2.0)]))
    p = pairs(g, 300)
    assert len(p) == 200
    assert (p["sinr_future"] - p["sinr"] == 300).all()


def test_features_do_not_change_when_the_future_changes():
    a, b = np.arange(100.0), np.arange(100.0)
    b[60:] = -999
    left, right = build(raw(a)).iloc[:60], build(raw(b)).iloc[:60]
    pd.testing.assert_frame_equal(left, right)
