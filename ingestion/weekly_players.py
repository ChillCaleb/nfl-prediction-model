"""Archive and import one completed regular-season week of nflverse player stats."""

import argparse
import csv
import gzip
import logging
import json
from pathlib import Path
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

from ingestion.team_stats import PLAY_URL, TEAM_URL, add_team_stats
from ingestion.quality import APPROVED_SNAP_CORRECTIONS, check_refresh, snap_identity, validate_batches
from ingestion.weekly_rosters import parse_rosters
from ingestion.player_ids import fill_pfr_ids, index_pfr_ids
from database.models import Game, Player, PlayerGameSnaps, PlayerGameStats, Season, Team, TeamGame, TeamGameStats, WeeklyRoster


ROSTER_URL = "https://github.com/nflverse/nflverse-data/releases/download/weekly_rosters/"
SNAP_URL = "https://github.com/nflverse/nflverse-data/releases/download/snap_counts/"
IDENTITY_URL = "https://github.com/nflverse/nflverse-data/releases/download/players/players.csv"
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
    if len(rows.fieldnames or ()) != len(set(rows.fieldnames or ())):
        raise ValueError("Duplicate nflverse columns")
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


def prepare_week(player_file: bytes, schedule_file: bytes, season: int, week: int, *, include_scores: bool = False, quarantine=None):
    games = {}
    sides = {}
    scores = []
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
        if include_scores:
            for team, score in ((home, row["home_score"]), (away, row["away_score"])):
                scores.append(dict(game_id=game_id, team_id=team, points_for=int(score)))

    players = {}
    stats = {}
    unidentified = 0
    covered = set()
    rows = read_rows(gzip.decompress(player_file), {
        "season", "week", "season_type", "game_id", "team", "opponent_team",
        "player_id", "player_display_name", *METRICS.values(),
    })
    for row in rows:
        if (row["season"], row["week"], row["season_type"]) != (str(season), str(week), "REG"):
            continue
        game_id, team, opponent = row["game_id"], row["team"], row["opponent_team"]
        if game_id not in sides or {team, opponent} != set(sides[game_id]):
            raise ValueError(f"Player row disagrees with schedule: {game_id}, {team}, {opponent}")
        player_id = row["player_id"]
        if player_id in {"", "NA"} and row["player_display_name"] in {"", "NA"}:
            if quarantine is not None:
                quarantine.append(dict(feed="stats", reason="anonymous", game=game_id, team=team, line=rows.line_num))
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
    batches = [
        (Season, [dict(year=season)]),
        (Team, [dict(id=team, name=team) for team in sorted({team for teams in sides.values() for team in teams})]),
        (Game, list(games.values())),
        (TeamGame, team_games),
        (Player, list(players.values())),
        (PlayerGameStats, list(stats.values())),
    ]
    if include_scores:
        batches.append((TeamGameStats, scores))
    return batches, unidentified


