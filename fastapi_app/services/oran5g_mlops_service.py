"""5G O-RAN Flow IDS MLOps lifecycle service.

Provides:
  - PSI + approximate KS drift detection against reference distributions saved in meta.json
  - Champion/Challenger promotion gate evaluated strictly on validation (val) + LOAO metrics
  - MLflow artifact registration (full model bundle, never missing fallback files)
  - Rollback, with the old files put back on failure, to any registered version of `oran_5g_flow_ids`

Zero dependency on evaluation/ so it runs both inside oran-fastapi and from CLI scripts.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

logger = logging.getLogger(__name__)

MODEL_NAME_5G = os.getenv("ORAN5G_MODEL_NAME", "oran_5g_flow_ids")
EXPERIMENT_NAME_5G = os.getenv("ORAN5G_EXPERIMENT_NAME", "oran_5g_flow_ids_mlops")
CHAMPION_ALIAS = "champion"
REQUIRED_FILES = ("meta.json", "binary_xgb.json", "multiclass_xgb.json")


def build_reference_stats(
    num_matrix: Dict[str, np.ndarray],
    protos: List[str],
    conn_states: List[str],
    proto_values: List[str],
    conn_state_values: List[str],
    n_bins: int = 10,
    n_quantiles: int = 201,
) -> Dict[str, Any]:
    """Builds compact JSON-serializable distribution stats for PSI & KS drift checks."""
    numeric: Dict[str, Any] = {}
    q_grid = np.linspace(0.0, 1.0, n_quantiles)
    edge_grid = np.linspace(0.0, 1.0, n_bins + 1)
    for col, arr_raw in num_matrix.items():
        arr = np.asarray(arr_raw, dtype=np.float64)
        arr = arr[np.isfinite(arr)]
        if arr.size == 0:
            continue
        edges = np.quantile(arr, edge_grid)
        # Keep unique edges so degenerate zero-heavy telecom counters still produce valid PSI bins
        uniq_edges = np.unique(edges)
        if uniq_edges.size < 2:
            probs = [1.0]
            uniq_edges = np.array([float(arr[0]), float(arr[0]) + 1e-9])
        else:
            counts, _ = np.histogram(arr, bins=uniq_edges)
            probs = (counts / max(1, counts.sum())).tolist()
        numeric[col] = {
            "edges": [round(float(x), 6) for x in uniq_edges],
            "probs": [round(float(p), 6) for p in probs],
            "quantiles": [round(float(x), 6) for x in np.quantile(arr, q_grid)],
            "median": round(float(np.median(arr)), 6),
        }

    def _cat_freq(vals: List[str], allowed: List[str]) -> Dict[str, float]:
        total = max(1, len(vals))
        counts: Dict[str, int] = {k: 0 for k in allowed}
        for v in vals:
            counts[v] = counts.get(v, 0) + 1
        return {k: round(counts[k] / total, 6) for k in allowed}

    return {
        "n_reference_rows": int(len(protos)),
        "numeric": numeric,
        "proto_freq": _cat_freq([str(x).lower().strip() for x in protos], proto_values),
        "conn_state_freq": _cat_freq([str(x).upper().strip() for x in conn_states], conn_state_values),
    }


def _psi_from_probs(expected: np.ndarray, actual: np.ndarray, eps: float = 1e-6) -> float:
    e = np.clip(expected, eps, 1.0)
    a = np.clip(actual, eps, 1.0)
    e = e / e.sum()
    a = a / a.sum()
    return float(np.sum((a - e) * np.log(a / e)))


def compute_flow_drift(
    records: List[Dict[str, Any]],
    ref_stats: Dict[str, Any],
    psi_threshold: float = 0.20,
    ks_threshold: float = 0.15,
    drift_share_threshold: float = 0.30,
) -> Dict[str, Any]:
    """Computes real PSI and quantile-based KS drift on an incoming batch of flow dicts."""
    if not records:
        raise ValueError("Cannot compute drift on an empty batch")
    if not ref_stats or "numeric" not in ref_stats:
        raise ValueError("Model meta.json does not contain reference_stats")

    details: Dict[str, Any] = {}
    drifted = 0
    total = 0

    for col, ref in ref_stats["numeric"].items():
        vals = []
        for r in records:
            try:
                v = float(r.get(col, 0.0))
                if np.isfinite(v):
                    vals.append(max(0.0, v))
            except (TypeError, ValueError):
                continue
        if len(vals) < 10:
            continue
        arr = np.asarray(vals, dtype=np.float64)
        edges = np.asarray(ref["edges"], dtype=np.float64)
        # Extend outer edges to capture out-of-range spikes inside the outer bins
        hist_edges = edges.copy()
        hist_edges[0] = min(hist_edges[0], float(arr.min())) - 1e-9
        hist_edges[-1] = max(hist_edges[-1], float(arr.max())) + 1e-9
        counts, _ = np.histogram(arr, bins=hist_edges)
        act_probs = counts / max(1, counts.sum())
        exp_probs = np.asarray(ref["probs"], dtype=np.float64)
        psi = _psi_from_probs(exp_probs, act_probs)

        # Quantile-grid KS statistic against saved reference CDF
        # Both CDFs are read just after AND just before each value. These counters are full
        # of ties (mostly zeros), and ranking tied values one by one reported drift on the
        # training data itself.
        ref_q = np.sort(np.asarray(ref["quantiles"], dtype=np.float64))
        cur = np.sort(np.round(arr, 6))  # the saved quantiles have 6 decimals
        points = np.union1d(ref_q, cur)
        ks_stat = max(
            float(np.max(np.abs(np.searchsorted(cur, points, side=s) / len(cur)
                                - np.searchsorted(ref_q, points, side=s) / len(ref_q))))
            for s in ("left", "right")
        )

        is_d = bool(psi >= psi_threshold or ks_stat >= ks_threshold)
        total += 1
        if is_d:
            drifted += 1
        details[col] = {
            "psi": round(psi, 4),
            "ks": round(ks_stat, 4),
            "ref_median": ref["median"],
            "cur_median": round(float(np.median(arr)), 4),
            "drifted": is_d,
        }

    # Categorical PSI for proto and conn_state
    for field, ref_key, norm in (
        ("proto", "proto_freq", lambda s: str(s).lower().strip()),
        ("conn_state", "conn_state_freq", lambda s: str(s).upper().strip()),
    ):
        ref_freq = ref_stats.get(ref_key) or {}
        if not ref_freq:
            continue
        keys = list(ref_freq.keys())
        counts = {k: 0 for k in keys}
        for r in records:
            v = norm(r.get(field, ""))
            if v in counts:
                counts[v] += 1
        n = max(1, len(records))
        psi = _psi_from_probs(
            np.asarray([ref_freq[k] for k in keys], dtype=np.float64),
            np.asarray([counts[k] / n for k in keys], dtype=np.float64),
        )
        is_d = bool(psi >= psi_threshold)
        total += 1
        if is_d:
            drifted += 1
        details[field] = {"psi": round(psi, 4), "drifted": is_d}

    share = (drifted / total) if total else 0.0
    return {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "batch_size": int(len(records)),
        "drifted_features": int(drifted),
        "total_features": int(total),
        "drift_share": round(share, 4),
        "drift_detected": bool(share >= drift_share_threshold),
        "thresholds": {
            "psi": psi_threshold,
            "ks": ks_threshold,
            "drift_share": drift_share_threshold,
        },
        "retrain_recommended": bool(share >= drift_share_threshold),
        "details": details,
    }


def _gate_score(meta: Dict[str, Any]) -> Tuple[float, float, float, str]:
    """Extracts unbiased validation + LOAO metrics for Champion/Challenger comparison."""
    val_bin = meta.get("val_binary_metrics") or meta.get("binary_metrics") or {}
    val_mul = meta.get("val_multiclass_metrics") or meta.get("multiclass_metrics") or {}
    loao_all = meta.get("loao_comparison") or {}
    ens_loao = loao_all.get("SoftVoting_Ensemble", {})
    if not ens_loao:
        best_k = meta.get("best_binary_loao")
        ens_loao = loao_all.get(best_k, {}) if best_k else {}
    bal_f1 = float(val_bin.get("macro_f1") or (0.5 * (val_bin.get("f1", 0.0) + val_bin.get("benign_f1", 0.0))))
    loao_auc = float(ens_loao.get("mean_roc_auc") or 0.0)
    mul_f1 = float(val_mul.get("macro_f1") or 0.0)
    split_tag = "val" if meta.get("val_binary_metrics") else "legacy_test_fallback"
    return bal_f1, loao_auc, mul_f1, split_tag


def _gate_on_same_rows(candidate: Dict[str, Any], champion: Dict[str, Any], min_delta: float) -> Dict[str, Any]:
    """The two were validated on differently split data, so their saved metrics do not compare.
    Uses the champion's score on the candidate's validation rows, computed during training."""
    same = candidate.get("champion_same_val") or {}
    result = {"approved": False, "min_delta": min_delta, "candidate": None, "champion": None}
    if not same or same.get("generated_at") != champion.get("generated_at"):
        return {**result, "reason": "Rejected: validated on a different split, and the current @champion was not "
                                    "scored on the same rows. Train again with the champion installed."}
    keys = ("roc_auc", "balanced_accuracy", "false_alarm_rate", "recall")
    cand = {k: candidate["val_binary_metrics"][k] for k in keys}
    champ = {k: same["metrics"][k] for k in keys}
    deltas = {k: round(cand[k] - champ[k], 4) for k in keys}
    approved = deltas["roc_auc"] >= -0.005 and deltas["balanced_accuracy"] >= min_delta
    return {**result, "approved": approved, "candidate": cand, "champion": champ, "deltas": deltas,
            "reason": f"{'Approved' if approved else 'Rejected'} on the same validation rows "
                      f"(balanced accuracy {deltas['balanced_accuracy']:+.4f}, ROC-AUC {deltas['roc_auc']:+.4f}, "
                      f"false alarms {deltas['false_alarm_rate']:+.4f})."}


def champion_challenger_gate(
    candidate_meta: Dict[str, Any],
    champion_meta: Optional[Dict[str, Any]],
    min_delta: float = 0.001,
    allow_equal_upgrade_from_legacy: bool = True,
) -> Dict[str, Any]:
    """Compares candidate vs current champion using validation balanced macro-F1 & LOAO AUC."""
    c_bal, c_loao, c_mul, c_split = _gate_score(candidate_meta)
    if champion_meta is None:
        return {
            "approved": True,
            "reason": "No existing @champion in MLflow; promoting initial version.",
            "candidate": {"val_macro_f1": round(c_bal, 4), "loao_roc_auc": round(c_loao, 4), "val_mul_macro_f1": round(c_mul, 4), "split": c_split},
            "champion": None,
        }

    if candidate_meta.get("split_protocol") != champion_meta.get("split_protocol"):
        return _gate_on_same_rows(candidate_meta, champion_meta, min_delta)

    p_bal, p_loao, p_mul, p_split = _gate_score(champion_meta)
    bal_delta = c_bal - p_bal
    loao_delta = c_loao - p_loao
    mul_delta = c_mul - p_mul

    # Composite gate: never promote a candidate that meaningfully regresses LOAO or balanced F1.
    no_regression = (bal_delta >= -0.005) and (loao_delta >= -0.005 or p_loao == 0.0)
    improved = (bal_delta >= min_delta) or (loao_delta >= min_delta) or (mul_delta >= min_delta)
    legacy_upgrade = (
        allow_equal_upgrade_from_legacy
        and p_split == "legacy_test_fallback"
        and c_split == "val"
        and bool(candidate_meta.get("reference_stats"))
        and no_regression
    )
    approved = bool(no_regression and (improved or legacy_upgrade))

    if approved and legacy_upgrade and not improved:
        reason = "Approved methodological upgrade (legacy test-tuned champion -> val-split + reference_stats + full LOAO)."
    elif approved:
        reason = f"Approved: improved without regression (d_balF1={bal_delta:+.4f}, d_LOAO={loao_delta:+.4f}, d_mulF1={mul_delta:+.4f})."
    else:
        reason = f"Rejected: did not beat @champion safely (d_balF1={bal_delta:+.4f}, d_LOAO={loao_delta:+.4f}, d_mulF1={mul_delta:+.4f})."

    return {
        "approved": approved,
        "reason": reason,
        "min_delta": min_delta,
        "candidate": {"val_macro_f1": round(c_bal, 4), "loao_roc_auc": round(c_loao, 4), "val_mul_macro_f1": round(c_mul, 4), "split": c_split},
        "champion": {"val_macro_f1": round(p_bal, 4), "loao_roc_auc": round(p_loao, 4), "val_mul_macro_f1": round(p_mul, 4), "split": p_split},
        "deltas": {"val_macro_f1": round(bal_delta, 4), "loao_roc_auc": round(loao_delta, 4), "val_mul_macro_f1": round(mul_delta, 4)},
    }


def _champion_version(client, model_name: str):
    """The @champion version, or None only when MLflow answers that there is none."""
    from mlflow.exceptions import MlflowException

    try:
        return client.get_model_version_by_alias(model_name, CHAMPION_ALIAS)
    except MlflowException as e:
        if e.error_code in ("RESOURCE_DOES_NOT_EXIST", "INVALID_PARAMETER_VALUE"):
            return None
        raise


def _fetch_champion_meta(client, model_name: str) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
    """(None, None) when no champion exists. Raises when there is one that cannot be read:
    a candidate must never win because MLflow was unreachable."""
    mv = _champion_version(client, model_name)
    if mv is None:
        return None, None
    with tempfile.TemporaryDirectory() as td:
        local = client.download_artifacts(mv.run_id, "oran5g_model/meta.json", td)
        return str(mv.version), json.loads(Path(local).read_text(encoding="utf-8"))


def register_and_promote(
    model_dir: Path,
    tracking_uri: Optional[str] = None,
    model_name: str = MODEL_NAME_5G,
    experiment_name: str = EXPERIMENT_NAME_5G,
    min_delta: float = 0.001,
    serve_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Logs the candidate bundle to MLflow and runs the gate. Only an approved one becomes
    @champion and is copied to `serve_dir`, the folder the API serves."""
    import mlflow
    from mlflow.tracking import MlflowClient

    if tracking_uri:
        mlflow.set_tracking_uri(tracking_uri)
    client = MlflowClient()

    for req in REQUIRED_FILES:
        if not (model_dir / req).exists():
            raise FileNotFoundError(f"Missing required model file: {model_dir / req}")

    cand_meta = json.loads((model_dir / "meta.json").read_text(encoding="utf-8"))
    champ_ver, champ_meta = _fetch_champion_meta(client, model_name)
    gate = champion_challenger_gate(cand_meta, champ_meta, min_delta=min_delta)

    mlflow.set_experiment(experiment_name)
    with mlflow.start_run(run_name=f"oran5g_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}") as run:
        run_id = run.info.run_id
        mlflow.log_params({
            "train_rows": cand_meta.get("train_rows"),
            "val_rows": cand_meta.get("val_rows"),
            "test_rows": cand_meta.get("test_rows"),
            "binary_threshold": cand_meta.get("binary_threshold"),
            "best_binary_loao": cand_meta.get("best_binary_loao"),
            "best_multiclass": cand_meta.get("best_multiclass"),
            "ensemble_members": ",".join(cand_meta.get("ensemble_members") or []),
            "mlp_convergence_warnings": cand_meta.get("mlp_convergence_warnings", -1),
        })
        bin_test = cand_meta.get("binary_metrics") or {}
        bin_val = cand_meta.get("val_binary_metrics") or {}
        mul_test = cand_meta.get("multiclass_metrics") or {}
        loao_ens = (cand_meta.get("loao_comparison") or {}).get("SoftVoting_Ensemble") or {}
        mlflow.log_metrics({
            "test_roc_auc": float(bin_test.get("roc_auc") or 0.0),
            "test_benign_f1": float(bin_test.get("benign_f1") or 0.0),
            "test_attack_f1": float(bin_test.get("f1") or 0.0),
            "test_macro_f1": float(bin_test.get("macro_f1") or 0.0),
            "val_macro_f1": float(bin_val.get("macro_f1") or 0.0),
            "val_roc_auc": float(bin_val.get("roc_auc") or 0.0),
            "test_mul_macro_f1": float(mul_test.get("macro_f1") or 0.0),
            "loao_ens_roc_auc": float(loao_ens.get("mean_roc_auc") or 0.0),
        })
        mlflow.set_tags({
            "gate_decision": "promoted" if gate["approved"] else "rejected",
            "gate_reason": gate["reason"][:250],
            "previous_champion": champ_ver or "none",
            "dataset": "NetsLab-5GORAN-IDD",
        })
        mlflow.log_artifacts(str(model_dir), artifact_path="oran5g_model")

    mv = mlflow.register_model(f"runs:/{run_id}/oran5g_model", model_name)
    new_version = str(mv.version)
    if gate["approved"]:
        if serve_dir:
            _activate(client, model_name, new_version, model_dir, serve_dir)
        else:
            client.set_registered_model_alias(model_name, CHAMPION_ALIAS, new_version)
        client.set_model_version_tag(model_name, new_version, "gate_decision", "promoted")
    else:
        client.set_model_version_tag(model_name, new_version, "gate_decision", "rejected")

    return {
        "model_name": model_name,
        "run_id": run_id,
        "registered_version": new_version,
        "previous_champion": champ_ver,
        "promoted": gate["approved"],
        "gate": gate,
    }


