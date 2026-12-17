"""Watchlist persistence. Authentication is handled by the caller."""

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from database.models import Player, WatchlistEntry


# Follow a player once per user, even if the request is retried.
def follow_player(session: Session, user_id: int, player_id: str) -> bool:
    query = (
        insert(WatchlistEntry)
        .values(user_id=user_id, player_id=player_id)
        .on_conflict_do_nothing(index_elements=[WatchlistEntry.user_id, WatchlistEntry.player_id])
        .returning(WatchlistEntry.player_id)
    )
    return session.scalar(query) is not None


# Remove only the watchlist entry owned by the supplied user.
def unfollow_player(session: Session, user_id: int, player_id: str) -> bool:
    query = delete(WatchlistEntry).where(
        WatchlistEntry.user_id == user_id, WatchlistEntry.player_id == player_id,
    ).returning(WatchlistEntry.player_id)
    return session.scalar(query) is not None


# List players on one user's watchlist independently of their team history.
def list_followed_players(session: Session, user_id: int) -> list[Player]:
    query = (
        select(Player)
        .join(WatchlistEntry, WatchlistEntry.player_id == Player.gsis_id)
        .where(WatchlistEntry.user_id == user_id)
        .order_by(Player.display_name, Player.gsis_id)
    )
    return list(session.scalars(query))
