"""Preview regular-season roster observations without writing to the database."""

import argparse
import csv
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date
from pathlib import Path


@dataclass(frozen=True)
class RosterEntry:
    week: int
    team: str
    player_id: str | None
    position: str
    status: str
    name: str | None = None
    line: int | None = None


def read_schedule(path: Path, season: int) -> dict[tuple[int, str], date]:
    schedule = {}
    with path.open(encoding="utf-8-sig", newline="") as source:
        for row in csv.DictReader(source):
            if row["season"] != str(season) or row["game_type"] != "REG":
                continue
            for side in ("home_team", "away_team"):
                key = int(row["week"]), row[side]
                if key in schedule:
                    raise ValueError(f"Multiple games for team-week {key}")
                schedule[key] = date.fromisoformat(row["gameday"])
    if not schedule:
        raise ValueError(f"No regular-season schedule for {season}")
    return schedule


def read_rosters(path: Path, season: int, schedule: dict[tuple[int, str], date]) -> list[RosterEntry]:
    with path.open(encoding="utf-8-sig", newline="") as source:
        return parse_rosters(source, season, set(schedule))


def parse_rosters(source, season: int, schedule: set[tuple[int, str]], target_week: int | None = None):
    entries = []
    seen = set()
    rows = csv.DictReader(source)
    required = {"season", "week", "game_type", "gsis_id", "team", "position", "status"}
    if missing := required.difference(rows.fieldnames or ()):
        raise ValueError(f"Missing roster fields: {sorted(missing)}")
    for row in rows:
        if row["season"] != str(season) or row["game_type"] != "REG":
            continue
        week, team = int(row["week"]), row["team"]
        if target_week is not None and week != target_week:
            continue
        if (week, team) not in schedule:
            raise ValueError(f"Unscheduled team-week: {team} {week}")
        if any(not (row[k] or "").strip() or row[k] == "NA" or len(row[k]) > 16
               for k in ("position", "status")):
            raise ValueError(f"Missing position or status on line {rows.line_num}")
        player = row["gsis_id"]
        if player in ("", "NA"):
            player = None
        elif not player or not re.fullmatch(r"[0-9]{2}-[0-9]{7}", player):
            raise ValueError(f"Invalid GSIS ID on line {rows.line_num}")
        else:
            if (player, week) in seen:
                raise ValueError(f"Ambiguous player-week: {player} {week}")
            seen.add((player, week))
        entries.append(RosterEntry(week, team, player, row["position"], row["status"], row.get("full_name"), rows.line_num))
    if not entries:
        raise ValueError(f"No regular-season roster for {season}")
    return entries


def observed_runs(entries: list[RosterEntry], player: str, schedule: dict[tuple[int, str], date]):
    """Group consecutive team observations, skipping byes. These are not transaction dates."""
    history = sorted((r for r in entries if r.player_id == player), key=lambda r: r.week)
    runs: list[list[RosterEntry]] = []
    for row in history:
        if runs:
            previous = runs[-1][-1]
            if previous.team == row.team and not any(
                (week, row.team) in schedule for week in range(previous.week + 1, row.week)
            ):
                runs[-1].append(row)
                continue
        runs.append([row])
    return runs


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rosters", type=Path)
    parser.add_argument("games", type=Path)
    parser.add_argument("--season", type=int, required=True)
    parser.add_argument("--player")
    args = parser.parse_args()
    schedule = read_schedule(args.games, args.season)
    entries = read_rosters(args.rosters, args.season, schedule)
    players = {r.player_id for r in entries if r.player_id}
    held = Counter((r.week, r.team, r.status) for r in entries if not r.player_id)
    print(f"{len(entries)} rows, {len(players)} players, {held.total()} unresolved rows")
    print(f"Scheduled team-weeks without rows: {len(schedule.keys() - {(r.week, r.team) for r in entries})}")
    for key, count in sorted(held.items()):
        print("Unresolved", *key, count)
    if args.player:
        if args.player not in players:
            parser.error("Player not found in selected season")
        for run in observed_runs(entries, args.player, schedule):
            print(run[0].team, ", ".join(f"W{r.week} {r.position} {r.status}" for r in run))


if __name__ == "__main__":
    main()