def list_mlflow_status(
    tracking_uri: Optional[str] = None,
    model_name: str = MODEL_NAME_5G,
) -> Dict[str, Any]:
    """Lists registered versions and current @champion alias from MLflow."""
    import mlflow
    from mlflow.tracking import MlflowClient

    if tracking_uri:
        mlflow.set_tracking_uri(tracking_uri)
    client = MlflowClient()
    champ_ver = None
    try:
        champ_mv = client.get_model_version_by_alias(model_name, CHAMPION_ALIAS)
        champ_ver = str(champ_mv.version)
    except Exception:
        pass
    versions = []
    for mv in client.search_model_versions(f"name='{model_name}'"):
        versions.append({
            "version": str(mv.version),
            "run_id": mv.run_id,
            "is_champion": str(mv.version) == champ_ver,
            "creation_timestamp": mv.creation_timestamp,
            "tags": dict(mv.tags or {}),
        })
    versions.sort(key=lambda x: int(x["version"]) if x["version"].isdigit() else 0, reverse=True)
    return {
        "model_name": model_name,
        "champion_version": champ_ver,
        "versions": versions,
    }


def install_bundle(source: Path, model_dir: Path) -> None:
    """Replaces the served bundle with `source`. On a failure the old files are put back."""
    for req in REQUIRED_FILES:
        if not (source / req).exists():
            raise RuntimeError(f"Model bundle is missing {req}")
    model_dir.mkdir(parents=True, exist_ok=True)

    def clear() -> None:
        for item in model_dir.iterdir():
            shutil.rmtree(item) if item.is_dir() else item.unlink()

    def copy_contents(src: Path, dst: Path) -> None:
        for item in src.iterdir():
            target = dst / item.name
            if item.is_dir():
                shutil.copytree(item, target, dirs_exist_ok=True, copy_function=shutil.copyfile)
            else:
                shutil.copyfile(item, target)

    with tempfile.TemporaryDirectory() as td:
        backup = Path(td) / "backup"
        backup.mkdir()
        copy_contents(model_dir, backup)
        try:
            clear()
            copy_contents(source, model_dir)
        except Exception:
            clear()
            copy_contents(backup, model_dir)
            raise


