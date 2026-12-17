# Phase 2 PostgreSQL verification

Development PostgreSQL is at Alembic revision `0004_ratings_watchlists`. The
application still reads SQLite. Both SQLite files and the saved model matched
their pre-change SHA-256 hashes.

The live PostgreSQL integration test applies all four migrations in an isolated
schema. It verifies that a player's stats and ratings stay with the correct team
stint, foreign keys reject a game assigned to the wrong team, and watchlists
survive a trade, tolerate repeat follows, and keep users' entries separate. The
full pytest run passed all 65 tests with PostgreSQL enabled.

## 2024 regular-season trial

Run `927e2f0ddeb484170311a6251800208150dbdad6c27120cfaf4fe34750569059`
stored 1,467 player stint ratings and 32 offensive-line unit ratings. The
second execution returned the same run ID and row counts. All nine
[position pilots](2024-position-rating-pilot.csv) matched the stored results.

| Player | Team | Position | Raw trial rating |
| --- | --- | --- | ---: |
| Derrick Henry | BAL | RB | 197.78 |
| Marlon Humphrey | BAL | CB | 59.90 |
| Jaylon Jones | IND | CB | 51.35 |
| DeAndre Hopkins | TEN | WR | 3.98 |
| DeAndre Hopkins | KC | WR | 23.62 |

These are raw results from the existing formulas with the imported source data.
The trial skipped 838 of 2,305 stints, including 427 with no single supported
snap position, 230 without a regular-season game-stat row, and 74 missing an
advanced defensive input. The remaining skips had no activity needed for the
position formula. Some skipped stints are outside the scope of these formulas.

## Remaining reconciliation

- Verify scoring inputs across all 32 teams. The Baltimore trial had 49
  red-zone touchdowns in 68 trips (72.06%), versus 74.20% in the legacy
  data. The NFLverse turnover-drive trial used 186 drives versus 181 in the
  legacy denominator. Confirm the play and drive eligibility rules before
  filling team scoring components or totals. The provisional EPA mapping
  for the legacy EXP field is recorded separately in the
  [rating input map](rating-input-map.csv).
- Resolve supported but ambiguous position labels and missing coverage inputs
  before applying the existing player normalization to full cohorts. Keep
  separate position and stint ratings, and avoid assigning advanced
  team-season totals to multiple same-team stints.
- Reconcile the strength-of-schedule baseline and special-teams kickoff inputs
  before comparing complete team ratings. The raw trial populated the
  offensive-line unit component only.

Authentication and the application cutover remain separate implementation steps.
