"""Training orchestration: split engines, fit the RUL regressor, report metrics.

Two evaluations are produced:

* **official test set** -- the truncated C-MAPSS test trajectories, scored at
  the last observed cycle against the published RUL values (comparable with
  literature numbers);
* **held-out run-to-failure engines** -- engines removed from training and
  replayed to failure, which is what the detection evaluation needs.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import config
from .data import CMAPSSData, build_features, holdout_units, informative_sensors
from .model import Metrics, RULModel


@dataclass
class TrainingReport:
    sensors: list[str]
    train_units: list[int]
    holdout_units: list[int]
    metrics_test: Metrics
    metrics_holdout_trajectory: Metrics
    model_path: str = ""
    extra: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "sensors": self.sensors,
            "train_units": self.train_units,
            "holdout_units": self.holdout_units,
            "metrics_test": self.metrics_test.as_dict(),
            "metrics_holdout_trajectory": self.metrics_holdout_trajectory.as_dict(),
            "model_path": self.model_path,
            **self.extra,
        }


def _capped_target(df: pd.DataFrame, cap: int = config.RUL_CAP) -> np.ndarray:
    return df["rul"].clip(upper=cap).to_numpy(dtype=float)


def train_rul_model(data: CMAPSSData, holdout_fraction: float = config.HOLDOUT_FRACTION,
                    seed: int = config.SEED, save: bool = True) -> tuple[RULModel, TrainingReport]:
    """Fit on a subset of engines and evaluate on test set + held-out engines."""
    sensors = informative_sensors(data.train)
    train_units, holdout = holdout_units(data.units, holdout_fraction, seed)
    train_df = data.train[data.train["unit"].isin(train_units)]
    holdout_df = data.train[data.train["unit"].isin(holdout)]

    X_train = build_features(train_df, sensors)
    y_train = _capped_target(train_df)
    model = RULModel().fit(X_train, y_train, feature_names=list(X_train.columns),
                           sensors=sensors)

    # --- official test set: last cycle of each engine ----------------------
    test_feats = build_features(data.test, sensors)
    last_idx = data.test.groupby("unit")["cycle"].idxmax()
    last_rows = test_feats.loc[last_idx]
    y_test = data.test.loc[last_idx, "rul"].to_numpy(dtype=float)
    metrics_test = Metrics.compute(y_test, model.predict(last_rows))

    # --- held-out run-to-failure engines: evaluate where RUL <= cap -------
    holdout_feats = build_features(holdout_df, sensors)
    mask = holdout_df["rul"].to_numpy() <= config.RUL_CAP
    metrics_holdout = Metrics.compute(
        holdout_df.loc[mask, "rul"].to_numpy(dtype=float),
        model.predict(holdout_feats.loc[mask]),
    )

    if save:
        model.save()
        config.ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
        (config.ARTIFACTS_DIR / "training_report.json").write_text(
            __import__("json").dumps(
                TrainingReport(
                    sensors=sensors, train_units=train_units, holdout_units=holdout,
                    metrics_test=metrics_test,
                    metrics_holdout_trajectory=metrics_holdout,
                    model_path=str(config.RUL_MODEL_PATH),
                ).as_dict(),
                indent=2,
            )
        )

    report = TrainingReport(
        sensors=sensors,
        train_units=train_units,
        holdout_units=holdout,
        metrics_test=metrics_test,
        metrics_holdout_trajectory=metrics_holdout,
        model_path=str(config.RUL_MODEL_PATH),
    )
    return model, report


def trajectory_predictions(model: RULModel, df: pd.DataFrame,
                           sensors: list[str]) -> pd.DataFrame:
    """Per-cycle RUL predictions for a set of engines (used by evaluation)."""
    feats = build_features(df, sensors)
    out = df[["unit", "cycle", "rul"]].copy().reset_index(drop=True)
    out["rul_pred"] = model.predict(feats)
    return out


def rul_health_band(rul: float) -> str:
    if rul <= config.RUL_CRITICAL_THRESHOLD:
        return "critical"
    if rul <= config.RUL_ALERT_THRESHOLD:
        return "warning"
    return "healthy"
