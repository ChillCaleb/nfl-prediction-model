"""Preview one QB's latest published game without touching the model or databases.

Install: python -m pip install -r requirements-data-demo.txt
Run:     python -m ingestion.nflverse_qb_demo
Choose:  python -m ingestion.nflverse_qb_demo --qb "Bryce Young" --as-of 2026-12-03

The date is a game-date cutoff, not a historical snapshot of publication times.
Data is downloaded from nflverse using nflreadpy's normal download/cache behavior.
"""

import argparse
from datetime import date

import nflreadpy as nfl


# Show the latest completed nflverse QB game for the requested date.
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of", type=date.fromisoformat, default=date(2026, 12, 3))
    parser.add_argument("--qb", help="Optional exact full name, for example 'Bryce Young'")
    args = parser.parse_args()
    season = args.as_of.year if args.as_of.month >= 3 else args.as_of.year - 1

    stats = nfl.load_player_stats(season, summary_level="week").to_pandas()
    schedule = nfl.load_schedules(season).to_pandas()
    completed = schedule.loc[
        (schedule["gameday"] <= args.as_of.isoformat())
        & schedule["home_score"].notna()
        & schedule["away_score"].notna()
    ]
    quarterbacks = stats.loc[(stats["position"] == "QB") & (stats["attempts"] > 0)]
    if args.qb:
        quarterbacks = quarterbacks.loc[
            quarterbacks["player_display_name"].str.casefold() == args.qb.strip().casefold()
        ]
    games = quarterbacks.merge(
        completed[["game_id", "gameday", "gametime", "home_team", "away_team", "home_score", "away_score"]],
        on="game_id",
        validate="many_to_one",
    )
    if games.empty:
        parser.exit(1, f"No published QB game stats found through {args.as_of} for {args.qb or 'any QB'}.\n")

    # Latest game first; prefer the QB with the most attempts in that time slot.
    row = games.sort_values(
        ["gameday", "gametime", "attempts", "player_display_name"],
        ascending=[False, False, False, True],
    ).iloc[0]

    print(f"Source: nflverse via nflreadpy | Game-date cutoff: {args.as_of}")
    print(f"Latest available game for this selection: {row['gameday']} (Week {int(row['week'])})")
    if row["gameday"] != args.as_of.isoformat():
        print("Showing an earlier game because this selection has no published stats on the cutoff date.")
    print(f"Game: {row['away_team']} {int(row['away_score'])} at {row['home_team']} {int(row['home_score'])}")
    print(f"Quarterback: {row['player_display_name']} ({row['team']}) vs {row['opponent_team']}")
    print(f"Game ID: {row['game_id']}")
    print()
    metrics = [
        ("Completions / attempts", f"{int(row['completions'])} / {int(row['attempts'])}"),
        ("Completion percentage", f"{100 * row['completions'] / row['attempts']:.1f}%"),
        ("Passing yards", int(row["passing_yards"])),
        ("Passing touchdowns", int(row["passing_tds"])),
        ("Interceptions", int(row["passing_interceptions"])),
        ("Sacks taken", int(row["sacks_suffered"])),
        ("Rushing yards", int(row["rushing_yards"])),
        ("Rushing touchdowns", int(row["rushing_tds"])),
    ]
    for label, value in metrics:
        print(f"{label:<25} {value}")
    print("\nData: https://github.com/nflverse/nflverse-data/releases/tag/stats_player")


if __name__ == "__main__":
    main()
