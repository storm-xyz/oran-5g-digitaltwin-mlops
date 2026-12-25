"""
Champion/Challenger decision rule — mlops_pipeline/train.py::decide_promotion.

Parsed with ast (like test_feature_contract.py) so it runs without mlflow /
xgboost installed: the function is pure Python.

    python tests/test_promotion_gate.py
"""

import ast
from pathlib import Path
from typing import Any, Dict, Optional

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "mlops_pipeline" / "train.py"


def _load_decide():
    tree = ast.parse(SRC.read_text(encoding="utf-8"))
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "decide_promotion")
    mod = ast.Module(body=[fn], type_ignores=[])
    ns = {"Optional": Optional, "Dict": Dict, "Any": Any}
    exec(compile(mod, str(SRC), "exec"), ns)
    return ns["decide_promotion"]


decide = _load_decide()


def test_worse_challenger_is_rejected():
    r = decide(0.80, 0.85)
    assert r["promoted"] is False and r["decision"] == "rejected_worse"


def test_better_challenger_is_promoted():
    r = decide(0.90, 0.85)
    assert r["promoted"] is True and r["decision"] == "promoted_better"


def test_equal_passes_only_without_margin():
    assert decide(0.85, 0.85)["promoted"] is True
    assert decide(0.85, 0.85, min_delta=0.01)["promoted"] is False


def test_first_model_promoted_unless_below_floor():
    assert decide(0.70, None)["promoted"] is True
    assert decide(0.40, None, min_f1=0.5)["decision"] == "rejected_below_floor"


if __name__ == "__main__":
    for _name, _fn in sorted(globals().items()):
        if _name.startswith("test_"):
            _fn()
            print(f"ok  {_name}")
    print("\npromotion gate rules hold")