def add_snaps(batches, body: bytes, season: int, week: int, crosswalk: dict[str, str], *, report=None) -> None:
    """Validate the whole week before extending the player and snap batches."""
    tables = dict(batches)
    by_pfr = {pfr: gsis for gsis, pfr in crosswalk.items()}
    sides = {(r["game_id"], r["team_id"]) for r in tables[TeamGame]}
    stats = {(r["player_id"], r["game_id"]): r["team_id"] for r in tables[PlayerGameStats]}
    known = {r["gsis_id"] for r in tables[Player]}
    additions = {}
    snaps = {}
    fields = ("offense_snaps", "defense_snaps", "st_snaps")
    rows = read_rows(body, {
        "season", "week", "game_type", "game_id", "team", "opponent",
        "player", "pfr_player_id", "position", *fields,
    })
    for row in rows:
        if (row["season"], row["week"], row["game_type"]) != (str(season), str(week), "REG"):
            continue
        game, team, opponent = row["game_id"], row["team"], row["opponent"]
        if team == opponent or (game, team) not in sides or (game, opponent) not in sides:
            raise ValueError(f"Snap row disagrees with schedule: {game}, {team}")
        pfr = snap_identity(row, APPROVED_SNAP_CORRECTIONS, report) if report is not None else row["pfr_player_id"]
        player = by_pfr.get(pfr)
        if not player or not re.fullmatch(r"[0-9]{2}-[0-9]{7}", player):
            if report is not None:
                report["quarantine"].append(dict(feed="snaps", reason="unresolved", game=game,
                                                  team=team, pfr=pfr, line=rows.line_num))
            raise ValueError(f"Unresolved snap identity: {row['pfr_player_id']}")
        key = player, game
        if key in snaps or stats.get(key, team) != team:
            raise ValueError(f"Duplicate or inconsistent snap row: {key}")
        if any(not re.fullmatch(r"[0-9]+", row[field] or "") for field in fields):
            raise ValueError(f"Invalid snap count: {key}")
        if player not in known:
            name = (row["player"] or "").strip()
            if not name or name == "NA":
                raise ValueError(f"Missing display name: {player}")
            additions[player] = dict(gsis_id=player, display_name=name)
        position = row["position"]
        snaps[key] = dict(
            player_id=player, game_id=game, team_id=team,
            source_position=None if position in {"", "NA"} else position,
            offense_snaps=int(row["offense_snaps"]), defense_snaps=int(row["defense_snaps"]),
            special_teams_snaps=int(row["st_snaps"]),
        )
    if missing := stats.keys() - snaps.keys():
        raise ValueError(f"Missing snap rows for {len(missing)} player-game statistics")
    tables[Player].extend(additions.values())
    batches.append((PlayerGameSnaps, list(snaps.values())))
    LOG.info("Added %d players from snaps only", len(additions))


def add_rosters(batches, body: bytes, season: int, week: int, *, quarantine=None) -> None:
    """Keep unresolved rows in the raw snapshot without inventing player IDs."""
    tables = dict(batches)
    expected = {(week, row["team_id"]) for row in tables[TeamGame]}
    entries = parse_rosters(StringIO(body.decode("utf-8-sig")), season, expected, week)
    known = {row["gsis_id"] for row in tables[Player]}
    additions = []
    rows = []
    for entry in entries:
        if entry.player_id is None:
            if quarantine is not None:
                quarantine.append(dict(feed="rosters", reason="missing GSIS", team=entry.team,
                                       status=entry.status, position=entry.position, line=entry.line))
            LOG.warning("Unresolved roster identity: %s week %d %s", entry.team, week, entry.status)
            continue
        if entry.player_id not in known:
            name = (entry.name or "").strip()
            if not name or name == "NA":
                raise ValueError(f"Missing roster name for {entry.player_id}")
            additions.append(dict(gsis_id=entry.player_id, display_name=name))
        rows.append(dict(
            season_year=season, week=week, player_id=entry.player_id, team_id=entry.team,
            source_position=entry.position, status=entry.status,
        ))
    if expected != {(week, row["team_id"]) for row in rows}:
        raise ValueError("Roster missing a scheduled team")
    tables[Player].extend(additions)
    batches.append((WeeklyRoster, rows))


def load_week(connection, batches, *, matches: dict[str, str] | None = None) -> None:
    # pfr_id has no unique constraint. Serialize identity checks with other player writes.
    if matches and connection.dialect.name == "postgresql":
        connection.exec_driver_sql("LOCK TABLE players IN SHARE ROW EXCLUSIVE MODE")
    for model, rows in batches:
        table = model.__table__
        statement = insert(table)
        if model in {Game, PlayerGameSnaps, PlayerGameStats, TeamGameStats, WeeklyRoster}:
            corrections = {key: statement.excluded[key] for key in rows[0] if key not in table.primary_key.columns}
            statement = statement.on_conflict_do_update(
                index_elements=list(table.primary_key),
                set_=corrections,
                where=or_(*(table.c[key].is_distinct_from(value) for key, value in corrections.items())),
            )
        else:
            statement = statement.on_conflict_do_nothing(index_elements=list(table.primary_key))
        connection.execute(statement, rows)
    if matches:
        fill_pfr_ids(connection, matches)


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
    parser.add_argument("--include-special-teams", action="store_true", help="Include team stats and kicking observations")
    parser.add_argument("--include-team-stats", action="store_true", help="Include scores, team totals and third downs")
    parser.add_argument("--include-scores", action="store_true", help="Also load final scores for both teams")
    parser.add_argument("--include-player-ids", action="store_true", help="Fill missing PFR IDs by GSIS ID")
    parser.add_argument("--include-snaps", action="store_true", help="Load snap counts and player IDs")
    parser.add_argument("--include-rosters", action="store_true", help="Store weekly roster observations")
    parser.add_argument("--quality-report", type=Path, help="Write audit JSON to a new file")
    args = parser.parse_args()
    if args.include_special_teams:
        args.include_team_stats = True
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    report = dict(season=args.season, week=args.week, outcome="failed", snapshots={},
                  quarantine=[], corrections=[], counts={})
    output = args.quality_report.open("x", encoding="utf-8") if args.quality_report else None
    try:
        run_week(args, report)
        report["outcome"] = "validated" if args.validate_only else "committed"
    except ValueError as exc:
        report["error"] = str(exc)
        raise
    finally:
        summary = json.dumps(report, sort_keys=True)
        LOG.info("Weekly quality report %s", summary)
        if output:
            with output:
                output.write(summary + "\n")


