"""Shared state for the incident-handling graph."""

from __future__ import annotations

import operator
from typing import Annotated, TypedDict


class IncidentState(TypedDict, total=False):
    # input
    incident_id: str
    engine_id: int
    cycle: int
    severity: str
    rul_pred: float
    sensor_window: list[dict]
    drifted_sensors: list[str]
    anomaly_score: float

    # monitor
    monitor: dict

    # diagnosis
    sensor_ranking: list[dict]
    retrieved: list[dict]
    fault_modes: list[dict]
    claims: list[dict]
    top_fault: dict

    # parts
    part_id: str
    part_check: dict
    part_note: str

    # planning
    plan: dict

    # safety / approval / action
    recommendation: dict
    policy: dict
    approval: dict
    work_order: dict
    pending_work_order_id: str | None

    # bookkeeping
    events: Annotated[list[dict], operator.add]
    errors: Annotated[list[str], operator.add]


def event(agent: str, status: str, summary: str, **payload) -> dict:
    return {
        "agent": agent,
        "status": status,
        "summary": summary,
        "payload": payload,
    }
