"""Read both sides' game statistics for team-rating comparisons."""

from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from database.models import Game, TeamGame, TeamGameStats


# Return team and opponent records in game order without deriving rating metrics.
def get_team_rating_sources(
    session: Session, team_id: str, season_year: int, season_type: str = "REG"
) -> list[tuple[TeamGameStats, TeamGameStats]]:
    if season_type not in {"REG", "POST"}:
        raise ValueError(f"Unknown season type: {season_type}")
    opponent = aliased(TeamGameStats)
    query = (
        select(Game.id, TeamGameStats, opponent)
        .select_from(TeamGame)
        .join(Game, Game.id == TeamGame.game_id)
        .outerjoin(
            TeamGameStats,
            (TeamGameStats.game_id == Game.id) & (TeamGameStats.team_id == TeamGame.team_id),
        )
        .outerjoin(opponent, (opponent.game_id == Game.id) & (opponent.team_id != TeamGame.team_id))
        .where(
            TeamGame.team_id == team_id,
            Game.season_year == season_year,
            Game.season_type == season_type,
        )
        .order_by(Game.game_date, Game.id)
    )
    games = []
    for game_id, team_stats, opponent_stats in session.execute(query):
        if team_stats is None or opponent_stats is None:
            raise LookupError(f"Incomplete team stats for game {game_id}.")
        games.append((team_stats, opponent_stats))
    return games
