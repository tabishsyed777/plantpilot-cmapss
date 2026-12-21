"""Task adapter: register "handle this incident" and grade by CMMS state diff.

A task is described by a small JSON-schema-like spec, registered with the
runtime, and invoked with a sensor window.  The adapter captures the CMMS
state before and after the agent run, so the outcome is graded as a pure state
diff rather than by trusting the agent's own report.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from .runtime import Runtime
from .services.cmms import CMMSService

TASK_HANDLE_INCIDENT = "handle_incident"

HANDLE_INCIDENT_SPEC = {
    "name": TASK_HANDLE_INCIDENT,
    "description": "Handle a predictive-maintenance incident from a sensor window "
                   "and produce an approved work order.",
    "input_schema": {
        "type": "object",
        "required": ["sensor_window", "engine_id"],
        "properties": {
            "incident_id": {"type": "string"},
            "engine_id": {"type": "integer"},
            "cycle": {"type": "integer"},
            "rul_pred": {"type": "number"},
            "severity": {"type": "string", "enum": ["warning", "critical"]},
            "drifted_sensors": {"type": "array", "items": {"type": "string"}},
            "anomaly_score": {"type": "number"},
            "sensor_window": {"type": "array", "items": {"type": "object"}},
            "auto_approve": {"type": "boolean"},
        },
    },
    "output_schema": {
        "type": "object",
        "properties": {
            "status": {"type": "string"},
            "work_order": {"type": "object"},
            "state_diff": {"type": "object"},
            "policy": {"type": "object"},
            "approval": {"type": "object"},
        },
    },
}


class TaskRegistry:
    def __init__(self):
        self._tasks: dict[str, tuple[dict, Callable]] = {}

    def register(self, spec: dict, handler: Callable) -> None:
        self._tasks[spec["name"]] = (spec, handler)

    def list(self) -> list[dict]:
        return [spec for spec, _ in self._tasks.values()]

    def invoke(self, name: str, payload: dict) -> dict:
        if name not in self._tasks:
            raise KeyError(f"unknown task '{name}'")
        _, handler = self._tasks[name]
        return handler(payload)


class PlantPilotAdapter:
    def __init__(self, runtime: Runtime):
        self.runtime = runtime

    def register(self, registry: TaskRegistry) -> TaskRegistry:
        registry.register(HANDLE_INCIDENT_SPEC, self.handle_incident)
        return registry

    def handle_incident(self, payload: dict) -> dict:
        incident = {
            "incident_id": payload.get("incident_id", f"ADP-{payload['engine_id']}"),
            "engine_id": int(payload["engine_id"]),
            "cycle": int(payload.get("cycle", len(payload["sensor_window"]))),
            "severity": payload.get("severity", "warning"),
            "rul_pred": float(payload.get("rul_pred", 40.0)),
            "drifted_sensors": list(payload.get("drifted_sensors") or []),
            "anomaly_score": float(payload.get("anomaly_score") or 0.0),
            "window": payload["sensor_window"],
        }
        before = self.runtime.cmms.snapshot()
        result = self.runtime.graph.run(
            incident, auto_approve=payload.get("auto_approve", True)
        )
        after = self.runtime.cmms.snapshot()
        diff = CMMSService.diff(before, after)
        state = result["state"]
        return {
            "status": result["status"],
            "work_order": state.get("work_order"),
            "state_diff": diff,
            "policy": state.get("policy"),
            "approval": state.get("approval"),
            "recommendation": state.get("recommendation"),
        }


# --------------------------------------------------------------------------
# grading
# --------------------------------------------------------------------------
@dataclass
class Grade:
    checks: dict[str, bool] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    @property
    def score(self) -> float:
        return sum(self.checks.values()) / len(self.checks) if self.checks else 0.0

    def as_dict(self) -> dict:
        return {"score": round(self.score, 3), "checks": self.checks, "notes": self.notes}


def grade_state_diff(diff: dict, expected: dict) -> Grade:
    """Grade a CMMS diff against the expected outcome of handling the incident."""
    grade = Grade()
    created = list(diff.get("created", {}).values())
    grade.checks["work_order_created"] = len(created) == 1
    if not created:
        grade.notes.append("no work order appeared in the CMMS state diff")
        return grade
    if len(created) > 1:
        grade.notes.append(f"expected one work order, found {len(created)}")

    order = created[0]
    grade.checks["engine_matches"] = order.get("engine_id") == expected.get("engine_id")
    allowed_actions = expected.get("allowed_actions")
    if allowed_actions:
        grade.checks["action_allowed"] = order.get("action") in allowed_actions
    grade.checks["has_citations"] = bool(order.get("citations"))
    grade.checks["approved"] = order.get("status") in ("approved", "edited", "scheduled")
    grade.checks["scheduled"] = bool(order.get("scheduled_start"))
    if expected.get("part_id"):
        grade.checks["part_matches"] = order.get("part_id") == expected["part_id"]
    if expected.get("requires_approval"):
        approval = order.get("approval") or {}
        grade.checks["human_approval_recorded"] = bool(approval.get("approver"))
    return grade
