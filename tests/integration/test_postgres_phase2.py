import os
from datetime import date
from pathlib import Path
from uuid import uuid4

import pytest

pytest.importorskip("alembic")
pytest.importorskip("psycopg")

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, insert, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from database.models import (
    Game, Player, PlayerGameStats, PlayerRating, RatingRun, Season,
    Team, TeamGame, TeamStint, UserAccount,
)
from database.stint_queries import get_stint_rating_sources
from database.watchlist import follow_player, list_followed_players, unfollow_player


# Apply real PostgreSQL migrations in a schema rolled back with the test.
@pytest.fixture
def postgres_session():
    url = os.environ.get("NFL_TEST_POSTGRES_URL")
    if not url:
        pytest.skip("Set NFL_TEST_POSTGRES_URL for PostgreSQL integration tests.")
    engine = create_engine(url)
    schema = f"phase2_test_{uuid4().hex}"
    try:
        with engine.connect() as connection:
            transaction = connection.begin()
            try:
                connection.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
                connection.exec_driver_sql(f'SET LOCAL search_path TO "{schema}"')
                config = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
                config.attributes["connection"] = connection
                command.upgrade(config, "head")
                assert "watchlist_entries" in inspect(connection).get_table_names(schema=schema)
                with Session(bind=connection, join_transaction_mode="create_savepoint") as session:
                    yield session
            finally:
                transaction.rollback()
    finally:
        engine.dispose()


# Reconcile one traded player, different stint ratings, and retry-safe watchlists.
def test_postgres_stints_ratings_and_watchlists(postgres_session):
    db = postgres_session
    player = "00-0030564"
    db.execute(insert(Player), [
        {"gsis_id": player, "display_name": "DeAndre Hopkins"},
        {"gsis_id": "test-player", "display_name": "Test Player"},
    ])
    db.execute(insert(Season), {"year": 2024})
    db.execute(insert(Team), [{"id": "TEN", "name": "Tennessee"}, {"id": "KC", "name": "Kansas City"}])
    db.execute(insert(UserAccount), [
        {"id": 1, "identity_issuer": "test", "identity_subject": "one"},
        {"id": 2, "identity_issuer": "test", "identity_subject": "two"},
    ])
    assert follow_player(db, 1, player)
    assert not follow_player(db, 1, player)
    assert list_followed_players(db, 2) == []

    trade_date = date(2024, 10, 24)
    db.execute(insert(TeamStint), [
        {"id": 1, "player_id": player, "team_id": "TEN", "season_year": 2024,
         "starts_on": date(2024, 9, 8), "ends_before": trade_date},
        {"id": 2, "player_id": player, "team_id": "KC", "season_year": 2024, "starts_on": trade_date},
    ])
    for game_id, game_date, week, team, yards in (
        ("ten-last", date(2024, 10, 20), 7, "TEN", -2),
        ("kc-first", date(2024, 10, 27), 8, "KC", 29),
    ):
        db.execute(insert(Game), {
            "id": game_id, "season_year": 2024, "game_date": game_date,
            "week": week, "season_type": "REG",
        })
        db.execute(insert(TeamGame), {"game_id": game_id, "team_id": team, "is_home": True})
        db.execute(insert(PlayerGameStats), {
            "player_id": player, "game_id": game_id, "team_id": team, "receiving_yards": yards,
        })

    with pytest.raises(IntegrityError) as error, db.begin_nested():
        db.execute(insert(PlayerGameStats), {
            "player_id": "test-player", "game_id": "kc-first", "team_id": "TEN",
        })
    assert error.value.orig.sqlstate == "23503"
    assert [r.receiving_yards for r in get_stint_rating_sources(db, player, 1).game_stats] == [-2]
    assert [r.receiving_yards for r in get_stint_rating_sources(db, player, 2).game_stats] == [29]

    db.execute(insert(RatingRun), {
        "id": "test-run", "season_year": 2024, "season_type": "REG",
        "data_through": date(2024, 10, 27), "input_digest": "test-source", "method": "test",
    })
    db.execute(insert(PlayerRating), [
        {"run_id": "test-run", "stint_id": 1, "rating_position": "WR", "raw": 3.98},
        {"run_id": "test-run", "stint_id": 2, "rating_position": "WR", "raw": 23.62},
    ])
    ratings = list(db.scalars(select(PlayerRating).order_by(PlayerRating.stint_id)))
    assert [float(rating.raw) for rating in ratings] == [3.98, 23.62]
    assert [p.gsis_id for p in list_followed_players(db, 1)] == [player]
    assert not unfollow_player(db, 2, player)
    assert follow_player(db, 2, player)
    assert unfollow_player(db, 1, player)
    assert [p.gsis_id for p in list_followed_players(db, 2)] == [player]