def _activate(client, model_name: str, version: str, source: Path, serve_dir: Path) -> None:
    """Installs `source` and moves @champion, so files and alias always name the same version."""
    with tempfile.TemporaryDirectory() as td:
        previous = Path(td) / "previous"
        shutil.copytree(serve_dir, previous) if serve_dir.exists() else previous.mkdir()
        install_bundle(source, serve_dir)
        try:
            client.set_registered_model_alias(model_name, CHAMPION_ALIAS, version)
        except Exception:
            if (previous / "meta.json").exists():
                install_bundle(previous, serve_dir)
            raise


def bundle_id(model_dir: Path) -> Optional[str]:
    """When the bundle was trained: identifies it on disk and in MLflow."""
    try:
        return json.loads((model_dir / "meta.json").read_text(encoding="utf-8")).get("generated_at")
    except (OSError, ValueError):
        return None


def rollback_to_version(
    version: str,
    model_dir: Path,
    tracking_uri: Optional[str] = None,
    model_name: str = MODEL_NAME_5G,
) -> Dict[str, Any]:
    """Installs a registered bundle as the served one and moves @champion to it."""
    import mlflow
    from mlflow.tracking import MlflowClient

    if tracking_uri:
        mlflow.set_tracking_uri(tracking_uri)
    client = MlflowClient()
    mv = client.get_model_version(model_name, str(version))  # raises MlflowException if missing
    champion = _champion_version(client, model_name)

    with tempfile.TemporaryDirectory() as td:
        downloaded = Path(client.download_artifacts(mv.run_id, "oran5g_model", td))
        _activate(client, model_name, str(version), downloaded, model_dir)
    return {
        "model_name": model_name,
        "previous_champion": str(champion.version) if champion else None,
        "rolled_back_to": str(version),
        "run_id": mv.run_id,
    }


def sync_champion(model_dir: Path, tracking_uri: Optional[str] = None, model_name: str = MODEL_NAME_5G) -> Dict[str, Any]:
    """Makes the served files the @champion ones. Does nothing when they already are."""
    import mlflow
    from mlflow.tracking import MlflowClient

    if tracking_uri:
        mlflow.set_tracking_uri(tracking_uri)
    client = MlflowClient()
    version, meta = _fetch_champion_meta(client, model_name)
    if version is None:
        return {"champion_version": None, "changed": False}
    complete = all((model_dir / f).exists() for f in REQUIRED_FILES)
    if complete and bundle_id(model_dir) == meta.get("generated_at"):
        return {"champion_version": version, "changed": False}
    mv = client.get_model_version(model_name, version)
    with tempfile.TemporaryDirectory() as td:
        install_bundle(Path(client.download_artifacts(mv.run_id, "oran5g_model", td)), model_dir)
    return {"champion_version": version, "changed": True}
