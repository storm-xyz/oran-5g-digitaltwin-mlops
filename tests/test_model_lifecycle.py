"""
Serving-side safety of reload and rollback (ModelManager), against a fake registry.

    python -m pytest tests/test_model_lifecycle.py
"""

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import mlflow.pyfunc  # noqa: F401  (mlflow imports it lazily; import before patching it)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "fastapi_app"))

import model_loader  # noqa: E402


class FakeRegistry:
    def __init__(self):
        self.versions = {}
        self.champion = None
        self.broken = set()        # versions whose artifact fails to load
        self.alias_fails = False

    def add(self, version, gate="promoted_better"):
        self.versions[version] = SimpleNamespace(
            version=version, run_id=None, current_stage="None",
            tags={"gate_decision": gate}, aliases=[])

    # MlflowClient API used by ModelManager
    def get_model_version_by_alias(self, name, alias):
        if self.champion is None:
            raise KeyError("no alias")
        return self.versions[self.champion]

    def search_model_versions(self, query):
        return list(self.versions.values())

    def set_registered_model_alias(self, name, alias, version):
        if self.alias_fails:
            raise ConnectionError("registry down")
        self.champion = str(version)

    def get_latest_versions(self, name, stages):
        return []

    def load(self, uri):
        tail = uri.rsplit("/", 1)[-1]
        if tail not in self.versions or tail in self.broken:
            raise OSError(f"cannot load {uri}")
        return f"model-{tail}"


@pytest.fixture
def registry(monkeypatch):
    reg = FakeRegistry()
    monkeypatch.setattr(model_loader.mlflow, "MlflowClient", lambda *a, **k: reg)
    monkeypatch.setattr(model_loader.mlflow.pyfunc, "load_model", reg.load)
    return reg


def _serving(manager):
    return manager.model, manager.model_version


def test_failed_reload_keeps_old_model_and_never_serves_rejected_one(registry):
    registry.add("1")
    registry.champion = "1"
    manager = model_loader.ModelManager()
    assert manager.load_model()

    registry.add("2", gate="rejected_worse")
    registry.broken.add("1")
    assert manager.load_model() is False
    assert _serving(manager) == ("model-1", "1")


def test_startup_without_champion_skips_rejected_versions(registry):
    registry.add("1")
    registry.add("2", gate="rejected_worse")
    manager = model_loader.ModelManager()
    assert manager.load_model()
    assert manager.model_version == "1"


def test_rollback_moves_serving_and_alias(registry):
    registry.add("1")
    registry.add("2")
    registry.champion = "2"
    manager = model_loader.ModelManager()
    manager.load_model()

    assert manager.rollback("1")
    assert _serving(manager) == ("model-1", "1")
    assert registry.champion == "1"


@pytest.mark.parametrize("failure", ["alias", "artifact"])
def test_failed_rollback_changes_nothing(registry, failure):
    registry.add("1")
    registry.add("2")
    registry.champion = "2"
    manager = model_loader.ModelManager()
    manager.load_model()

    if failure == "alias":
        registry.alias_fails = True
    else:
        registry.broken.add("1")
    assert manager.rollback("1") is False
    assert _serving(manager) == ("model-2", "2")
    assert registry.champion == "2"
