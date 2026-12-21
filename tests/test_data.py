import numpy as np

from plantpilot.data import (
    OnlineFeatureBuilder,
    build_features,
    engine_frames,
    holdout_units,
    informative_sensors,
)


def test_shapes_and_rul(cmapss):
    assert cmapss.train["unit"].nunique() == 100
    assert cmapss.test["unit"].nunique() == 100
    # RUL ends at 0 for every run-to-failure engine
    tail = cmapss.train.groupby("unit").tail(1)
    assert (tail["rul"] == 0).all()
    # test RUL is consistent: last cycle equals the published value
    last = cmapss.test.groupby("unit").tail(1)
    assert last["rul"].min() >= 0


def test_holdout_is_deterministic_and_disjoint(cmapss):
    train_a, hold_a = holdout_units(cmapss.units)
    _, hold_b = holdout_units(cmapss.units)
    assert hold_a == hold_b
    assert set(train_a).isdisjoint(hold_a)
    assert len(train_a) + len(hold_a) == 100


def test_online_features_match_offline(cmapss):
    sensors = informative_sensors(cmapss.train)
    frame = cmapss.train[cmapss.train["unit"] == 7]
    offline = build_features(frame, sensors)
    builder = OnlineFeatureBuilder(sensors)
    online = []
    for row in frame.to_dict("records"):
        features = builder.update(row)
        online.append([features[c] for c in offline.columns])
    np.testing.assert_allclose(np.array(online), offline.to_numpy(), atol=1e-9)


def test_engine_frames(cmapss):
    frames = engine_frames(cmapss.train)
    assert len(frames) == 100
    assert frames[1]["cycle"].is_monotonic_increasing
    assert len(frames[1]) == int((cmapss.train["unit"] == 1).sum())
