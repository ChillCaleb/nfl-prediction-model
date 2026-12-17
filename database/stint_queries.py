"""Queries for historical player stints in the relational schema."""

from dataclasses import dataclass
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from database.models import Game, PlayerGameSnaps, PlayerGameStats, PlayerTeamSeasonAdvanced, TeamStint


@dataclass(frozen=True, slots=True)
class StintGameStats:
    game_id: str
    game_date: date
    season_type: str
    team_id: str
    receptions: int | None
    receiving_yards: int | None
    receiving_tds: int | None


# Find a stint owned by the requested player.
def _get_stint(session: Session, player_id: str, stint_id: int) -> TeamStint:
    stint = session.get(TeamStint, stint_id)
    if stint is None or stint.player_id != player_id:
        raise LookupError(f"Stint {stint_id} not found for player {player_id}.")
    return stint


# Apply the same game selection to profile and rating-source reads.
def _stint_game_conditions(stint: TeamStint) -> list[ColumnElement[bool]]:
    conditions: list[ColumnElement[bool]] = [
        Game.season_year == stint.season_year, Game.game_date >= stint.starts_on,
    ]
    if stint.ends_before is not None:
        conditions.append(Game.game_date < stint.ends_before)
    return conditions


# Read one player's games within a specific team stint, in date order.
def get_player_stint_game_stats(
    session: Session, player_id: str, stint_id: int
) -> list[StintGameStats]:
    stint = _get_stint(session, player_id, stint_id)
    query = (
        select(
            Game.id,
            Game.game_date,
            Game.season_type,
            PlayerGameStats.team_id,
            PlayerGameStats.receptions,
            PlayerGameStats.receiving_yards,
            PlayerGameStats.receiving_tds,
        )
        .join(PlayerGameStats, PlayerGameStats.game_id == Game.id)
        .where(
            PlayerGameStats.player_id == player_id,
            PlayerGameStats.team_id == stint.team_id,
            *_stint_game_conditions(stint),
        )
        .order_by(Game.game_date, Game.id)
    )
    return [StintGameStats(*row) for row in session.execute(query)]


@dataclass(frozen=True, slots=True)
class StintRatingSources:
    game_stats: list[PlayerGameStats]
    game_snaps: list[PlayerGameSnaps]
    team_season_advanced: PlayerTeamSeasonAdvanced | None


# Keep game inputs separate from advanced data that is available only by team-season.
def get_stint_rating_sources(
    session: Session, player_id: str, stint_id: int, season_type: str = "REG"
) -> StintRatingSources:
    if season_type not in {"REG", "POST"}:
        raise ValueError(f"Unknown season type: {season_type}")
    stint = _get_stint(session, player_id, stint_id)
    game_filters = (*_stint_game_conditions(stint), Game.season_type == season_type)
    stats = select(PlayerGameStats).join(Game, Game.id == PlayerGameStats.game_id).where(
        PlayerGameStats.player_id == player_id,
        PlayerGameStats.team_id == stint.team_id,
        *game_filters,
    ).order_by(Game.game_date, Game.id)
    snaps = select(PlayerGameSnaps).join(Game, Game.id == PlayerGameSnaps.game_id).where(
        PlayerGameSnaps.player_id == player_id,
        PlayerGameSnaps.team_id == stint.team_id,
        *game_filters,
    ).order_by(Game.game_date, Game.id)

    advanced = None
    if season_type == "REG":
        stint_count = session.scalar(select(func.count()).select_from(TeamStint).where(
            TeamStint.player_id == player_id,
            TeamStint.team_id == stint.team_id,
            TeamStint.season_year == stint.season_year,
        ))
        if stint_count == 1:
            advanced = session.get(PlayerTeamSeasonAdvanced, (player_id, stint.team_id, stint.season_year))
    return StintRatingSources(
        game_stats=list(session.scalars(stats)),
        game_snaps=list(session.scalars(snaps)),
        team_season_advanced=advanced,
    )
