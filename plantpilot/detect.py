"""Incident detection: turn per-cycle RUL and drift signals into incidents.

Deterministic rules (no LLM in the loop):

* RUL rule     -- predicted RUL <= ``RUL_ALERT_THRESHOLD``;
* drift rule   -- at least ``DRIFT_MIN_SENSORS`` sensors outside 3 sigma for
                  ``DRIFT_PERSISTENCE`` consecutive cycles *and* the Isolation
                  Forest flags the current row;
* criticality  -- critical when RUL <= ``RUL_CRITICAL_THRESHOLD`` or both
                  rules fire together.

A per-engine cooldown prevents incident storms while an engine degrades.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

from . import config
from .drift import DriftReading


@dataclass
class Incident:
    incident_id: str
    engine_id: int
    cycle: int
    severity: str                 # warning | critical
    reasons: list[str]
    rul_pred: float
    drifted_sensors: list[str]
    anomaly_score: float
    window: list[dict] = field(default_factory=list)   # last N raw sensor rows

    def as_dict(self) -> dict:
        return {
            "incident_id": self.incident_id,
            "engine_id": self.engine_id,
            "cycle": self.cycle,
            "severity": self.severity,
            "reasons": self.reasons,
            "rul_pred": round(self.rul_pred, 2),
            "drifted_sensors": self.drifted_sensors,
            "anomaly_score": round(self.anomaly_score, 4),
            "window_cycles": len(self.window),
        }


class IncidentDetector:
    """Streaming incident detector with per-engine cooldown and windows."""

    def __init__(self, window_cycles: int = config.SENSOR_WINDOW_CYCLES,
                 cooldown: int = config.INCIDENT_COOLDOWN_CYCLES):
        self.window_cycles = window_cycles
        self.cooldown = cooldown
        self._windows: dict[int, deque] = {}
        self._last_incident_cycle: dict[int, int] = {}
        self._counters: dict[int, int] = {}

    def observe(self, engine_id: int, cycle: int, row: dict) -> None:
        """Record a sensor row into the engine's rolling window."""
        window = self._windows.setdefault(engine_id, deque(maxlen=self.window_cycles))
        window.append({"cycle": cycle, **{k: float(v) for k, v in row.items()
                                          if k not in ("unit", "cycle")}})

    def evaluate(self, engine_id: int, cycle: int, rul_pred: float,
                 drift: DriftReading) -> Incident | None:
        rul_alert = rul_pred <= config.RUL_ALERT_THRESHOLD
        drift_alert = drift.persistent and drift.anomaly_flag
        if not (rul_alert or drift_alert):
            return None

        last = self._last_incident_cycle.get(engine_id)
        if last is not None and cycle - last < self.cooldown:
            return None

        reasons: list[str] = []
        if rul_alert:
            reasons.append(f"predicted RUL {rul_pred:.1f} <= {config.RUL_ALERT_THRESHOLD}")
        if drift_alert:
            reasons.append(
                f"{len(drift.drifted)} sensors drifted for {drift.persistence} cycles "
                f"({', '.join(drift.drifted[:4])}{'...' if len(drift.drifted) > 4 else ''})"
            )

        critical = (rul_pred <= config.RUL_CRITICAL_THRESHOLD) or (rul_alert and drift_alert)
        self._counters[engine_id] = self._counters.get(engine_id, 0) + 1
        incident = Incident(
            incident_id=f"INC-{engine_id:03d}-{cycle:04d}",
            engine_id=engine_id,
            cycle=cycle,
            severity="critical" if critical else "warning",
            reasons=reasons,
            rul_pred=float(rul_pred),
            drifted_sensors=list(drift.drifted),
            anomaly_score=float(drift.anomaly_score),
            window=list(self._windows.get(engine_id, [])),
        )
        self._last_incident_cycle[engine_id] = cycle
        return incident
