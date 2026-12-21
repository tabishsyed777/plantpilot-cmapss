"""Loader and feature engineering for the NASA C-MAPSS turbofan dataset.

The raw files are whitespace-separated, headerless text files with 26 columns:
unit, cycle, 3 operational settings and 21 sensor measurements.  Training
files contain run-to-failure trajectories; test files are truncated and come
with one RUL value per engine in ``RUL_FD001.txt``.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import config


@dataclass
class CMAPSSData:
    """One C-MAPSS subset, loaded and annotated with ground-truth RUL."""

    train: pd.DataFrame          # run-to-failure, ``rul`` = true RUL (uncapped)
    test: pd.DataFrame           # truncated trajectories, ``rul`` = true RUL
    subset: str = config.SUBSET

    @property
    def units(self) -> list[int]:
        return sorted(self.train["unit"].unique().tolist())


def _read_cmapss(path) -> pd.DataFrame:
    df = pd.read_csv(
        path,
        sep=r"\s+",
        header=None,
        names=config.COLUMNS,
        engine="python",
    )
    return df.dropna(axis=1, how="all")


def load_subset(subset: str = config.SUBSET, raw_dir=None) -> CMAPSSData:
    """Load train/test/RUL files for a subset (FD001..FD004)."""
    raw_dir = raw_dir or config.RAW_DIR
    train = _read_cmapss(raw_dir / f"train_{subset}.txt")
    test = _read_cmapss(raw_dir / f"test_{subset}.txt")
    rul_values = np.loadtxt(raw_dir / f"RUL_{subset}.txt", dtype=int)

    # Run-to-failure: RUL is simply cycles remaining in the trajectory.
    max_cycle = train.groupby("unit")["cycle"].transform("max")
    train["rul"] = (max_cycle - train["cycle"]).astype(int)

    # Truncated test trajectories: RUL at the last observed cycle is given,
    # every earlier cycle is that value plus the distance to the last cycle.
    last_cycle = test.groupby("unit")["cycle"].transform("max")
    base = test["unit"].map({i + 1: int(v) for i, v in enumerate(rul_values)})
    test["rul"] = base + (last_cycle - test["cycle"])

    return CMAPSSData(train=train, test=test, subset=subset)


def informative_sensors(df: pd.DataFrame, eps: float = 1e-8) -> list[str]:
    """Sensors that actually vary (C-MAPSS has several constant columns)."""
    return [c for c in config.SENSOR_COLS if float(df[c].std()) > eps]


def holdout_units(units: list[int], fraction: float = config.HOLDOUT_FRACTION,
                  seed: int = config.SEED) -> tuple[list[int], list[int]]:
    """Deterministically split engine ids into (train, holdout)."""
    units = sorted(units)
    rng = np.random.default_rng(seed)
    shuffled = rng.permutation(units)
    n_holdout = max(1, int(round(len(units) * fraction)))
    holdout = sorted(shuffled[:n_holdout].tolist())
    train = sorted(shuffled[n_holdout:].tolist())
    return train, holdout


def rolling_features(df: pd.DataFrame, sensors: list[str],
                     window: int = config.FEATURE_WINDOW) -> pd.DataFrame:
    """Raw sensor values plus rolling mean/std per engine (no cycle feature,
    so the model cannot memorise trajectory length)."""
    df = df.sort_values(["unit", "cycle"]).copy()
    grouped = df.groupby("unit", group_keys=False)
    out = df[["unit", "cycle"]].copy()
    for col in sensors:
        out[col] = df[col].to_numpy()
        out[f"{col}_mean{window}"] = grouped[col].transform(
            lambda s: s.rolling(window, min_periods=1).mean()
        )
        out[f"{col}_std{window}"] = grouped[col].transform(
            lambda s: s.rolling(window, min_periods=1).std().fillna(0.0)
        )
    return out


def feature_columns(sensors: list[str], window: int = config.FEATURE_WINDOW) -> list[str]:
    cols: list[str] = []
    for s in sensors:
        cols += [s, f"{s}_mean{window}", f"{s}_std{window}"]
    return cols


def build_features(df: pd.DataFrame, sensors: list[str],
                   window: int = config.FEATURE_WINDOW) -> pd.DataFrame:
    """Return the feature frame with the same row index as ``df``."""
    feats = rolling_features(df, sensors, window)
    return feats[feature_columns(sensors, window)]


def engine_frames(df: pd.DataFrame) -> dict[int, pd.DataFrame]:
    """Split a dataframe into per-engine frames, sorted by cycle."""
    return {
        int(unit): frame.sort_values("cycle").reset_index(drop=True)
        for unit, frame in df.groupby("unit")
    }


class OnlineFeatureBuilder:
    """Streaming equivalent of :func:`rolling_features` for one engine.

    Keeps a bounded deque per sensor and reproduces pandas' rolling
    mean / sample-std (``ddof=1``, ``min_periods=1``) exactly, so a model
    trained offline sees identical inputs during replay.
    """

    def __init__(self, sensors: list[str], window: int = config.FEATURE_WINDOW):
        from collections import deque

        self.sensors = list(sensors)
        self.window = window
        self._buffers = {s: deque(maxlen=window) for s in self.sensors}

    def update(self, row: dict) -> dict[str, float]:
        feats: dict[str, float] = {}
        for s in self.sensors:
            self._buffers[s].append(float(row[s]))
            arr = np.fromiter(self._buffers[s], dtype=float)
            feats[s] = float(arr[-1])
            feats[f"{s}_mean{self.window}"] = float(arr.mean())
            feats[f"{s}_std{self.window}"] = (
                float(arr.std(ddof=1)) if len(arr) > 1 else 0.0
            )
        return feats

    def as_vector(self, row: dict, feature_names: list[str]) -> np.ndarray:
        feats = self.update(row)
        return np.array([[feats[c] for c in feature_names]], dtype=float)
