"""Sensor-drift and anomaly scoring.

Two complementary signals:

* a **rolling z-score** per sensor against a healthy baseline, counting how
  many sensors are drifting and for how many consecutive cycles;
* an **Isolation Forest** trained on healthy rows, flagging multivariate
  outliers that single-sensor z-scores can miss.

The detector is causal: it only ever looks at the current and past cycles.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

from . import config


@dataclass
class DriftReading:
    cycle: int
    z_scores: dict[str, float]
    drifted: list[str]
    anomaly_score: float
    anomaly_flag: bool
    persistence: int
    persistent: bool

    @property
    def drift_ratio(self) -> float:
        return len(self.drifted) / max(1, len(self.z_scores))

    def as_dict(self) -> dict:
        return {
            "cycle": self.cycle,
            "drifted": self.drifted,
            "anomaly_score": round(self.anomaly_score, 4),
            "anomaly_flag": self.anomaly_flag,
            "persistence": self.persistence,
            "persistent": self.persistent,
            "z_scores": {k: round(v, 2) for k, v in self.z_scores.items() if abs(v) > 2},
        }


@dataclass
class DriftModel:
    """Trained baseline statistics + Isolation Forest (shared across engines)."""

    sensors: list[str]
    baseline_mean: dict[str, float]
    baseline_std: dict[str, float]
    iso: IsolationForest
    iso_threshold: float
    iso_min: float
    iso_max: float

    def score_raw(self, row: dict) -> float:
        x = np.array([[row[s] for s in self.sensors]], dtype=float)
        return -float(self.iso.score_samples(x)[0])

    def score_batch(self, rows: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Vectorised anomaly scores: ``(raw, normalised)`` for many rows."""
        raw = -self.iso.score_samples(np.asarray(rows, dtype=float))
        span = max(1e-9, self.iso_max - self.iso_min)
        return raw, np.clip((raw - self.iso_min) / span, 0.0, 1.0)

    def score_row(self, row: dict) -> float:
        raw = self.score_raw(row)
        span = max(1e-9, self.iso_max - self.iso_min)
        return float(np.clip((raw - self.iso_min) / span, 0.0, 1.0))

    def is_anomalous(self, row: dict) -> bool:
        return self.score_raw(row) >= self.iso_threshold

    def save(self, path=None) -> None:
        path = path or config.DRIFT_MODEL_PATH
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(self, path)

    @classmethod
    def load(cls, path=None) -> DriftModel:
        return joblib.load(path or config.DRIFT_MODEL_PATH)


def fit_drift_model(train_df: pd.DataFrame, sensors: list[str],
                    healthy_rul: int = 100, seed: int = config.SEED) -> DriftModel:
    """Fit baseline mean/std and Isolation Forest on healthy rows only."""
    healthy = train_df[train_df["rul"] >= healthy_rul]
    if healthy.empty:
        healthy = train_df
    values = healthy[sensors].to_numpy(dtype=float)
    mean = values.mean(axis=0)
    std = np.maximum(values.std(axis=0), 1e-6)
    iso = IsolationForest(
        n_estimators=200, contamination="auto", random_state=seed, n_jobs=1
    ).fit(values)
    scores = -iso.score_samples(values)
    threshold = float(np.quantile(scores, config.ANOMALY_QUANTILE))
    return DriftModel(
        sensors=list(sensors),
        baseline_mean=dict(zip(sensors, mean.tolist())),
        baseline_std=dict(zip(sensors, std.tolist())),
        iso=iso,
        iso_threshold=threshold,
        iso_min=float(scores.min()),
        iso_max=float(scores.max()),
    )


class EngineDriftTracker:
    """Per-engine streaming state: rolling window + persistence streak."""

    def __init__(self, model: DriftModel, window: int = config.DRIFT_WINDOW):
        self.model = model
        self.window = window
        self._buffers: dict[str, deque] = {s: deque(maxlen=window) for s in model.sensors}
        self._streak = 0
        self._last_reading: DriftReading | None = None

    def update(self, cycle: int, row: dict,
               anomaly: tuple[float, float] | None = None) -> DriftReading:
        for s in self.model.sensors:
            self._buffers[s].append(float(row[s]))

        z: dict[str, float] = {}
        for s in self.model.sensors:
            buf = self._buffers[s]
            value = float(np.mean(buf))
            z[s] = (value - self.model.baseline_mean[s]) / self.model.baseline_std[s]
        drifted = [s for s, value in z.items() if abs(value) >= config.DRIFT_Z_THRESHOLD]

        if len(drifted) >= config.DRIFT_MIN_SENSORS:
            self._streak += 1
        else:
            self._streak = 0

        if anomaly is None:
            raw_anomaly = self.model.score_raw(row)
            anomaly_score = self.model.score_row(row)
        else:
            raw_anomaly, anomaly_score = anomaly
        reading = DriftReading(
            cycle=cycle,
            z_scores=z,
            drifted=drifted,
            anomaly_score=float(anomaly_score),
            anomaly_flag=raw_anomaly >= self.model.iso_threshold,
            persistence=self._streak,
            persistent=self._streak >= config.DRIFT_PERSISTENCE,
        )
        self._last_reading = reading
        return reading
