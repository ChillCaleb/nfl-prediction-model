import pandas as pd
import pytest

from engine import probability as models


@pytest.mark.parametrize("value,mean,std,expected", [(12, 10, 2, 1), (8, 10, 2, -1), (12, 10, 0, 0)])
def test_z_score(value, mean, std, expected):
    assert models.z_score(value, mean, std) == pytest.approx(expected)


@pytest.mark.parametrize("value,expected", [(0, 0.5), (1, 0.841344746), (-1, 0.158655254)])
def test_normal_cdf(value, expected):
    assert models.normal_cdf(value) == pytest.approx(expected)


def test_outperform_probability_handles_equal_and_stronger_teams():
    series = pd.Series([40, 50, 60])
    assert models.outperform_probability(50, 50, series) == pytest.approx(0.5)
    assert models.outperform_probability(60, 40, series) > 0.5
    assert models.outperform_probability(50, 50, pd.Series([50, 50])) == pytest.approx(0.5)


@pytest.mark.parametrize("difference", [-24, 0, 24])
def test_logistic_probabilities_are_complementary(difference):
    probability = models.logistic_win_probability(difference)
    assert 0 < probability < 1
    assert probability + models.logistic_win_probability(-difference) == pytest.approx(1)


def test_logistic_accepts_custom_coefficients():
    assert models.logistic_win_probability(10, b0=-2, b1=0.2) == pytest.approx(0.5)


@pytest.mark.parametrize("evidence,expected", [(0.5, 0.8), (0, 0)])
def test_bayesian_update(evidence, expected):
    assert models.bayesian_update(0.5, 0.8, evidence) == pytest.approx(expected)


def test_elo_expected_and_updates():
    assert models.elo_expected(1500, 1500) == pytest.approx(0.5)
    assert models.elo_expected(1900, 1500) == pytest.approx(10 / 11)
    assert models.elo_update(1500, 1500, outcome=1) == pytest.approx(1510)
    assert models.elo_update(1500, 1500, outcome=0) == pytest.approx(1490)
