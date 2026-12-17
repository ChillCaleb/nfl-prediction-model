"""Store the 2024 regular-season raw trial in development PostgreSQL."""

from collections import Counter, defaultdict
from hashlib import sha256
from json import dumps
from os import environ

from pandas import DataFrame
from sqlalchemy import create_engine, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from database.models import Game, PlayerRating, RatingRun, TeamRating, TeamStint
from database.stint_queries import get_stint_rating_sources
from services.shadow_ratings import (
    RatingInputsUnavailable, calculate_shadow_player_rating, offensive_line_inputs,
)
from Legacy_Files.Ratings.Offense.ol import rate_ol


METHOD = "nflverse-2024-player-and-ol-raw-v1"


def _row(record):
    if record is not None:
        return {column.name: getattr(record, column.name) for column in record.__table__.columns}
    return None


def _encode(value) -> bytes:
    return dumps(value, sort_keys=True, default=str).encode()


def store_trial(session: Session) -> tuple[str, Counter, Counter]:
    through = session.scalar(select(func.max(Game.game_date)).where(
        Game.season_year == 2024, Game.season_type == "REG",
    ))
    if through is None:
        raise ValueError("2024 regular-season games must be imported first")
    digest = sha256(_encode(through))
    stints = session.scalars(select(TeamStint).where(TeamStint.season_year == 2024).order_by(TeamStint.id))
    rows = []
    skipped = Counter()
    team_inputs = defaultdict(list)
    for stint in stints:
        sources = get_stint_rating_sources(session, stint.player_id, stint.id)
        digest.update(_encode([
            _row(stint), list(map(_row, sources.game_stats)), list(map(_row, sources.game_snaps)),
            _row(sources.team_season_advanced),
        ]))
        team_inputs[stint.team_id].append(offensive_line_inputs(sources))
        try:
            rating = calculate_shadow_player_rating(sources)
        except RatingInputsUnavailable as exc:
            skipped[str(exc)] += 1
            continue
        rows.append(dict(stint_id=stint.id, rating_position=rating.position,
                         raw=rating.raw, archetype=rating.archetype))

    if not rows:
        raise ValueError("No eligible ratings in the imported 2024 data")
    team_rows = []
    for team_id, inputs in sorted(team_inputs.items()):
        sack_rates, yards_before_contact, first_downs = zip(*inputs)
        passing = [rate for rate in sack_rates if rate is not None]
        rushing = [yards for yards in yards_before_contact if yards is not None]
        if passing and rushing:
            raw = rate_ol(DataFrame({"Sk%": passing}), DataFrame({"YBC/Att": rushing}),
                          DataFrame({"Rushing - 1D": first_downs}))
            team_rows.append(dict(team_id=team_id, offensive_line=raw))

    input_digest = digest.hexdigest()
    run_id = sha256(_encode([METHOD, input_digest, rows, team_rows])).hexdigest()
    created = session.scalar(insert(RatingRun).values(
        id=run_id, season_year=2024, season_type="REG", data_through=through,
        input_digest=input_digest, method=METHOD,
    ).on_conflict_do_nothing(index_elements=[RatingRun.id]).returning(RatingRun.id))
    if created:
        session.execute(insert(PlayerRating), [dict(row, run_id=run_id) for row in rows])
        if team_rows:
            session.execute(insert(TeamRating), [dict(row, run_id=run_id) for row in team_rows])
    else:
        stored = session.scalar(select(func.count()).select_from(PlayerRating).where(PlayerRating.run_id == run_id))
        stored_teams = session.scalar(select(func.count()).select_from(TeamRating).where(TeamRating.run_id == run_id))
        if stored_teams != len(team_rows):
            raise ValueError(f"Stored rating run {run_id} has an unexpected team count")
        if stored != len(rows):
            raise ValueError(f"Stored rating run {run_id} has {stored} rows, expected {len(rows)}")
    print(f"Rated {len(team_rows)} offensive-line units")
    return run_id, Counter(row["rating_position"] for row in rows), skipped


def main() -> None:
    engine = create_engine(environ["DATABASE_URL"], isolation_level="REPEATABLE READ")
    try:
        with Session(engine) as session, session.begin():
            run_id, rated, skipped = store_trial(session)
    finally:
        engine.dispose()
    print(f"Run {run_id}")
    print(f"Rated {sum(rated.values())}: {dict(sorted(rated.items()))}")
    print(f"Skipped {sum(skipped.values())}: {dict(sorted(skipped.items()))}")


if __name__ == "__main__":
    main()
