"""Archive and import one completed regular-season week of nflverse player stats."""

import argparse
import csv
import gzip
import logging
import os
import re
from datetime import date
from decimal import Decimal
from hashlib import sha256
from io import StringIO
from urllib.request import urlopen

from sqlalchemy import create_engine, or_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import URL

from database.models import Game, Player, PlayerGameStats, Season, Team, TeamGame


PLAYER_URL = "https://github.com/nflverse/nflverse-data/releases/download/stats_player/"
GAMES_URL = "https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv"
MAX_DOWNLOAD = 32 * 1024 * 1024
LOG = logging.getLogger(__name__)
METRICS = {
    "passing_attempts": "attempts",
    "passing_completions": "completions",
    "passing_yards": "passing_yards",
    "passing_touchdowns": "passing_tds",
    "interceptions_thrown": "passing_interceptions",
    "passing_first_downs": "passing_first_downs",
    "sacks_suffered": "sacks_suffered",
    "rushing_yards": "rushing_yards",
    "rushing_attempts": "carries",
    "rushing_touchdowns": "rushing_tds",
    "rushing_first_downs": "rushing_first_downs",
    "fumbles_total": "fumbles_total",
    "targets": "targets",
    "receptions": "receptions",
    "receiving_yards": "receiving_yards",
    "receiving_tds": "receiving_tds",
    "receiving_first_downs": "receiving_first_downs",
    "interceptions_on_defense": "def_interceptions",
    "passes_defended": "def_pass_defended",
    "solo_tackles": "def_tackles_solo",
    "defensive_sacks": "def_sacks",
    "tackles_for_loss": "def_tackles_for_loss",
}
FRACTIONAL = {"defensive_sacks", "tackles_for_loss"}


def download(url: str) -> bytes:
    with urlopen(url, timeout=30) as response:
        body = response.read(MAX_DOWNLOAD + 1)
    if len(body) > MAX_DOWNLOAD:
        raise ValueError("nflverse download exceeds the size limit")
    return body


def read_rows(body: bytes, required: set[str]):
    rows = csv.DictReader(StringIO(body.decode("utf-8-sig")))
    missing = required.difference(rows.fieldnames or ())
    if missing:
        raise ValueError(f"Missing nflverse columns: {', '.join(sorted(missing))}")
    return rows


def metric(field: str, value: str):
    if value in {"", "NA"}:
        return None
    number = Decimal(value)
    if not number.is_finite():
        raise ValueError(f"Non-finite value in {field}")
    if field in FRACTIONAL:
        if number != round(number, 2):
            raise ValueError(f"Unexpected precision in {field}")
        return number
    if number != int(number):
        raise ValueError(f"Expected an integer in {field}")
    return int(number)


def prepare_week(player_file: bytes, schedule_file: bytes, season: int, week: int):
    games = {}
    sides = {}
    for row in read_rows(schedule_file, {
        "season", "week", "game_type", "game_id", "gameday",
        "home_team", "away_team", "home_score", "away_score",
    }):
        if (row["season"], row["week"], row["game_type"]) != (str(season), str(week), "REG"):
            continue
        game_id = row["game_id"]
        home, away = row["home_team"], row["away_team"]
        if (
            not game_id or game_id in games or not home or not away or home == away
            or not row["home_score"].isdigit() or not row["away_score"].isdigit()
        ):
            raise ValueError(f"Incomplete or invalid regular-season schedule row: {game_id}")
        games[game_id] = dict(id=game_id, season_year=season, week=week,
                              game_date=date.fromisoformat(row["gameday"]), season_type="REG")
        sides[game_id] = (home, away)

    players = {}
    stats = {}
    unidentified = 0
    covered = set()
    for row in read_rows(gzip.decompress(player_file), {
        "season", "week", "season_type", "game_id", "team", "opponent_team",
        "player_id", "player_display_name", *METRICS.values(),
    }):
        if (row["season"], row["week"], row["season_type"]) != (str(season), str(week), "REG"):
            continue
        game_id, team, opponent = row["game_id"], row["team"], row["opponent_team"]
        if game_id not in sides or {team, opponent} != set(sides[game_id]):
            raise ValueError(f"Player row disagrees with schedule: {game_id}, {team}, {opponent}")
        player_id = row["player_id"]
        if player_id in {"", "NA"} and row["player_display_name"] in {"", "NA"}:
            unidentified += 1
            continue
        name = row["player_display_name"]
        if not re.fullmatch(r"[0-9]{2}-[0-9]{7}", player_id) or not name or name == "NA":
            raise ValueError(f"Invalid player identity in {game_id}")
        key = (player_id, game_id)
        if key in stats or (player_id in players and players[player_id]["display_name"] != name):
            raise ValueError(f"Duplicate game row or inconsistent identity: {key}")
        players[player_id] = dict(gsis_id=player_id, display_name=name)
        stats[key] = dict(player_id=player_id, game_id=game_id, team_id=team, **{
            field: metric(field, row[source]) for field, source in METRICS.items()
        })
        covered.add((game_id, team))

    team_games = [
        dict(game_id=game_id, team_id=team, is_home=index == 0)
        for game_id, teams in sides.items() for index, team in enumerate(teams)
    ]
    if not games or covered != {(row["game_id"], row["team_id"]) for row in team_games}:
        raise ValueError("Player stats must cover both teams in every scheduled game")
    return [
        (Season, [dict(year=season)]),
        (Team, [dict(id=team, name=team) for team in sorted({team for teams in sides.values() for team in teams})]),
        (Game, list(games.values())),
        (TeamGame, team_games),
        (Player, list(players.values())),
        (PlayerGameStats, list(stats.values())),
    ], unidentified


