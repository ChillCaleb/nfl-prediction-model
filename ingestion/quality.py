"""Weekly import checks. Dataframes are validation copies only."""

from collections import defaultdict
from dataclasses import dataclass

from sqlalchemy import select, text

from database.models import (
    Game, PlayerGameSnaps, PlayerGameStats, TeamGame, TeamGameStats, TeamStint, WeeklyRoster,
)



@dataclass(frozen=True)
class SnapCorrection:
    game_id: str
    team: str
    original_pfr: str
    corrected_pfr: str
    evidence: str


# Only add reviewed, game-specific source corrections here. Never change the crosswalk.
APPROVED_SNAP_CORRECTIONS: tuple[SnapCorrection, ...] = ()


def snap_identity(row, corrections, report):
    source = row["pfr_player_id"]
    for change in corrections:
        if (row["game_id"], row["team"], source) == (change.game_id, change.team, change.original_pfr):
            if not change.evidence.strip() or change.corrected_pfr == source:
                raise ValueError("Invalid snap correction")
            report["corrections"].append(vars(change))
            return change.corrected_pfr
    return source


def validate_batches(batches, season, week):
    import pandas as pd
    import pandera.pandas as pa

    tables = dict(batches)
    for model, rows in batches:
        if not rows:
            raise ValueError(f"Empty batch: {model.__tablename__}")
        keys = [column.name for column in model.__table__.primary_key]
        fields = {key: pa.Column(nullable=False) for key in keys}
        for field in ("team_id", "source_position", "status", "display_name"):
            if field in model.__table__.columns:
                fields[field] = pa.Column(str, pa.Check.str_length(min_value=1),
                                          nullable=model.__table__.c[field].nullable)
        for field in ("offense_snaps", "defense_snaps", "special_teams_snaps", "points_for"):
            if field in rows[0]:
                fields[field] = pa.Column(int, pa.Check.ge(0))
        if model in (Game, WeeklyRoster):
            fields["season_year"] = pa.Column(int, pa.Check.eq(season))
            fields["week"] = pa.Column(int, pa.Check.eq(week))
        if model is Game:
            fields["season_type"] = pa.Column(str, pa.Check.eq("REG"))
        if model is PlayerGameStats:
            # Passing yards and other signed metrics can legitimately be negative.
            for field in ("passing_attempts", "passing_completions", "targets", "receptions"):
                fields[field] = pa.Column(checks=pa.Check.ge(0), nullable=True)
        try:
            pa.DataFrameSchema(fields, unique=keys).validate(pd.DataFrame(rows), lazy=True)
        except pa.errors.SchemaErrors as exc:
            raise ValueError(f"Invalid {model.__tablename__}: {exc.failure_cases.head(5).to_dict('records')}") from exc

    if WeeklyRoster in tables:
        roster = {r["player_id"]: r["team_id"] for r in tables[WeeklyRoster]}
        for model in (PlayerGameStats, PlayerGameSnaps):
            for row in tables.get(model, []):
                if roster.get(row["player_id"]) != row["team_id"]:
                    raise ValueError(f"Roster mismatch: {row['game_id']} {row['player_id']} {row['team_id']}")


def check_refresh(connection, batches, season, week):
    """Compare only feeds requested for this regular-season week before any upsert."""
    tables = dict(batches)
    if connection.dialect.name == "postgresql":
        connection.execute(text("SELECT pg_advisory_xact_lock(:season, :week)"), {"season": season, "week": week})
    games = {r["id"]: r["game_date"] for r in tables[Game]}
    existing = set(connection.scalars(select(Game.id).where(
        Game.season_year == season, Game.week == week, Game.season_type == "REG"
    )))
    if existing - games.keys():
        raise ValueError("Refresh omits stored games")
    moved = connection.scalar(select(Game.id).where(
        Game.id.in_(games), (Game.season_year != season) | (Game.week != week) | (Game.season_type != "REG")
    ))
    if moved:
        raise ValueError(f"Game already belongs to a different period: {moved}")
    for model in (TeamGame, TeamGameStats, PlayerGameStats, PlayerGameSnaps, WeeklyRoster):
        if model not in tables:
            continue
        table = model.__table__
        keys = [c.name for c in table.primary_key]
        if model is TeamGame:
            keys.append("is_home")
        query = select(table)
        if model is WeeklyRoster:
            query = query.where(model.season_year == season, model.week == week)
        else:
            query = query.where(model.game_id.in_(games))
        incoming = {tuple(row[k] for k in keys): row for row in tables[model]}
        missing = set()
        for previous in connection.execute(query).mappings():
            key = tuple(previous[k] for k in keys)
            if key not in incoming:
                missing.add(key)
                continue
            for field, value in incoming[key].items():
                if value is None and previous[field] is not None:
                    raise ValueError(f"Refresh clears {table.name}.{field} for {key}")
        if missing:
            raise ValueError(f"Refresh omits {len(missing)} stored {table.name} keys: {min(missing)}")

    stints = defaultdict(list)
    for stint in connection.execute(select(TeamStint.__table__).where(TeamStint.season_year == season)):
        stints[stint.player_id].append(stint)
    for model in (PlayerGameStats, PlayerGameSnaps):
        for row in tables.get(model, []):
            player = row["player_id"]
            day = games[row["game_id"]]
            if player not in stints:
                continue
            active = [s.team_id for s in stints[player]
                      if s.starts_on <= day and (s.ends_before is None or day < s.ends_before)]
            if active != [row["team_id"]]:
                raise ValueError(f"Review stint boundary: {row['game_id']} {player} {row['team_id']}")
