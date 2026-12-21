from plantpilot.detect import IncidentDetector
from plantpilot.drift import DriftReading


def reading(cycle: int, persistent: bool = True, anomaly: bool = True,
            drifted=("s3", "s7")) -> DriftReading:
    return DriftReading(
        cycle=cycle,
        z_scores={"s3": 4.2, "s7": -3.5},
        drifted=list(drifted),
        anomaly_score=0.9,
        anomaly_flag=anomaly,
        persistence=8 if persistent else 0,
        persistent=persistent,
    )


def test_rul_incident_and_cooldown():
    detector = IncidentDetector(cooldown=30)
    first = detector.evaluate(1, 100, 35.0, reading(100, persistent=False, anomaly=False))
    assert first is not None and first.severity == "warning"
    # same engine inside the cooldown -> suppressed
    assert detector.evaluate(1, 110, 35.0, reading(110)) is None
    # a different engine is independent
    assert detector.evaluate(2, 110, 35.0, reading(110)) is not None


def test_low_rul_is_critical():
    detector = IncidentDetector()
    incident = detector.evaluate(1, 100, 10.0, reading(100, persistent=False, anomaly=False))
    assert incident.severity == "critical"


def test_drift_needs_anomaly_and_persistence():
    detector = IncidentDetector()
    assert detector.evaluate(1, 100, 100.0, reading(100, persistent=False)) is None
    assert detector.evaluate(1, 100, 100.0, reading(100, anomaly=False)) is None
    incident = detector.evaluate(1, 100, 100.0, reading(100))
    assert incident is not None
    assert any("drifted" in reason for reason in incident.reasons)


def test_window_attached():
    detector = IncidentDetector(window_cycles=3)
    for cycle in range(1, 6):
        detector.observe(1, cycle, {"s3": 1.0 * cycle, "s7": 2.0})
    incident = detector.evaluate(1, 5, 20.0, reading(5))
    assert len(incident.window) == 3
    assert incident.window[-1]["cycle"] == 5
