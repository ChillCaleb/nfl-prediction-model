"""Regression checks against copies of the checked-in application data."""
import hashlib
import runpy
import shutil
from pathlib import Path

import numpy as np
import pytest
from streamlit.testing.v1 import AppTest

from services import frontend_services as services
from engine import player_injection
from engine import predict
from engine.probability import MODEL_REGISTRY


@pytest.fixture
def snapshot(tmp_path, monkeypatch):
    sources = {
        "RATING_DB": services.RATING_DB,
        "PLAYER_DB": services.PLAYER_DB,
        "SCHEDULE_CSV": services.SCHEDULE_CSV,
        "MODEL_PATH": services.MODEL_PATH,
    }
    for name, source in sources.items():
        monkeypatch.setattr(services, name, shutil.copy2(source, tmp_path / source.name))
    monkeypatch.setattr(player_injection, "DB_PATH", services.RATING_DB)
    monkeypatch.setattr(player_injection, "PLAYER_DB", services.PLAYER_DB)
    monkeypatch.setattr(predict, "DB_PATH", services.RATING_DB)
    monkeypatch.setattr(predict, "get_schedule_df", lambda: services.pd.read_csv(services.SCHEDULE_CSV))
    monkeypatch.setattr(services, "get_groq_api_keys", lambda: [])
    loaders = (
        services.load_team_ratings,
        services.load_player_ratings,
        services.load_player_stat_tables,
        services._load_team_vectors,
        services._load_rf_model,
    )
    for loader in loaders:
        loader.cache_clear()
    yield
    for loader in loaders:
        loader.cache_clear()


def test_player_and_team_views(snapshot):
    matches = services.search_players("lamar jackson", team="ravens")
    assert matches[["player", "team", "pos"]].values.tolist() == [
        ["Lamar Jackson", "ravens", "QB"],
    ]
    profile = services.get_player_profile("Lamar Jackson", "ravens")
    assert profile["ratings"]["raw"].tolist() == [107.62]
    assert set(profile["stat_rows"]) == {
        "passing", "advanced_passing", "rushing_and_receiving",
        "advanced_rushing", "defense", "snap_counts",
    }
    team = services.get_team_profile("Baltimore Ravens")
    assert team["offense"]["total"] == pytest.approx(63.770681615569956, abs=1e-12)
    assert team["defense"]["total"] == pytest.approx(66.01115773990125, abs=1e-12)
    assert services.get_position_room("ravens", "QB")["summary"] == {
        "players": 2, "avg_rating": 53.81, "top_rating": 107.62,
    }


def test_derrick_henry_rating(snapshot):
    ratings = services.get_player_profile("Derrick Henry", "ravens")["ratings"]
    assert ratings[["pos", "raw", "normalized"]].values.tolist() == [
        ["RB", 114.39, 100.0],
    ]


def test_short_player_prompt_uses_current_rating(snapshot, monkeypatch):
    def fake_groq(prompt, *, temperature):
        assert prompt.startswith("Summarize NFL player Derrick Henry")
        assert "two short paragraphs" in prompt
        assert "# Model ratings" in prompt
        assert "raw: 114.39" in prompt
        assert "normalized: 100.0" in prompt
        return "Sample scouting summary."

    monkeypatch.setattr(services, "_call_groq", fake_groq)
    services.generate_player_ai_summary.cache_clear()
    try:
        profile = services.get_player_profile("Derrick Henry", "ravens", include_ai=True)
        assert profile["ai_blurb"] == "Sample scouting summary."
    finally:
        services.generate_player_ai_summary.cache_clear()


def test_matchup_predictions(snapshot):
    ratings = services.simulate_rating_matchup("ravens", "chiefs")
    assert ratings["winner"] == "ravens"
    assert ratings["probability_a"] == pytest.approx(0.9874445614042943, abs=1e-12)
    model = services.simulate_ml_matchup("ravens", "chiefs")
    assert model["winner"] == "chiefs"
    assert model["confidence"] == pytest.approx(0.504655654970375, abs=1e-12)


def test_seeded_season(snapshot):
    standings, games = services.simulate_single_season(seed=42)
    actual = hashlib.sha256()
    for frame in (standings, games):
        actual.update(frame.to_csv(index=False, float_format="%.10f").encode())
    assert actual.hexdigest() == "caa04db41a290dfb906583091bc2d857f04efccf4ffd9a18be126c47a4069e41"


def test_main_cli(snapshot, monkeypatch, capsys):
    calls = []
    simulate = predict.simulate_season

    def record_simulation(model_name):
        calls.append(model_name)
        return simulate(model_name=model_name)

    random_state = np.random.get_state()
    try:
        np.random.seed(42)
        monkeypatch.setattr(predict, "simulate_season", record_simulation)
        runpy.run_module("app.main", run_name="__main__")
    finally:
        np.random.set_state(random_state)
    assert calls == list(MODEL_REGISTRY)
    output = capsys.readouterr().out
    assert "Starting Full Model Comparison Simulation Suite..." in output


def test_streamlit_workspace_routes(snapshot):
    app_path = Path(services.ROOT_DIR) / "app" / "streamlit_app.py"
    app = AppTest.from_file(str(app_path), default_timeout=30).run()
    assert not app.exception
    assert "Teams" in [title.value for title in app.title]
    for page in ("Matchup Lab", "Season Simulator", "Data Browser"):
        app.sidebar.radio[0].set_value(page).run()
        assert not app.exception
        assert page in [title.value for title in app.title]

    app.query_params["view"] = "player"
    app.query_params["player"] = "Derrick Henry"
    app.query_params["team"] = "ravens"
    app.sidebar.radio[0].set_value("Teams").run()
    assert not app.exception
    assert "Derrick Henry" in [title.value for title in app.title]
    metrics = {metric.label: metric.value for metric in app.metric}
    assert metrics["Rating"] == "114.4"
    assert metrics["Normalized"] == "100.0"
