import numpy as np

from plantpilot.model import Metrics, mae, nasa_score, rmse


def test_rmse_and_mae():
    assert rmse([1, 2], [1, 2]) == 0.0
    assert rmse([0, 0], [3, 4]) == np.sqrt(12.5)
    assert mae([0, 0], [3, 4]) == 3.5


def test_nasa_score_asymmetry():
    assert nasa_score([50], [50]) == 0.0
    # late prediction (over-estimating RUL) is penalised more than early
    late = nasa_score([50], [60])
    early = nasa_score([50], [40])
    assert late > early > 0
    assert np.isclose(late, np.exp(10 / 10) - 1)
    assert np.isclose(early, np.exp(10 / 13) - 1)


def test_metrics_dataclass():
    m = Metrics.compute([10, 20], [12, 18])
    assert m.n == 2
    assert m.rmse == 2.0
    assert m.as_dict()["mae"] == 2.0