def prepare_feeds(args, report, read):
    sources = {}

    def fetch(url):
        body = read(url)
        sources[url.rsplit("/", 1)[-1]] = body
        report["snapshots"][url.rsplit("/", 1)[-1]] = sha256(body).hexdigest()
        return body

    player_name = f"stats_player_week_{args.season}.csv.gz"
    player_file = fetch(PLAYER_URL + player_name)
    schedule_file = fetch(GAMES_URL)
    batches, unidentified = prepare_week(
        player_file, schedule_file, args.season, args.week, include_scores=args.include_scores or args.include_team_stats,
        quarantine=report["quarantine"],
    )
    if args.include_team_stats:
        team_name = f"stats_team_week_{args.season}.csv.gz"
        play_name = f"play_by_play_{args.season}.csv.gz"
        team_file = fetch(TEAM_URL + team_name)
        play_file = fetch(PLAY_URL + play_name)
        add_team_stats(batches, team_file, play_file, args.season, args.week, special=args.include_special_teams)
    if unidentified:
        LOG.warning("Found %d anonymous feed rows that will be omitted from PostgreSQL", unidentified)
    roster_file = None
    if args.include_rosters:
        roster_name = f"roster_weekly_{args.season}.csv"
        roster_file = fetch(ROSTER_URL + roster_name)
        add_rosters(batches, roster_file, args.season, args.week, quarantine=report["quarantine"])
    identity_file = None
    matches = None
    snap_file = None
    if args.include_player_ids or args.include_snaps:
        identity_file = fetch(IDENTITY_URL)
        crosswalk = index_pfr_ids(read_rows(identity_file, {"gsis_id", "pfr_id"}))
        if args.include_snaps:
            snap_name = f"snap_counts_{args.season}.csv"
            snap_file = fetch(SNAP_URL + snap_name)
            add_snaps(batches, snap_file, args.season, args.week, crosswalk, report=report)
        weekly_ids = {row["gsis_id"] for row in dict(batches)[Player]}
        matches = {gsis: crosswalk[gsis] for gsis in sorted(weekly_ids) if gsis in crosswalk}
        if not matches:
            raise ValueError("No weekly players matched the PFR identity feed")
        LOG.info("Matched PFR IDs: %d of %d", len(matches), len(weekly_ids))
        if missing := sorted(weekly_ids - matches.keys()):
            report["quarantine"].extend(dict(feed="players", reason="missing PFR", gsis=g) for g in missing)
            LOG.warning("Unmatched GSIS IDs: %s", ", ".join(missing))
    report["counts"] = {model.__tablename__: len(rows) for model, rows in batches}
    validate_batches(batches, args.season, args.week)
    for model, rows in batches:
        LOG.info("Validated %s: %d", model.__tablename__, len(rows))
    return batches, matches, sources


def run_week(args, report):
    batches, matches, sources = prepare_feeds(args, report, download)
    if args.validate_only:
        return

    import boto3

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
    for filename, body in sources.items():
        archive(s3, bucket, prefix, filename, body)
    engine = create_engine(url, hide_parameters=True)
    try:
        with engine.begin() as connection:
            check_refresh(connection, batches, args.season, args.week)
            load_week(connection, batches, matches=matches)
    finally:
        engine.dispose()
    LOG.info("Committed %d week %d player stats", args.season, args.week)


if __name__ == "__main__":
    main()
