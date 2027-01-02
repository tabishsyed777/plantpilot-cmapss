from plantpilot.policy import PolicyEngine


def test_critical_asset_and_invalid_estimates():
    engine = PolicyEngine(["monitor"], critical_asset=True)
    assert engine.evaluate({"action": "monitor", "critical_asset": False}).requires_approval
    assert not PolicyEngine([]).evaluate({"action": "monitor"}).allowed
    for value in (float("nan"), float("inf"), -1, "unknown"):
        assert not engine.evaluate({"action": "monitor", "rul": value}).allowed
