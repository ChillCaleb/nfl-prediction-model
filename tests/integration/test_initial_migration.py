import pytest

pytest.importorskip("alembic")

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text


# Exercise both migration directions on a disposable database.
def test_initial_migration_matches_the_model_schema(tmp_path, monkeypatch):
    database_url = f"sqlite:///{tmp_path / 'migration.db'}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = Config("alembic.ini")
    engine = create_engine(database_url)
    try:
        command.upgrade(config, "head")
        command.check(config)
        assert set(inspect(engine).get_table_names()) == {
            "alembic_version",
            "games",
            "player_game_snaps",
            "player_game_stats",
            "player_ratings",
            "player_team_season_advanced",
            "players",
            "rating_runs",
            "seasons",
            "team_games",
            "team_game_stats",
            "team_ratings",
            "team_stints",
            "teams",
            "user_accounts",
            "watchlist_entries",
        }

        command.downgrade(config, "base")
        assert inspect(engine).get_table_names() == ["alembic_version"]
    finally:
        engine.dispose()


# Preserve existing stats on upgrade and preserve missing values as NULL.
def test_weekly_inputs_migration_preserves_existing_game_rows(tmp_path, monkeypatch):
    database_url = f"sqlite:///{tmp_path / 'weekly-inputs.db'}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = Config("alembic.ini")
    engine = create_engine(database_url)
    try:
        command.upgrade(config, "0001_player_stints")
        with engine.begin() as connection:
            connection.execute(text("INSERT INTO players (gsis_id, display_name) VALUES ('p1', 'Player')"))
            connection.execute(text("INSERT INTO teams (id, name) VALUES ('TEN', 'Tennessee')"))
            connection.execute(text("INSERT INTO seasons (year) VALUES (2024)"))
            connection.execute(text("""
                INSERT INTO games (id, season_year, game_date, week, season_type)
                VALUES ('game1', 2024, '2024-10-20', 7, 'REG')
            """))
            connection.execute(text("""
                INSERT INTO team_games (game_id, team_id, is_home) VALUES ('game1', 'TEN', TRUE)
            """))
            connection.execute(text("""
                INSERT INTO player_game_stats (player_id, game_id, team_id, receptions)
                VALUES ('p1', 'game1', 'TEN', 1)
            """))

        command.upgrade(config, "head")
        with engine.connect() as connection:
            row = connection.execute(
                text("SELECT receptions, targets, defensive_sacks FROM player_game_stats")
            ).one()
            assert tuple(row) == (1, None, None)

        command.downgrade(config, "0001_player_stints")
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT receptions FROM player_game_stats")) == 1
            assert "targets" not in {column["name"] for column in inspect(connection).get_columns("player_game_stats")}
    finally:
        engine.dispose()
