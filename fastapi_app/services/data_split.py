"""
Four-way split for uploaded datasets: train / validation / promotion holdout / final test.

The promotion gate only sees the holdout; the final test is only reported. The
strategy depends on what the file contains:

  temporal          usable timestamps: later rows never train a model that is
                    scored on earlier ones, and one timestamp is never divided.
                    With enough cells, some cells are also kept out of
                    everything except a separate "unseen cells" score.
  group             cells but no usable timestamps: every cell is in one slice only.
  stratified_random neither. Rows may be correlated, so scores can be optimistic.
"""

from typing import Dict, Optional

import numpy as np
import pandas as pd

SLICES = ("train", "val", "promotion", "test")
FRACTIONS = (0.55, 0.15, 0.15, 0.15)
MIN_CELLS_FOR_UNSEEN = 10
TIME_NAMES = ("timestamp", "time", "datetime", "date")
CELL_NAMES = ("cell_id", "cell_name", "cell")


def find_column(df: pd.DataFrame, names) -> Optional[str]:
    lowered = {str(c).strip().lower(): c for c in df.columns}
    return next((lowered[n] for n in names if n in lowered), None)


def _by_cuts(order: np.ndarray, cuts) -> Dict[str, np.ndarray]:
    return dict(zip(SLICES, np.split(order, cuts)))


def temporal(times: pd.Series, cells: Optional[pd.Series], seed: int) -> Dict[str, np.ndarray]:
    stamps = pd.to_datetime(times, errors="coerce", utc=True)
    if stamps.isna().any():
        raise ValueError(f"{int(stamps.isna().sum())} rows have no readable timestamp")
    values = stamps.astype("int64").to_numpy()
    if len(np.unique(values)) < len(SLICES):
        raise ValueError("too few distinct timestamps")
    edges = np.quantile(values, np.cumsum(FRACTIONS)[:-1], method="higher")
    period = np.searchsorted(edges, values, side="right")
    parts = {name: np.flatnonzero(period == i) for i, name in enumerate(SLICES)}
    if cells is not None and cells.nunique() >= MIN_CELLS_FOR_UNSEEN:
        names = np.sort(cells.astype(str).unique())
        reserved = np.random.default_rng(seed).choice(names, max(1, int(len(names) * 0.15)), replace=False)
        unseen = cells.astype(str).isin(reserved).to_numpy()
        last = parts["test"]
        parts = {name: rows[~unseen[rows]] for name, rows in parts.items()}
        parts["unseen_cells"] = last[unseen[last]]
    return parts


def group(cells: pd.Series, seed: int) -> Dict[str, np.ndarray]:
    codes, names = pd.factorize(cells.astype(str))
    if len(names) < len(SLICES):
        raise ValueError("fewer than 4 cells")
    order = np.random.default_rng(seed).permutation(len(names))
    rows_before = np.cumsum(np.bincount(codes)[order]) - np.bincount(codes)[order]
    slot = np.searchsorted(np.cumsum(FRACTIONS)[:-1] * len(codes), rows_before, side="right")
    slice_of_cell = np.empty(len(names), dtype=int)
    slice_of_cell[order] = slot
    return {name: np.flatnonzero(slice_of_cell[codes] == i) for i, name in enumerate(SLICES)}


def stratified_random(y: pd.Series, seed: int) -> Dict[str, np.ndarray]:
    parts = {name: [] for name in SLICES}
    rng = np.random.default_rng(seed)
    for label in np.unique(y):
        rows = rng.permutation(np.flatnonzero(y.to_numpy() == label))
        for name, chunk in _by_cuts(rows, (np.cumsum(FRACTIONS)[:-1] * len(rows)).round().astype(int)).items():
            parts[name].append(chunk)
    return {name: np.sort(np.concatenate(chunks)) for name, chunks in parts.items()}


def split_dataset(y: pd.Series, times: Optional[pd.Series] = None,
                  cells: Optional[pd.Series] = None, seed: int = 42) -> dict:
    """
    Returns {"strategy", "skipped": {strategy: reason}, "parts": {slice: row positions}}
    for the strictest strategy whose four slices all contain both classes.
    """
    skipped = {}
    options = (("temporal", times is not None, lambda: temporal(times, cells, seed)),
               ("group", cells is not None, lambda: group(cells, seed)),
               ("stratified_random", True, lambda: stratified_random(y, seed)))
    for strategy, available, build in options:
        if not available:
            skipped[strategy] = "no such column in the file"
            continue
        try:
            parts = build()
            single = [n for n in SLICES if y.iloc[parts[n]].nunique() < 2]
            if single:
                raise ValueError(f"only one class in: {', '.join(single)}")
            return {"strategy": strategy, "skipped": skipped, "parts": parts}
        except (ValueError, TypeError, OverflowError) as e:
            skipped[strategy] = str(e)[:150]
    raise ValueError(f"The data cannot be split into {len(SLICES)} slices with both classes: {skipped}")
