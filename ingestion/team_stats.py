"""Join team-week and play-by-play observations to scheduled scores."""

import csv
import gzip
import math
from io import BytesIO

from database.models import TeamGameStats

TEAM_URL = "https://github.com/nflverse/nflverse-data/releases/download/stats_team/"
PLAY_URL = "https://github.com/nflverse/nflverse-data/releases/download/pbp/"
FIELDS = {
    "rushing_yards": "rushing_yards", "carries": "rushing_attempts", "rushing_tds": "rushing_tds",
    "passing_yards": "gross_passing_yards", "attempts": "passing_attempts", "completions": "passing_completions",
    "passing_tds": "passing_tds", "passing_interceptions": "passing_interceptions",
    "sacks_suffered": "sacks_suffered", "sack_yards_lost": "sack_yards_lost",
    "rushing_epa": "rushing_epa", "passing_epa": "passing_epa",
    "fg_made": "field_goals_made", "fg_att": "field_goals_attempted",
    "pat_made": "extra_points_made", "pat_att": "extra_points_attempted",
    "fumbles_lost_total": "fumbles_lost",
}
SPECIAL = {
    "pt_att": "punts",
    "pt_yards": "punt_yards",
    "pt_net_yards": "punt_net_yards",
    "pt_inside_20": "punts_inside_20",
    "pt_touchback": "punt_touchbacks",
    "pt_blocked": "punts_blocked",
    "fg_blocked": "field_goals_blocked",
    "pat_blocked": "extra_points_blocked",
    "kickoff_returns": "kickoff_returns",
    "kickoff_return_yards": "kickoff_return_yards",
    "punt_returns": "punt_returns",
    "punt_return_yards": "punt_return_yards",
    "special_teams_tds": "special_teams_tds",
}
DRIVE_FIELDS = (
    "game_id", "play_id", "posteam", "fixed_drive", "fixed_drive_result",
    "drive_inside20", "touchdown", "td_team",
)


def source_rows(body: bytes, season: int, weeks: set[int], required: set[str]):
    """Stream the compressed release, including only requested regular-season weeks."""
    with gzip.open(BytesIO(body), "rt", encoding="utf-8-sig", newline="") as stream:
        rows = csv.DictReader(stream)
        header = rows.fieldnames or []
        missing = (required | {"season", "season_type", "week", "game_id"}) - set(header)
        if missing or len(header) != len(set(header)):
            raise ValueError(f"Invalid team feed header, missing {sorted(missing)} or duplicate columns")
        for row in rows:
            if row["season"] != str(season) or row["season_type"] != "REG":
                continue
            if int(row["week"]) in weeks:
                if None in row or None in row.values():
                    raise ValueError(f"Malformed team feed line {rows.line_num}")
                yield row


def team_values(row, fields=FIELDS):
    values = {}
    for field, target in fields.items():
        raw = row[field]
        if field in {"rushing_epa", "passing_epa"}:
            value = float(raw)
            if not math.isfinite(value):
                raise ValueError(f"Non-finite {field}")
        else:
            value = int(raw)
            if value < 0 and not field.endswith("yards") and field != "sack_yards_lost":
                raise ValueError(f"Negative count: {field}")
        values[target] = value
    for made, attempted in (("completions", "attempts"), ("fg_made", "fg_att"), ("pat_made", "pat_att")):
        if values[FIELDS[made]] > values[FIELDS[attempted]]:
            raise ValueError(f"{made} exceeds {attempted}")
    return values


def add_team_stats(batches, teams: bytes, plays: bytes, season: int, week: int, *, special: bool = False) -> None:
    """Update only validated score rows. Opponent totals use the existing paired read."""
    scores = dict(batches)[TeamGameStats]
    expected = {(r["game_id"], r["team_id"]) for r in scores}
    stats = {}
    selected = FIELDS | SPECIAL if special else FIELDS
    for row in source_rows(teams, season, {week}, {"team", "opponent_team", *selected}):
        game, team, opponent = row["game_id"], row["team"], row["opponent_team"]
        key = game, team
        if team == opponent or key not in expected or (game, opponent) not in expected:
            raise ValueError(f"Invalid team pairing: {game} {team} {opponent}")
        if key in stats:
            raise ValueError(f"Duplicate team stats: {key}")
        stats[key] = dict(team_values(row, selected), third_down_conversions=0, third_down_attempts=0)
        if special:
            stats[key].update(kickoff_attempts=0, kickoff_touchbacks=0, kickoff_distance_yards=0)
    if expected != stats.keys():
        raise ValueError("Missing team stats for scheduled game")

    seen = set()
    covered = set()
    fields = {"play_id", "posteam", "third_down_converted", "third_down_failed"}
    if special:
        fields.update({"kickoff_attempt", "defteam", "touchback", "kick_distance"})
    games = {game for game, _ in expected}
    for row in source_rows(plays, season, {week}, fields):
        play = row["game_id"], row["play_id"]
        if play[0] not in games or play[1] in {"", "NA"} or play in seen:
            raise ValueError(f"Duplicate or invalid play: {play}")
        seen.add(play)
        if special and row["kickoff_attempt"] == "1":
            kicking = play[0], row["defteam"]
            receiving = play[0], row["posteam"]
            if kicking not in stats or receiving not in stats or kicking == receiving:
                raise ValueError(f"Invalid kickoff teams: {play}")
            if row["touchback"] not in {"0", "1"} or not row["kick_distance"].isdigit():
                raise ValueError(f"Invalid kickoff evidence: {play}")
            stats[kicking]["kickoff_attempts"] += 1
            stats[kicking]["kickoff_touchbacks"] += int(row["touchback"])
            stats[kicking]["kickoff_distance_yards"] += int(row["kick_distance"])
        converted, failed = row["third_down_converted"], row["third_down_failed"]
        if converted in {"", "NA"} and failed in {"", "NA"}:
            continue
        if (converted, failed) not in {("1", "0"), ("0", "1"), ("0", "0")}:
            raise ValueError(f"Invalid third-down flags: {play}")
        if row["posteam"] in {"", "NA"} and converted == failed == "0":
            continue
        key = row["game_id"], row["posteam"]
        if key not in stats:
            raise ValueError(f"Unknown possession team: {play}")
        covered.add(key)
        stats[key]["third_down_conversions"] += int(converted)
        stats[key]["third_down_attempts"] += int(converted) + int(failed)
    if covered != expected:
        raise ValueError("Missing play-by-play coverage")
    for score in scores:
        score.update(stats[score["game_id"], score["team_id"]])


def export_drive_review(plays: bytes, season: int, output) -> None:
    """Retain source evidence, including ambiguous plays, without classifying drives."""
    writer = csv.DictWriter(output, fieldnames=DRIVE_FIELDS)
    writer.writeheader()
    for row in source_rows(plays, season, set(range(1, 19)), set(DRIVE_FIELDS)):
        writer.writerow({field: row[field] for field in DRIVE_FIELDS})


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description="Export regular-season play evidence for drive review")
    parser.add_argument("--season", type=int, required=True)
    parser.add_argument("plays", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with args.output.open("x", encoding="utf-8", newline="") as output:
        export_drive_review(args.plays.read_bytes(), args.season, output)
