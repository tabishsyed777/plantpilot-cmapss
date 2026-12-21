"""Remaining-useful-life regressor and the metrics used to grade it.

Model: scikit-learn's histogram gradient boosting -- a strong tabular learner
that trains in seconds on C-MAPSS FD001.  The LSTM alternative is deliberately
not shipped to keep the project dependency-light; the interface below accepts
any estimator with ``fit``/``predict``.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import joblib
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor

from . import config


# --------------------------------------------------------------------------
# Metrics
# --------------------------------------------------------------------------
def rmse(y_true, y_pred) -> float:
    y_true = np.asarray(y_true, dtype=float)
    y_pred = np.asarray(y_pred, dtype=float)
    return float(np.sqrt(np.mean((y_true - y_pred) ** 2)))


def mae(y_true, y_pred) -> float:
    y_true = np.asarray(y_true, dtype=float)
    y_pred = np.asarray(y_pred, dtype=float)
    return float(np.mean(np.abs(y_true - y_pred)))


def nasa_score(y_true, y_pred) -> float:
    """NASA C-MAPSS scoring function.

    Late predictions (RUL over-estimated, i.e. ``pred > true``) are penalised
    more heavily than early ones, because a late prediction means an engine is
    kept in service when it should have been pulled.
    """
    y_true = np.asarray(y_true, dtype=float)
    y_pred = np.asarray(y_pred, dtype=float)
    d = y_pred - y_true
    score = np.where(d < 0, np.exp(-d / 13.0) - 1.0, np.exp(d / 10.0) - 1.0)
    return float(np.sum(score))


@dataclass
class Metrics:
    n: int
    rmse: float
    mae: float
    nasa_score: float

    @classmethod
    def compute(cls, y_true, y_pred) -> Metrics:
        return cls(
            n=len(np.asarray(y_true)),
            rmse=rmse(y_true, y_pred),
            mae=mae(y_true, y_pred),
            nasa_score=nasa_score(y_true, y_pred),
        )

    def as_dict(self) -> dict:
        return asdict(self)


# --------------------------------------------------------------------------
# Model
# --------------------------------------------------------------------------
DEFAULT_PARAMS = dict(
    max_iter=500,
    learning_rate=0.05,
    max_leaf_nodes=31,
    min_samples_leaf=20,
    l2_regularization=1.0,
    early_stopping=True,
    validation_fraction=0.15,
    n_iter_no_change=30,
    random_state=config.SEED,
)


class RULModel:
    """Thin wrapper adding feature-name bookkeeping, clipping and persistence."""

    def __init__(self, params: dict | None = None):
        self.params = {**DEFAULT_PARAMS, **(params or {})}
        self.estimator = HistGradientBoostingRegressor(**self.params)
        self.feature_names: list[str] = []
        self.sensors: list[str] = []

    def fit(self, X, y, feature_names: list[str] | None = None,
            sensors: list[str] | None = None) -> RULModel:
        self.feature_names = list(feature_names or getattr(X, "columns", []))
        self.sensors = list(sensors or [])
        self.estimator.fit(np.asarray(X), np.asarray(y))
        return self

    def predict(self, X) -> np.ndarray:
        pred = self.estimator.predict(np.asarray(X))
        # RUL cannot be negative; cap the upper end at the training target cap
        # so the health display stays in a sane range.
        return np.clip(pred, 0.0, config.RUL_CAP)

    def predict_one(self, row: dict) -> float:
        X = np.array([[row[c] for c in self.feature_names]], dtype=float)
        return float(self.predict(X)[0])

    def save(self, path=None) -> None:
        path = path or config.RUL_MODEL_PATH
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump({"params": self.params, "feature_names": self.feature_names,
                     "sensors": self.sensors, "estimator": self.estimator}, path)

    @classmethod
    def load(cls, path=None) -> RULModel:
        path = path or config.RUL_MODEL_PATH
        payload = joblib.load(path)
        model = cls(payload["params"])
        model.estimator = payload["estimator"]
        model.feature_names = payload["feature_names"]
        model.sensors = payload.get("sensors", [])
        return model
