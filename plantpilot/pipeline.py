"""Streaming detection pipeline: replay message -> features -> RUL/drift -> incident."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .data import OnlineFeatureBuilder, build_features
from .detect import Incident, IncidentDetector
from .drift import DriftModel, DriftReading, EngineDriftTracker
from .model import RULModel
from .replay import SensorMessage
from .store import Store


@dataclass
class EngineRuntime:
    features: OnlineFeatureBuilder
    drift: EngineDriftTracker
    last_rul: float = 125.0
    last_drift: DriftReading | None = None
    cycles: int = 0
    incidents: int = 0


class DetectionPipeline:
    """Consumes sensor messages and raises deterministic incidents."""

    def __init__(self, model: RULModel, drift_model: DriftModel,
                 detector: IncidentDetector | None = None,
                 store: Store | None = None, run_id: str | None = None):
        self.model = model
        self.drift_model = drift_model
        self.detector = detector or IncidentDetector()
        self.store = store
        self.run_id = run_id or "run"
        self._runtimes: dict[int, EngineRuntime] = {}
        self._primed: dict[int, dict] = {}

    def prime(self, engine_id: int, frame) -> None:
        """Batch-score a recorded engine trajectory before replaying it.

        Rolling features only look backwards, so batch scoring is
        mathematically identical to online scoring (covered by tests) but
        avoids thousands of single-row sklearn calls.  The drift tracker still
        runs cycle by cycle from these precomputed scores.
        """
        features = build_features(frame, self.model.sensors)
        rul = self.model.predict(features)
        rows = frame[self.drift_model.sensors].to_numpy(dtype=float)
        raw, norm = self.drift_model.score_batch(rows)
        self._primed[engine_id] = {"rul": rul, "raw": raw, "norm": norm}

    def runtime(self, engine_id: int) -> EngineRuntime:
        if engine_id not in self._runtimes:
            self._runtimes[engine_id] = EngineRuntime(
                features=OnlineFeatureBuilder(self.model.sensors),
                drift=EngineDriftTracker(self.drift_model),
            )
        return self._runtimes[engine_id]

    def process(self, message: SensorMessage) -> Incident | None:
        runtime = self.runtime(message.engine_id)
        runtime.cycles += 1

        primed = self._primed.get(message.engine_id)
        anomaly = None
        if primed is not None:
            idx = min(max(message.cycle - 1, 0), len(primed["rul"]) - 1)
            rul_pred = float(primed["rul"][idx])
            anomaly = (float(primed["raw"][idx]), float(primed["norm"][idx]))
        else:
            features = runtime.features.update(message.sensors)
            X = np.array([[features[c] for c in self.model.feature_names]], dtype=float)
            rul_pred = float(self.model.predict(X)[0])

        drift = runtime.drift.update(message.cycle, message.sensors, anomaly=anomaly)
        self.detector.observe(message.engine_id, message.cycle, message.sensors)
        incident = self.detector.evaluate(
            message.engine_id, message.cycle, rul_pred, drift
        )

        runtime.last_rul = rul_pred
        runtime.last_drift = drift
        if incident is not None:
            runtime.incidents += 1

        if self.store is not None:
            self.store.insert_telemetry(
                self.run_id, message.engine_id, message.cycle, message.ts,
                message.sensors, rul_pred, drift.anomaly_score,
            )
            if incident is not None:
                self.store.record_incident(self.run_id, incident, ts=message.ts)

        return incident

    def state(self) -> dict[int, dict]:
        return {
            engine_id: {
                "rul": round(rt.last_rul, 2),
                "cycles": rt.cycles,
                "incidents": rt.incidents,
                "drifted": rt.last_drift.drifted if rt.last_drift else [],
                "anomaly": round(rt.last_drift.anomaly_score, 3) if rt.last_drift else 0.0,
                "persistence": rt.last_drift.persistence if rt.last_drift else 0,
            }
            for engine_id, rt in self._runtimes.items()
        }
