import pandas as pd
import pytest

from services import frontend_services as services


@pytest.fixture
def service_data(monkeypatch, ratings_db, schedule, tmp_path):
    monkeypatch.setattr(services, "RATING_DB", ratings_db)
    csv_path = tmp_path / "schedule.csv"
    schedule.to_csv(csv_path, index=False)
    monkeypatch.setattr(services, "SCHEDULE_CSV", csv_path)
    services.load_team_ratings.cache_clear()
    yield
    services.load_team_ratings.cache_clear()


@pytest.mark.parametrize("name,expected", [(" RAVENS ", "ravens"), ("Baltimore Ravens", "ravens"), ("San Francisco 49ers", "49ers")])
def test_normalize_team(name, expected):
    assert services.normalize_team(name) == expected


def test_unknown_team_raises():
    with pytest.raises(ValueError, match="Unknown team"):
        services.normalize_team("Unknown Team")


@pytest.mark.parametrize("value,expected", [(0, 0.005), (1, 0.995), (0.5, 0.5)])
def test_probability_display_bounds(value, expected):
    assert services.bound_probability(value) == pytest.approx(expected)


def test_probability_formatting():
    assert services.format_probability(0) == "0.5%"
    assert services.format_probability(1) == "99.5%"
    assert services.format_probability(0.12345, precision=2) == "12.35%"


def test_team_profile_uses_temporary_ratings(service_data):
    profile = services.get_team_profile("Baltimore Ravens")
    assert profile["display"] == "Baltimore Ravens"
    assert profile["overall_sum"] == pytest.approx(140)
    assert profile["overall_blend"] == pytest.approx(70)


@pytest.mark.parametrize("model", ["outperform", "logistic", "bayesian", "elo_expected"])
def test_single_season_is_reproducible_and_balanced(service_data, model):
    standings, games = services.simulate_single_season(model, seed=42)
    repeat_standings, repeat_games = services.simulate_single_season(model, seed=42)
    pd.testing.assert_frame_equal(standings, repeat_standings)
    pd.testing.assert_frame_equal(games, repeat_games)
    assert len(games) == 3
    assert standings["Wins"].sum() == standings["Losses"].sum() == 3
    assert (standings["Wins"] + standings["Losses"]).tolist() == [2, 2, 2]


def test_many_seasons_aggregates_all_runs(service_data):
    result = services.simulate_many_seasons("logistic", runs=3, seed=42)
    assert len(result["all_standings"]) == 9
    assert result["all_standings"]["Run"].nunique() == 3
    assert result["summary"]["avg_wins"].sum() == pytest.approx(3, abs=0.02)
    assert result["summary"]["first_place_rate"].sum() == pytest.approx(100, abs=0.2)


def test_unknown_season_model_raises(service_data):
    with pytest.raises(ValueError, match="Unknown model"):
        services.simulate_single_season("missing_model", seed=42)
