from plantpilot.data import engine_frames
from plantpilot.injection import FaultInjector, InjectionConfig
from plantpilot.replay import InProcessBus, ReplaySimulator


def test_replay_round_robin_and_bus(cmapss):
    frames = engine_frames(cmapss.train)
    simulator = ReplaySimulator({3: frames[3], 5: frames[5]}, max_cycles=10)
    messages = list(simulator.messages())
    assert len(messages) == 20
    assert [m.engine_id for m in messages[:4]] == [3, 5, 3, 5]
    assert messages[0].cycle == 1
    assert set(messages[0].sensors)  # sensor payload present

    bus = InProcessBus()
    for message in messages:
        bus.publish(message)
    bus.close()
    assert len(list(bus.subscribe())) == 20


def test_dropped_messages_are_counted(cmapss):
    frames = engine_frames(cmapss.train)
    injector = FaultInjector(InjectionConfig(
        drop_rate=0.5, tool_delay_seconds=(0.0, 0.0), tool_failure_rate=0.0,
    ))
    simulator = ReplaySimulator({3: frames[3]}, drop_fn=injector.should_drop,
                                max_cycles=100)
    messages = list(simulator.messages())
    assert len(messages) < 100
    assert simulator.stats.dropped == 100 - len(messages)


def test_tool_retry_recovers():
    from plantpilot.injection import ToolUnavailable, retry

    attempts = {"n": 0}

    def flaky():
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise ToolUnavailable("try again")
        return "ok"

    value, error = retry(flaky, attempts=3)
    assert value == "ok" and error is None


def test_primed_pipeline_matches_online(cmapss):
    """Batch priming must produce the same decisions as cycle-by-cycle scoring."""
    import pytest

    from plantpilot.data import build_features, informative_sensors
    from plantpilot.drift import fit_drift_model
    from plantpilot.model import RULModel
    from plantpilot.pipeline import DetectionPipeline

    sensors = informative_sensors(cmapss.train)
    train = cmapss.train[cmapss.train["unit"] <= 10]
    features = build_features(train, sensors)
    model = RULModel({"max_iter": 30, "early_stopping": False}).fit(
        features, train["rul"].clip(upper=125), list(features.columns), sensors)
    drift = fit_drift_model(train, sensors)
    frame = cmapss.train[cmapss.train["unit"] == 11]

    online = DetectionPipeline(model, drift)
    primed = DetectionPipeline(model, drift)
    primed.prime(11, frame)
    for message in ReplaySimulator({11: frame}, max_cycles=30).messages():
        a = online.process(message)
        b = primed.process(message)
        assert (a.incident_id if a else None) == (b.incident_id if b else None)
        assert online.runtime(11).last_rul == pytest.approx(
            primed.runtime(11).last_rul, abs=1e-6)
