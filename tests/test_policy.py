from plantpilot.policy import PolicyEngine


def recommendation(**overrides):
    base = {
        "action": "replace_part",
        "part_id": "HPC_BLADE_SET",
        "citations": ["SOP-HPC-01#1"],
        "severity": "warning",
        "rul": 40.0,
        "part": {"part_id": "HPC_BLADE_SET", "in_stock": True, "lead_time_days": 0},
        "critical_asset": False,
    }
    base.update(overrides)
    return base


def test_clean_recommendation_allowed_but_gated():
    result = PolicyEngine().evaluate(recommendation(), {})
    assert result.allowed
    assert result.requires_approval
    assert result.violations == []


def test_missing_citation_blocks():
    result = PolicyEngine().evaluate(recommendation(citations=[]), {})
    assert not result.allowed
    assert [v.code for v in result.violations] == ["POL-002"]


def test_unknown_action_blocks():
    result = PolicyEngine().evaluate(recommendation(action="self_destruct"), {})
    assert not result.allowed
    assert any(v.code == "POL-001" for v in result.violations)


def test_out_of_stock_part_blocks_replacement():
    result = PolicyEngine().evaluate(
        recommendation(part={
            "part_id": "HPC_BLADE_SET", "in_stock": False,
            "lead_time_days": 21, "alternate_in_stock": False,
        }),
        {"max_wait_hours": 48},
    )
    assert not result.allowed
    assert any(v.code == "POL-004" for v in result.violations)


def test_out_of_stock_with_alternate_is_allowed():
    result = PolicyEngine().evaluate(
        recommendation(part={
            "part_id": "HPC_BLADE_SET", "in_stock": False,
            "lead_time_days": 21, "alternate_in_stock": True,
        }),
        {"max_wait_hours": 48},
    )
    assert result.allowed


def test_low_rul_cannot_be_ignored():
    result = PolicyEngine().evaluate(
        recommendation(action="no_action", rul=5.0), {}
    )
    assert not result.allowed
    assert any(v.code == "POL-005" for v in result.violations)


def test_inspection_is_allowed_when_part_missing():
    result = PolicyEngine().evaluate(
        recommendation(action="inspect_engine", part_id=None, part={}), {}
    )
    assert result.allowed
