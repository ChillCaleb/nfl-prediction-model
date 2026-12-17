import pytest

from engine import predict


@pytest.fixture
def prediction_data(monkeypatch, ratings_db, schedule):
    monkeypatch.setattr(predict, "DB_PATH", str(ratings_db))
    monkeypatch.setattr(predict, "get_schedule_df", lambda: schedule.copy())


def test_team_rating_lookup_and_blend(prediction_data):
    assert predict.get_team_rating(" Baltimore Ravens ") == (80, 60)
    assert predict.calc_overall_rating("Baltimore Ravens") == pytest.approx(70)


@pytest.mark.parametrize("team,message", [("Unknown Team", "Unknown team alias"), ("Buffalo Bills", "No rating found")])
def test_missing_team_ratings_raise(prediction_data, team, message):
    with pytest.raises(ValueError, match=message):
        predict.get_team_rating(team)


@pytest.mark.parametrize("model_name", ["outperform", "logistic", "bayesian", "elo_expected"])
def test_season_counts_wins_and_losses(prediction_data, monkeypatch, capsys, model_name):
    # Force a reproducible draw while exercising the real model and DB lookup.
    monkeypatch.setattr(predict.np.random, "rand", lambda: 0.0)
    predict.simulate_season(model_name)
    output = capsys.readouterr().out
    lines = output.splitlines()
    for team in ["Baltimore Ravens", "Kansas City Chiefs", "San Francisco 49ers"]:
        row = next(line for line in lines if team in line)
        assert row.split()[-2:] == ["1", "1"]


def test_unknown_season_model_raises(prediction_data):
    with pytest.raises(ValueError, match="Unknown model"):
        predict.simulate_season("missing_model")
