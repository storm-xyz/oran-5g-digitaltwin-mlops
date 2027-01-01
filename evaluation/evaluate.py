"""
Independent scientific evaluation on the REAL KPIs of Dataset_Clean_ML.csv
=========================================================================

Answers P0 items "Dataset & Ground Truth Validation" and "Scientific AI
Evaluation" without touching MLflow, InfluxDB or Docker.

What it does
------------
1. Provenance profile of the raw file (RAT, cells, time range, sampling step,
   missing values, duplicates) -> results/provenance.json
2. Uses ONLY the 12 measured KPIs. The RF columns (PRB, CQI, RSRP, RSRQ, SINR,
   latency, packet loss, UEs) that train.py synthesises are NOT used.
3. Three tasks, each with a baseline the model has to beat:
     T0 circular      : label_t from features_t incl. the label-defining KPIs.
                        The threshold rule scores F1 = 1.0 by construction —
                        this run exists to PROVE the circularity, not to report.
     T1 leakage-free  : label_t from features_t WITHOUT the 4 label-defining
                        KPIs (DCR, RRC_SR, Availability, HOSR) or anything
                        derived from them.
     T2 early-warning : label_{t+h} (h=1h, 3h, 6h) from features up to t (all KPIs
                        allowed, future purged at cutoff). Baselines: persistence
                        (label_{t+h} = label_t) and always-normal.
     T3 unsupervised  : Isolation Forest fit WITHOUT labels on training features
                        (all KPIs and leakage-free KPIs); scored post-hoc against
                        the rule label on held-out test slices.
4. Two splits per task, both leakage-checked:
     temporal     : train = first 80 % of time, test = last 20 %
     unseen-cell  : 20 % of cells never seen in training (and also later in time)
5. Writes results/metrics.json and results/REPORT.md

Usage
-----
    python evaluation/evaluate.py --csv Dataset_Clean_ML.csv [--max-cells 300]

Needs: pandas, numpy, scikit-learn, xgboost.
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import (average_precision_score, f1_score, precision_score,
                             recall_score, roc_auc_score)

HERE = Path(__file__).resolve().parent
OUT = HERE / "results"

RAW_TO_CANON = {
    'Time': 'timestamp', 'eNodeB_Name': 'enodeb', 'Cell_Name': 'cell_id',
    'eNodeB_Function_Name': 'function_name',
    'KPI_RRC_SR': 'kpi_rrc_sr', 'KPI_DCR': 'kpi_dcr', 'KPI_ERAB_SR': 'kpi_erab_sr',
    'KPI_Thrp_DL_Mbps': 'dl_throughput_mbps', 'KPI_Thrp_UL_Mbps': 'ul_throughput_mbps',
    'KPI_HOSR': 'handover_success_rate', 'KPI_HOSR_InterFreq': 'kpi_hosr_inter_freq',
    'KPI_HOSR_InterRAT': 'kpi_hosr_inter_rat', 'Cell_Availability': 'cell_availability',
    'CSFB_SR': 'csfb_sr',
}
KPIS = [c for c in RAW_TO_CANON.values() if c not in ('timestamp', 'enodeb', 'cell_id', 'function_name')]
# The KPIs the current label rule is defined on (train.py / inference_service.py).
LABEL_KPIS = ['kpi_dcr', 'kpi_rrc_sr', 'cell_availability', 'handover_success_rate']


def rule_label(df: pd.DataFrame) -> pd.Series:
    """The exact rule used to create is_anomaly in train.py."""
    return ((df['kpi_dcr'] > 0.05) | (df['kpi_rrc_sr'] < 99.0) |
            (df['cell_availability'] < 99.0) | (df['handover_success_rate'] < 95.0)).astype(int)


# ----------------------------------------------------------------------------
# 1. Load + provenance
# ----------------------------------------------------------------------------

def load(csv_path: Path) -> pd.DataFrame:
    raw = pd.read_csv(csv_path, sep=';', usecols=list(RAW_TO_CANON))
    df = raw.rename(columns=RAW_TO_CANON)
    df['timestamp'] = pd.to_datetime(df['timestamp'], errors='coerce')
    for c in KPIS:
        df[c] = pd.to_numeric(df[c], errors='coerce')
    return df


def sample_cells(df: pd.DataFrame, max_cells: int, seed: int) -> pd.DataFrame:
    """Evaluation subset (whole cell histories). Provenance is always on the full file."""
    if max_cells:
        cells = df['cell_id'].dropna().unique()
        if len(cells) > max_cells:
            keep = np.random.default_rng(seed).choice(cells, size=max_cells, replace=False)
            df = df[df['cell_id'].isin(keep)]
    return df.reset_index(drop=True)


def provenance(df: pd.DataFrame, csv_path: Path) -> dict:
    steps = (df.sort_values(['cell_id', 'timestamp'])
               .groupby('cell_id')['timestamp'].diff().dropna())
    suffix = df['function_name'].astype(str).str.extract(r'_([A-Za-z0-9]+)$')[0].value_counts().to_dict()
    return {
        'file': csv_path.name,
        'file_bytes': csv_path.stat().st_size,
        'rows_profiled': int(len(df)),
        'n_enodeb': int(df['enodeb'].nunique()),
        'n_cells': int(df['cell_id'].nunique()),
        'time_min': str(df['timestamp'].min()),
        'time_max': str(df['timestamp'].max()),
        'unparseable_timestamps': int(df['timestamp'].isna().sum()),
        'sampling_step_mode': str(steps.mode().iloc[0]) if len(steps) else None,
        'sampling_step_share_of_mode': float((steps == steps.mode().iloc[0]).mean()) if len(steps) else None,
        'duplicate_cell_timestamp_rows': int(df.duplicated(['cell_id', 'timestamp']).sum()),
        'function_name_suffixes': {str(k): int(v) for k, v in suffix.items()},
        'rat_evidence': ("Columns named eNodeB_*, KPIs RRC/E-RAB/CSFB/InterRAT-HO and function "
                         "suffix '_L' are LTE (4G) counters, not 5G NR (no gNB, no NG/Xn KPIs)."),
        'missing_share_per_kpi': {c: float(df[c].isna().mean()) for c in KPIS},
        'measured_columns': KPIS,
        'not_in_dataset_synthesised_by_train_py': [
            'prb_util_dl', 'prb_util_ul', 'cqi_avg', 'rsrp_avg', 'rsrq_avg', 'sinr_avg',
            'connected_ues', 'latency_ms', 'packet_loss_rate'],
        'label_rule': "is_anomaly = DCR>0.05 | RRC_SR<99 | Availability<99 | HOSR<95 (threshold rule, not ground truth)",
        'rule_positive_rate': float(rule_label(df.fillna({'kpi_dcr': 0, 'kpi_rrc_sr': 100,
                                                          'cell_availability': 100,
                                                          'handover_success_rate': 100})).mean()),
    }


# ----------------------------------------------------------------------------
# 2. Features (backward-looking only, per cell)
# ----------------------------------------------------------------------------

def build(df: pd.DataFrame) -> pd.DataFrame:
    df = df.dropna(subset=['timestamp', 'cell_id']).drop_duplicates(['cell_id', 'timestamp'])
    df = df.sort_values(['cell_id', 'timestamp'], kind='mergesort').reset_index(drop=True)
    df[KPIS] = df.groupby('cell_id')[KPIS].ffill()
    df = df.dropna(subset=LABEL_KPIS).reset_index(drop=True)
    # Non-label KPI leading NaNs are imputed strictly inside run() using the
    # training slice median only (no train/test leakage).

    g = df.groupby('cell_id', sort=False)
    for c in KPIS:
        df[f'{c}_roll5'] = g[c].transform(lambda x: x.rolling(5, min_periods=1).mean())
        df[f'{c}_lag1'] = g[c].shift(1).fillna(df[c])
    hours = df['timestamp'].dt.hour
    df['hour_sin'] = np.sin(2 * np.pi * hours / 24)
    df['hour_cos'] = np.cos(2 * np.pi * hours / 24)

    df['y_now'] = rule_label(df)
    for h in (1, 3, 6):
        col = 'y_next' if h == 1 else f'y_next_{h}h'
        nxt_ts = g['timestamp'].shift(-h)
        df[col] = g['y_now'].shift(-h)
        # only a true +h hour step counts (no jump over gaps)
        df.loc[(nxt_ts - df['timestamp']) != pd.Timedelta(hours=h), col] = np.nan
    return df


def feature_sets(df: pd.DataFrame) -> dict:
    time_f = ['hour_sin', 'hour_cos']
    all_f = [c for c in df.columns if any(c == k or c.startswith(k + '_') for k in KPIS)] + time_f
    clean = [c for c in all_f if not any(c == k or c.startswith(k + '_') for k in LABEL_KPIS)]
    # Inter-freq / inter-RAT HO SR are components of overall HOSR (a label KPI):
    # strict variant removes them too.
    strict = [c for c in clean if not c.startswith(('kpi_hosr_inter_freq', 'kpi_hosr_inter_rat'))]
    return {'T0_circular': (all_f, 'y_now'),
            'T1_leakage_free': (clean, 'y_now'),
            'T1b_leakage_free_strict': (strict, 'y_now'),
            'T2_early_warning': (all_f, 'y_next'),
            'T2_3h_early_warning': (all_f, 'y_next_3h'),
            'T2_6h_early_warning': (all_f, 'y_next_6h')}


# ----------------------------------------------------------------------------
# 3. Splits (with leakage assertions)
# ----------------------------------------------------------------------------

def split_temporal(df: pd.DataFrame, frac: float = 0.8):
    cut = df['timestamp'].quantile(frac)
    tr, te = df['timestamp'] < cut, df['timestamp'] >= cut
    assert df.loc[tr, 'timestamp'].max() < df.loc[te, 'timestamp'].min(), "temporal leak"
    return tr, te, {'cutoff': str(cut)}


def split_unseen_cell(df: pd.DataFrame, seed: int, frac: float = 0.8):
    cells = df['cell_id'].unique()
    rng = np.random.default_rng(seed)
    test_cells = set(rng.choice(cells, size=max(1, int(len(cells) * (1 - frac))), replace=False))
    cut = df['timestamp'].quantile(frac)
    tr = (~df['cell_id'].isin(test_cells)) & (df['timestamp'] < cut)
    te = df['cell_id'].isin(test_cells) & (df['timestamp'] >= cut)
    assert not set(df.loc[tr, 'cell_id']) & set(df.loc[te, 'cell_id']), "cell leak"
    assert df.loc[tr, 'timestamp'].max() < df.loc[te, 'timestamp'].min(), "temporal leak"
    return tr, te, {'cutoff': str(cut), 'n_test_cells': len(test_cells)}


# ----------------------------------------------------------------------------
# 4. Models + metrics
# ----------------------------------------------------------------------------

def scores(y, pred, proba=None) -> dict:
    out = {'n': int(len(y)), 'positives': int(np.sum(y)),
           'f1': float(f1_score(y, pred, zero_division=0)),
           'precision': float(precision_score(y, pred, zero_division=0)),
           'recall': float(recall_score(y, pred, zero_division=0))}
    if proba is not None and len(np.unique(y)) == 2:
        out['roc_auc'] = float(roc_auc_score(y, proba))
        out['pr_auc'] = float(average_precision_score(y, proba))
    return out


def fit_xgb(X, y, seed):
    from xgboost import XGBClassifier
    spw = float((y == 0).sum()) / max(int(y.sum()), 1)
    m = XGBClassifier(n_estimators=200, max_depth=5, learning_rate=0.08, subsample=0.8,
                      colsample_bytree=0.8, reg_lambda=5.0, scale_pos_weight=spw,
                      eval_metric='logloss', random_state=seed, n_jobs=-1)
    m.fit(X, y)
    return m


def bootstrap_gain(cells, y, base, pred, seed: int, n_boot: int = 1000) -> dict:
    """95% interval of F1(model) - F1(rule), resampling whole cells (rows of a cell are correlated)."""
    _, idx = np.unique(cells.astype(str), return_inverse=True)
    n = idx.max() + 1

    def counts(p):  # per-cell tp, fp, fn
        return np.stack([np.bincount(idx, weights=w.astype(float), minlength=n)
                         for w in ((p == 1) & (y == 1), (p == 1) & (y == 0), (p == 0) & (y == 1))])

    def f1(c):
        tp, fp, fn = c
        return 2 * tp / np.maximum(2 * tp + fp + fn, 1)

    cm, cb = counts(pred), counts(base)
    weights = np.random.default_rng(seed).multinomial(n, np.full(n, 1 / n), size=n_boot)
    diff = f1(cm @ weights.T) - f1(cb @ weights.T)
    lo, hi = np.quantile(diff, [0.025, 0.975])
    return {'gain': float(f1(cm.sum(1)) - f1(cb.sum(1))), 'ci95': [float(lo), float(hi)], 'cells': int(n)}


def fit_iforest(X, seed: int):
    from sklearn.ensemble import IsolationForest
    m = IsolationForest(n_estimators=200, contamination='auto', random_state=seed, n_jobs=-1)
    m.fit(X)
    return m


def _horizon_hours(target: str) -> int:
    if target == 'y_next':
        return 1
    if target == 'y_next_3h':
        return 3
    if target == 'y_next_6h':
        return 6
    return 0


def run(df: pd.DataFrame, seed: int) -> dict:
    results = {}
    splits = {'temporal': split_temporal(df), 'unseen_cell': split_unseen_cell(df, seed)}
    for task, (feats, target) in feature_sets(df).items():
        d = df.dropna(subset=[target])
        results[task] = {'n_features': len(feats), 'features': feats, 'target': target}
        horizon_h = _horizon_hours(target)
        for sname, (tr_m, te_m, info) in splits.items():
            tr, te = d[tr_m.reindex(d.index, fill_value=False)], d[te_m.reindex(d.index, fill_value=False)]
            if horizon_h > 0:
                # Purge: drop training rows whose +h hour label falls at/after the cutoff.
                cut = pd.Timestamp(info['cutoff'])
                tr = tr[tr['timestamp'] + pd.Timedelta(hours=horizon_h) < cut]
            ytr, yte = tr[target].astype(int), te[target].astype(int)
            entry = {'split_info': info, 'train_rows': int(len(tr)), 'test_rows': int(len(te))}
            # baselines
            entry['baseline_rule_at_t'] = scores(yte, te['y_now'].values)
            entry['baseline_always_normal'] = scores(yte, np.zeros(len(yte), dtype=int))
            if ytr.nunique() == 2:
                med = tr[feats].median().fillna(0.0)
                Xtr = tr[feats].fillna(med)
                Xte = te[feats].fillna(med)
                m = fit_xgb(Xtr, ytr, seed)
                p = m.predict_proba(Xte)[:, 1]
                entry['xgboost'] = scores(yte, (p >= 0.5).astype(int), p)
                entry['f1_gain_over_rule'] = bootstrap_gain(
                    te['cell_id'].values, yte.values, te['y_now'].values, (p >= 0.5).astype(int), seed)
                imp = sorted(zip(feats, m.feature_importances_), key=lambda t: -t[1])[:8]
                entry['top_features'] = [[f, float(v)] for f, v in imp]
            else:
                entry['xgboost'] = {'skipped': 'single class in training slice'}
            results[task][sname] = entry

    # T3: Unsupervised Isolation Forest (fit strictly WITHOUT labels)
    time_f = ['hour_sin', 'hour_cos']
    all_f = [c for c in df.columns if any(c == k or c.startswith(k + '_') for k in KPIS)] + time_f
    clean_f = [c for c in all_f if not any(c == k or c.startswith(k + '_') for k in LABEL_KPIS)]
    for task, feats in (('T3_unsupervised_iforest_all', all_f), ('T3_unsupervised_iforest_clean', clean_f)):
        results[task] = {'n_features': len(feats), 'features': feats, 'target': 'y_now (post-hoc eval only)'}
        for sname, (tr_m, te_m, info) in splits.items():
            tr, te = df[tr_m], df[te_m]
            med = tr[feats].median().fillna(0.0)
            Xtr = tr[feats].fillna(med)
            Xte = te[feats].fillna(med)
            yte = te['y_now'].astype(int)
            iso = fit_iforest(Xtr, seed)
            pred = (iso.predict(Xte) == -1).astype(int)
            anom_score = -iso.decision_function(Xte)
            results[task][sname] = {
                'split_info': info, 'train_rows': int(len(tr)), 'test_rows': int(len(te)),
                'isolation_forest': scores(yte, pred, anom_score),
            }
    return results


# ----------------------------------------------------------------------------
# 5. Report
# ----------------------------------------------------------------------------

def report(prov: dict, res: dict) -> str:
    L = ["# Scientific evaluation — real KPIs only", "",
         f"Generated {datetime.now(timezone.utc).isoformat()} by `evaluation/evaluate.py`.", "",
         "## Dataset provenance", "",
         f"- File: `{prov['file']}` ({prov['file_bytes']/1e6:.0f} MB), rows profiled: {prov['rows_profiled']:,}",
         f"- eNodeBs: {prov['n_enodeb']}, cells: {prov['n_cells']} (whole file); "
         f"evaluated subset: {prov['evaluated_subset']['cells']} cells / {prov['evaluated_subset']['rows']:,} rows",
         f"- Time range: {prov['time_min']} → {prov['time_max']}, sampling step: {prov['sampling_step_mode']} "
         f"({prov['sampling_step_share_of_mode']:.1%} of steps)",
         f"- RAT: {prov['rat_evidence']}",
         f"- Label: {prov['label_rule']} — positive rate {prov['rule_positive_rate']:.1%}",
         f"- Synthesised by train.py (NOT measured): {', '.join(prov['not_in_dataset_synthesised_by_train_py'])}",
         "", "## Results (test slice)", "",
         "| Task | Split | Model | F1 | Precision | Recall | ROC-AUC | PR-AUC |", "|---|---|---|---|---|---|---|---|"]
    for task, r in res.items():
        for split in ('temporal', 'unseen_cell'):
            e = r[split]
            for name in ('baseline_rule_at_t', 'baseline_always_normal', 'xgboost', 'isolation_forest'):
                s = e.get(name, {})
                if 'f1' not in s:
                    continue
                L.append(f"| {task} | {split} | {name} | {s['f1']:.3f} | {s['precision']:.3f} | "
                         f"{s['recall']:.3f} | {s.get('roc_auc', float('nan')):.3f} | {s.get('pr_auc', float('nan')):.3f} |")
    L += ["", "## Early warning: model minus persistence rule (95% bootstrap over cells)", "",
          "| Horizon | Split | F1 gain | 95% CI | Test cells |", "|---|---|---|---|---|"]
    for task, label in (('T2_early_warning', '+1h'), ('T2_3h_early_warning', '+3h'), ('T2_6h_early_warning', '+6h')):
        for split in ('temporal', 'unseen_cell'):
            g = res.get(task, {}).get(split, {}).get('f1_gain_over_rule')
            if g:
                L.append(f"| {label} | {split} | {g['gain']:+.4f} | [{g['ci95'][0]:+.4f}, {g['ci95'][1]:+.4f}] | {g['cells']} |")
    L += ["", "## How to read this", "",
          "- **T0** — the rule reaches F1 = 1.000 because it *is* the label. Any model score here "
          "only shows it re-learned the rule; it is not evidence of AI value.",
          "- **T1 / T1b** — honest same-time detection without label-defining KPIs.",
          "- **T2 (+1h / +3h / +6h)** — early warning with purged horizon boundaries at the cutoff. "
          "The model adds value only where the 95% CI over cells stays strictly above `0.000` vs `baseline_rule_at_t` (persistence).",
          "- **T3 (Isolation Forest)** — unsupervised baseline trained with ZERO labels (`contamination='auto'`), "
          "evaluated post-hoc against the rule label to check whether label-free outliers align with rule anomalies.",
          "- **Core project framing:** Because the dataset lacks verified incident ground truth, the primary contribution "
          "is the reproducible end-to-end MLOps platform (parity, gating, rollback, drift, observability, recovery)."]
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--csv', default=str(HERE.parent / 'Dataset_Clean_ML.csv'))
    ap.add_argument('--max-cells', type=int, default=300, help='0 = all cells')
    ap.add_argument('--seed', type=int, default=42)
    a = ap.parse_args(argv)

    csv_path = Path(a.csv)
    OUT.mkdir(parents=True, exist_ok=True)
    full = load(csv_path)
    prov = provenance(full, csv_path)  # always the whole file
    df = sample_cells(full, a.max_cells, a.seed)
    del full
    prov['evaluated_subset'] = {'max_cells_arg': a.max_cells, 'seed': a.seed,
                                'cells': int(df['cell_id'].nunique()), 'rows': int(len(df))}
    (OUT / 'provenance.json').write_text(json.dumps(prov, indent=2), encoding='utf-8')
    print(f"provenance: {prov['n_cells']} cells, {prov['rows_profiled']:,} rows, step {prov['sampling_step_mode']}; "
          f"evaluating {prov['evaluated_subset']['cells']} cells")

    feat = build(df)
    res = run(feat, a.seed)
    (OUT / 'metrics.json').write_text(json.dumps(res, indent=2), encoding='utf-8')
    (OUT / 'REPORT.md').write_text(report(prov, res), encoding='utf-8')
    print(f"wrote {OUT / 'REPORT.md'}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
