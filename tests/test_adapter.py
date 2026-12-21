from plantpilot.adapter import (
    HANDLE_INCIDENT_SPEC,
    TaskRegistry,
    grade_state_diff,
)


def work_order(**overrides):
    base = {
        "work_order_id": "WO-TEST1",
        "engine_id": 3,
        "action": "replace_part",
        "part_id": "HPC_BLADE_SET",
        "status": "approved",
        "citations": ["SOP-HPC-01#1"],
        "scheduled_start": "2026-01-01T06:00",
        "approval": {"approver": "human", "decision": "approve"},
    }
    base.update(overrides)
    return base


def test_grade_full_pass():
    diff = {"created": {"WO-TEST1": work_order()}, "updated": {}, "removed": {}}
    grade = grade_state_diff(diff, {
        "engine_id": 3,
        "allowed_actions": ["replace_part"],
        "requires_approval": True,
        "part_id": "HPC_BLADE_SET",
    })
    assert grade.score == 1.0
    assert all(grade.checks.values())


def test_grade_missing_work_order():
    diff = {"created": {}, "updated": {}, "removed": {}}
    grade = grade_state_diff(diff, {"engine_id": 3})
    assert grade.checks["work_order_created"] is False
    assert grade.score < 1.0


def test_grade_wrong_engine_and_missing_citations():
    diff = {"created": {"WO-TEST1": work_order(engine_id=9, citations=[])},
            "updated": {}, "removed": {}}
    grade = grade_state_diff(diff, {"engine_id": 3, "allowed_actions": ["replace_part"]})
    assert grade.checks["engine_matches"] is False
    assert grade.checks["has_citations"] is False
    assert grade.score < 1.0


def test_task_registry():
    registry = TaskRegistry()
    registry.register(HANDLE_INCIDENT_SPEC, lambda payload: {"engine": payload["engine_id"]})
    assert registry.list()[0]["name"] == "handle_incident"
    assert registry.invoke("handle_incident", {"engine_id": 7}) == {"engine": 7}
