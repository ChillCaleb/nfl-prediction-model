from datetime import date

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import create_engine, insert
from sqlalchemy.orm import Session

from database.models import (
    Base, Game, Player, PlayerGameSnaps, PlayerGameStats, PlayerTeamSeasonAdvanced,
    Season, Team, TeamGame, TeamGameStats, TeamStint,
)
from database.stint_queries import get_player_stint_game_stats, get_stint_rating_sources
from database.team_rating_sources import get_team_rating_sources


HOPKINS = "00-0030564"


# Seed isolated game rows around a trade and a later return to the same team.
@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.exec_driver_sql("PRAGMA foreign_keys = ON")
        Base.metadata.create_all(connection)

    with Session(engine) as db:
        db.execute(insert(Player), [{"gsis_id": HOPKINS, "display_name": "DeAndre Hopkins"}])
        db.execute(insert(Team), [
            {"id": "TEN", "name": "Tennessee Titans"},
            {"id": "KC", "name": "Kansas City Chiefs"},
        ])
        db.execute(insert(Season), [{"year": 2024}, {"year": 2025}])
        db.execute(insert(TeamStint), [
            {"id": 1, "player_id": HOPKINS, "team_id": "TEN", "season_year": 2024,
             "starts_on": date(2024, 9, 1), "ends_before": date(2024, 10, 24)},
            {"id": 2, "player_id": HOPKINS, "team_id": "KC", "season_year": 2024,
             "starts_on": date(2024, 10, 24), "ends_before": date(2024, 11, 20)},
            {"id": 3, "player_id": HOPKINS, "team_id": "TEN", "season_year": 2025,
             "starts_on": date(2025, 9, 1)},
            {"id": 4, "player_id": HOPKINS, "team_id": "TEN", "season_year": 2024,
             "starts_on": date(2024, 11, 20)},
        ])
        # Insert out of order to exercise the repository's explicit ordering.
        game_rows = [
            ("kc-late", date(2024, 11, 4), 10, "KC", None),
            ("kc-first", date(2024, 10, 27), 8, "KC", 29),
            ("ten-last", date(2024, 10, 20), 7, "TEN", -2),
            ("ten-at-end", date(2024, 10, 24), 8, "TEN", 100),
            ("ten-return", date(2024, 11, 24), 12, "TEN", 12),
            ("ten-next-season", date(2025, 1, 1), 1, "TEN", 100),
        ]
        for game_id, game_date, week, team_id, yards in game_rows:
            db.execute(insert(Game), {
                "id": game_id, "game_date": game_date, "week": week, "season_type": "REG",
                "season_year": 2025 if game_id == "ten-next-season" else 2024,
            })
            db.execute(insert(TeamGame), {"game_id": game_id, "team_id": team_id, "is_home": True})
            db.execute(insert(PlayerGameStats), {
                "player_id": HOPKINS, "game_id": game_id, "team_id": team_id,
                "receiving_yards": yards,
            })
        db.execute(insert(PlayerGameSnaps), {
            "player_id": HOPKINS, "game_id": "kc-first", "team_id": "KC", "offense_snaps": 25,
        })
        db.execute(insert(PlayerTeamSeasonAdvanced), [
            {"player_id": HOPKINS, "season_year": 2024, "team_id": "KC", "receiving_drop_rate": 0.017},
            {"player_id": HOPKINS, "season_year": 2024, "team_id": "TEN", "receiving_drop_rate": 0.048},
        ])
        db.commit()
        yield db

    engine.dispose()


# Keep team stints separate and preserve null stats and game ordering.
def test_player_game_stats_are_scoped_to_the_stint(session):
    tennessee = get_player_stint_game_stats(session, HOPKINS, 1)
    kansas_city = get_player_stint_game_stats(session, HOPKINS, 2)
    tennessee_return = get_player_stint_game_stats(session, HOPKINS, 4)
    assert [(row.game_id, row.receiving_yards) for row in tennessee] == [("ten-last", -2)]
    assert [(row.game_id, row.receiving_yards) for row in kansas_city] == [
        ("kc-first", 29), ("kc-late", None),
    ]
    assert [(row.game_id, row.receiving_yards) for row in tennessee_return] == [
        ("ten-return", 12),
    ]


# Distinguish a known stint with no games from a stint the player does not own.
def test_empty_and_unknown_stints(session):
    assert get_player_stint_game_stats(session, HOPKINS, 3) == []
    with pytest.raises(LookupError, match="Stint 999 not found"):
        get_player_stint_game_stats(session, HOPKINS, 999)
    with pytest.raises(LookupError, match="Stint 1 not found"):
        get_player_stint_game_stats(session, "00-0000000", 1)


# Avoid serving a whole team-season summary as a repeated team's single stint.
def test_rating_sources_keep_advanced_grain_and_season_type(session):
    sources = get_stint_rating_sources(session, HOPKINS, 2)
    assert [row.game_id for row in sources.game_stats] == ["kc-first", "kc-late"]
    assert [row.offense_snaps for row in sources.game_snaps] == [25]
    assert sources.team_season_advanced.receiving_drop_rate == pytest.approx(0.017)
    assert get_stint_rating_sources(session, HOPKINS, 2, "POST").team_season_advanced is None
    assert get_stint_rating_sources(session, HOPKINS, 1).team_season_advanced is None


# Require both game sides and return EPA in their respective team records.
def test_team_rating_sources_require_both_sides(session):
    session.execute(insert(TeamGame), {"game_id": "ten-next-season", "team_id": "KC", "is_home": False})
    session.execute(insert(TeamGameStats), {
        "game_id": "ten-next-season", "team_id": "TEN", "points_for": 14, "passing_epa": -3.25,
    })
    with pytest.raises(LookupError, match="ten-next-season"):
        get_team_rating_sources(session, "TEN", 2025)

    session.execute(insert(TeamGameStats), {
        "game_id": "ten-next-season", "team_id": "KC", "points_for": 21, "passing_epa": 4.5,
    })
    [(team, opponent)] = get_team_rating_sources(session, "TEN", 2025)
    assert (team.team_id, team.passing_epa) == ("TEN", -3.25)
    assert (opponent.team_id, opponent.passing_epa) == ("KC", 4.5)