def load_week(connection, batches) -> None:
    for model, rows in batches:
        table = model.__table__
        statement = insert(table)
        if model in {Game, PlayerGameStats}:
            corrections = {key: statement.excluded[key] for key in rows[0] if key not in table.primary_key.columns}
            statement = statement.on_conflict_do_update(
                index_elements=list(table.primary_key),
                set_=corrections,
                where=or_(*(table.c[key].is_distinct_from(value) for key, value in corrections.items())),
            )
        else:
            statement = statement.on_conflict_do_nothing(index_elements=list(table.primary_key))
        connection.execute(statement, rows)


def archive(s3, bucket: str, key_prefix: str, filename: str, body: bytes) -> None:
    from botocore.exceptions import ClientError

    key = f"{key_prefix}/{sha256(body).hexdigest()}/{filename}"
    try:
        s3.put_object(Bucket=bucket, Key=key, Body=body, IfNoneMatch="*")
    except ClientError as exc:
        if exc.response["ResponseMetadata"]["HTTPStatusCode"] != 412:
            raise
    LOG.info("Snapshot available at s3://%s/%s", bucket, key)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--season", type=int, required=True)
    parser.add_argument("--week", type=int, required=True, choices=range(1, 19), metavar="1-18")
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    player_name = f"stats_player_week_{args.season}.csv.gz"
    player_file = download(PLAYER_URL + player_name)
    schedule_file = download(GAMES_URL)
    batches, unidentified = prepare_week(player_file, schedule_file, args.season, args.week)
    for model, rows in batches:
        LOG.info("Validated %s: %d", model.__tablename__, len(rows))
    if unidentified:
        LOG.warning("Found %d anonymous feed rows that will be omitted from PostgreSQL", unidentified)
    if args.validate_only:
        return

    import boto3
    import json

    aws = boto3.Session(region_name=os.environ["AWS_REGION"])
    secret = aws.client("secretsmanager").get_secret_value(SecretId=os.environ["DB_SECRET_ARN"])
    credentials = json.loads(secret["SecretString"])
    url = URL.create(
        "postgresql+psycopg", username=credentials["username"], password=credentials["password"],
        host=credentials["host"], port=int(credentials.get("port", 5432)),
        database=os.environ["DB_NAME"],
        query={"sslmode": "verify-full", "sslrootcert": os.environ["RDS_CA_BUNDLE"], "connect_timeout": "10"},
    )
    prefix = f"nflverse/{args.season}/week-{args.week:02d}"
    s3 = aws.client("s3")
    bucket = os.environ["RAW_BUCKET"]
    archive(s3, bucket, prefix, player_name, player_file)
    archive(s3, bucket, prefix, "games.csv", schedule_file)
    engine = create_engine(url, hide_parameters=True)
    try:
        with engine.begin() as connection:
            load_week(connection, batches)
    finally:
        engine.dispose()
    LOG.info("Committed %d week %d player stats", args.season, args.week)


if __name__ == "__main__":
    main()
