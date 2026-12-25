"""
Feature-contract regression test — MUST pass against the unrefactored code.

Pins the three things the train/serve split has to keep agreeing on:
  1. the 31 feature names   feature_engineering.get_feature_columns() == model_loader.feature_columns
  2. the KPI defaults       feature_engineering.defaults == CellMetricsInput field defaults
  3. the stateless derived formulas, evaluated numerically on one fixed row

Parsed with ast instead of imported, so it needs no sys.path juggling and runs
with neither mlflow nor pandas installed.

    python tests/test_feature_contract.py        # or: python -m pytest tests/
"""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

TRAIN_SRC = ROOT / "mlops_pipeline" / "utils" / "feature_engineering.py"
SERVE_SRC = ROOT / "fastapi_app" / "model_loader.py"
SCHEMA_SRC = ROOT / "fastapi_app" / "schemas.py"
CONTRACT_SRC = ROOT / "contracts" / "features.py"  # exists only after the refactor

# Stateless row-wise math that both sides must compute identically.
# hour_sin/hour_cos are deliberately absent: training derives them from each
# row's own timestamp, serving from datetime.now(). Different by design, not drift.
DERIVED = ("dl_ul_ratio", "rrc_erab_interaction", "network_stress_index")

SAMPLE_ROW = {
    "dl_throughput_mbps": 11.79,
    "ul_throughput_mbps": 1.32,
    "kpi_rrc_sr": 99.62,
    "kpi_erab_sr": 99.41,
    "kpi_dcr": 0.13,
    "cell_availability": 99.87,
}

# Hand-computed from SAMPLE_ROW. These are the durable pin: once both sides call
# one shared helper, "the two agree" is trivially true and only these still bite.
EXPECTED = {
    "dl_ul_ratio": 11.79 / 1.42,        # 8.3028169...
    "rrc_erab_interaction": 99.032242,  # 99.62 * 99.41 / 100
    "network_stress_index": 7.01,       # 0.13*50 + (100-99.87) + (100-99.62)
}

TOL = 1e-9


class Num(float):
    """Stands in for a one-row pandas Series: fillna is a no-op on a real value."""

    def fillna(self, _default):
        return self


def _read(path):
    text = path.read_text(encoding="utf-8")
    return text, ast.parse(text)


def _literal(tree, name):
    """The literal assigned to name, or returned by the function name."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == name for t in node.targets
        ):
            return ast.literal_eval(node.value)
        if isinstance(node, ast.FunctionDef) and node.name == name:
            for sub in ast.walk(node):
                if isinstance(sub, ast.Return) and sub.value is not None:
                    return ast.literal_eval(sub.value)
    raise AssertionError(f"{name} not found in the parsed source — renamed or moved?")


def _pydantic_defaults(tree, class_name):
    """{field: default} for a Pydantic model, reading Field(default=...) or a bare value."""
    out = {}
    for node in ast.walk(tree):
        if not (isinstance(node, ast.ClassDef) and node.name == class_name):
            continue
        for stmt in node.body:
            if not isinstance(stmt, ast.AnnAssign) or stmt.value is None:
                continue
            value = stmt.value
            if isinstance(value, ast.Call):  # Field(default=..., ge=..., le=...)
                value = next((kw.value for kw in value.keywords if kw.arg == "default"), None)
                if value is None:
                    continue
            try:
                out[stmt.target.id] = ast.literal_eval(value)
            except ValueError:
                pass  # non-literal default (e.g. default_factory) — nothing to compare
    return out


def _derived_values(path):
    """Evaluates every df[derived] = expr in path against SAMPLE_ROW."""
    # After the refactor the formulas live in the shared contract module; before
    # it, in each service's own file. Same assertions either way.
    text, tree = _read(CONTRACT_SRC if CONTRACT_SRC.exists() else path)
    row = {k: Num(v) for k, v in SAMPLE_ROW.items()}
    out = {}
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Assign) and len(node.targets) == 1):
            continue
        target = node.targets[0]
        if not (
            isinstance(target, ast.Subscript)
            and isinstance(target.value, ast.Name)
            and target.value.id == "df"
        ):
            continue
        try:
            key = ast.literal_eval(target.slice)
        except ValueError:
            continue
        if key in DERIVED:
            expr = ast.get_source_segment(text, node.value)
            out[key] = float(eval(expr, {}, {"df": row}))  # repo's own arithmetic
    return out


def test_feature_columns_match():
    """The 31 names, in the same order — column order is part of the contract."""
    train_cols = _literal(_read(TRAIN_SRC)[1], "get_feature_columns")
    serve_cols = _literal(_read(SERVE_SRC)[1], "feature_columns")
    assert train_cols == serve_cols, (
        "train/serve feature lists diverged:\n"
        f"  only in train: {[c for c in train_cols if c not in serve_cols]}\n"
        f"  only in serve: {[c for c in serve_cols if c not in train_cols]}\n"
        f"  same members, different order: {sorted(train_cols) == sorted(serve_cols)}"
    )
    assert len(train_cols) == len(set(train_cols)), "duplicate names in the feature list"


def test_kpi_defaults_match():
    """A default that differs between training and the API is silent train/serve skew."""
    train_defaults = _literal(_read(TRAIN_SRC)[1], "defaults")
    api_defaults = _pydantic_defaults(_read(SCHEMA_SRC)[1], "CellMetricsInput")

    missing = sorted(set(train_defaults) - set(api_defaults))
    assert not missing, f"defaulted in training but not a CellMetricsInput field: {missing}"

    drift = {
        k: (train_defaults[k], api_defaults[k])
        for k in train_defaults
        if float(train_defaults[k]) != float(api_defaults[k])
    }
    assert not drift, f"default drift (train, api): {drift}"


def test_derived_formulas_agree():
    """Both sides must produce the same numbers for the stateless derived features."""
    train_vals = _derived_values(TRAIN_SRC)
    serve_vals = _derived_values(SERVE_SRC)
    for name in DERIVED:
        assert name in train_vals, f"{name} is not computed on the training side"
        assert name in serve_vals, f"{name} is not computed on the serving side"
        assert abs(train_vals[name] - serve_vals[name]) < TOL, (
            f"{name} diverged: train={train_vals[name]!r} serve={serve_vals[name]!r}"
        )
        assert abs(train_vals[name] - EXPECTED[name]) < TOL, (
            f"{name} changed value: got {train_vals[name]!r}, expected {EXPECTED[name]!r}"
        )


if __name__ == "__main__":
    for _name, _fn in sorted(globals().items()):
        if _name.startswith("test_"):
            _fn()
            print(f"ok  {_name}")
    print("\nfeature contract intact")
