# NFL Prediction Model

A structured, player-based NFL simulation framework built to reflect real football dynamics — not just averages, but impact, matchups, and game-breaking scenarios.

---

## Overview

This project predicts NFL game outcomes by combining:

* Statistical modeling (Z-scores, Bayesian updates, Elo ratings, logistic regression)
* Player-specific performance ratings that roll up into team unit ratings
* Matchup evaluation (e.g., QB under pressure vs. pass rush efficiency)

The model is split into two interconnected components:

* **Prediction Engine** — responsible for simulating games, seasons, and outcomes based on raw team and player data
* **Reasoning Engine** — designed to explain why outcomes occur, analyze positional matchups, and highlight key strategic differences between teams

---

## Core Philosophy

> "If a QB gets injured, the passing offense rating should drop. If WR5 is out, that shouldn't shift anything."

This model reflects football logic:

* Player ratings build team strength — it’s not flat averaging
* Matchups matter: who’s playing who, and how they match up
* Stats are pulled from reliable public sources and mapped into a unified format
* Outcomes aren’t just simulated — they’re explained

---

## Project Structure

```
nfl-prediction-model/
├── app/                   # Streamlit, season CLI, matchup CLI and Groq
├── services/              # Player, team, matchup and season services
├── engine/                # Probability, features, inference and saved model
├── database/              # Read-only SQLite helper and existing databases
├── docs/                  # Deployment, model methodology and refactor brief
├── ingestion/             # Standalone nflverse preview
├── Finders/               # Standalone analysis and matchup CLI helpers
├── Legacy_Files/          # Shared aliases, schedule, historical data and engine
├── tests/                 # Pytest suite
└── pyproject.toml / uv.lock
```

---

## Features

* Supports both deterministic and probabilistic outcome predictions
* Unit matchups are evaluated using real player tendencies and context
* Distinguishes between statistically likely and strategically meaningful outcomes
* Pulls and cleans real player stats from Pro-Football-Reference
* Mapping system adapts to changing stat names across sources
* Framework is API-ready for future real-time integrations

---

## How to Run

Use Python 3.12 to match the container and avoid building the pinned
scikit-learn release from source on newer interpreters without wheels:

```bash
uv sync --locked --python 3.12
uv run --locked python -m streamlit run app/streamlit_app.py
uv run --locked python -m app.main
```

Run from the repository root. Streamlit opens the browser app, and `app.main`
runs a season simulation across the registered probability models using the
shipped data. See the [deployment guide](docs/DEPLOYMENT.md), [model methodology](docs/NFL%20Model%20Math%20and%20Technicality.md), and [refactor brief](docs/NFL-Prediction-Model-Refactor-Brief.pdf).

### Season CLI call path

1. `app.main` prints the startup message and calls `app.main.main()`.
2. `main()` iterates over `engine.probability.MODEL_REGISTRY` and calls
   `engine.predict.simulate_season(model_name)` for each model.
3. `simulate_season()` calls `Legacy_Files.Engine.data_loader.get_schedule_df()`
   for the schedule and calls `predict.calc_overall_rating()` for both teams
   in each eligible game.
4. `calc_overall_rating()` calls `predict.get_team_rating()`, which reads the
   offensive and defensive totals from `database/nfl_ratings.db`.
5. `simulate_season()` dispatches to the registered function in
   `engine/probability.py`:

   | Registry entry | Function calls |
   | --- | --- |
   | `outperform` | `outperform_probability()` calls `z_score()` for both teams, then `normal_cdf()`. |
   | `logistic` | `logistic_win_probability()` uses the rating difference. |
   | `bayesian` | `logistic_win_probability()` supplies the likelihood to `bayesian_update()`. |
   | `elo_expected` | `elo_expected()` uses both teams' ratings. |

6. The simulator calls `numpy.random.rand()` for each game, updates the win
   and loss counts, and prints sorted standings for each model.

### Other application call paths

| Entry point | Calls |
| --- | --- |
| `app/streamlit_app.py`, player and team views | `services.frontend_services` calls `search_players()`, `get_player_profile()`, `get_team_breakdown()`, `get_team_roster()`, and `get_position_room()`. Service loaders call `database.repositories.read_sqlite()` for SQLite data and read legacy CSVs for team stats. |
| `app/streamlit_app.py`, Matchup Lab | `simulate_rating_matchup()` reads team profiles. `simulate_ml_matchup()` calls `engine.player_injection.inject_all_teams()` through the cached vector loader, then `engine.inference.build_feature_row()`, which delegates to `engine.features.build_feature_row()`. It loads the existing artifact from `engine/` and calls the model's `predict()` and `predict_proba()`. |
| `app/streamlit_app.py`, Season Simulator | `simulate_many_seasons()` calls `simulate_single_season()` for each run. The single-season function reads the legacy schedule, looks up team ratings, and calls the selected probability calculation. |
| `app/streamlit_app.py`, Data Browser | `load_team_ratings()`, `load_player_ratings()`, and `load_player_stat_tables()` read through the SQLite helper. |
| Optional AI summaries | Streamlit services, Matchup and Finder helpers, and the standalone ML matchup use `app.groq_prompts` to format concise prompts and `app.groq` for configuration and HTTP calls. |
| `python -m app.matchup` | `compare_matchup()` reads team ratings and calls the existing probability helpers, `Finders.team_breakdowns.run_team_breakdown()`, and `Finders.position_rooms.analyze_positional_room()` as applicable. |
| `python -m engine.inference` | `simulate_matchup()` builds features through `engine.features` and loads the same saved model. |
| `python -m ingestion.nflverse_qb_demo` | `main()` calls `nflreadpy.load_player_stats()` and `load_schedules()`, then joins the preview rows on `game_id`. Run with the `data-demo` dependency group. |

Interactive CLI reports share `app.console.slow_print()` for output.

### Optional Groq configuration

Copy `.env.example` to the ignored `.env` for local setup, or set
`GROQ_API_KEY` in the environment of the running process. The app can run with
no key. Existing fallback variables are `GROQ_API_KEY_FALLBACK`,
`GROQ_FALLBACK_API_KEY`, and the comma- or newline-separated `GROQ_API_KEYS`.
For each key variable, the app checks the root `.env`, process environment,
then `Finders/.env`. `GROQ_MODEL` uses the same source priority and defaults
to `openai/gpt-oss-20b`.

---

## Testing

Run the locked test group from the repository root:

```bash
uv run --locked --python 3.12 --group test python -m pytest -q
```

Include the optional database group to exercise the SQLAlchemy stint query
and Alembic migration against isolated SQLite databases:

```bash
uv run --locked --python 3.12 --group test --group database python -m pytest -q
```

### Development PostgreSQL schema

The first migration creates the player, team, season, stint, game and game-stat
tables. It does not import data. The [rating input map](docs/rating-input-map.csv)
records the proposed columns, source fields, units, and remaining validation
for subsequent imports. The [2024 position pilots](docs/2024-position-rating-pilot.csv)
record the trial scores and formula inputs from PostgreSQL game rows and
nflverse advanced stats. The second migration adds nullable weekly player-stat
fields while preserving existing game rows. The third adds team-game totals,
snap counts, and player-team-season advanced stats. It also records whether a
stint boundary came from observed games or a verified trade. Team-season
advanced totals remain separate from game rows and cannot be assigned to one
of multiple same-team stints without finer-grained data.
The fourth migration adds versioned rating runs, player ratings by stint and
position, team ratings, user identities, and watchlists keyed to each player's
GSIS ID. See the [Phase 2 verification report](docs/phase-2-verification.md)
for the completed checks and the remaining data reconciliation.

For a configured PostgreSQL development
database, supply `DATABASE_URL` in your local environment using the
`postgresql+psycopg` driver, then run:

```bash
uv run --locked --python 3.12 --group database alembic upgrade head
uv run --locked --python 3.12 --group database alembic current
```

To review the PostgreSQL SQL without a database connection, run
`uv run --locked --python 3.12 --group database alembic upgrade head --sql`.

Set `NFL_TEST_POSTGRES_URL` in your local environment to enable the integration
test against a development PostgreSQL database. The test applies the migrations
in an isolated schema and rolls back the schema and its synthetic data.

```bash
uv run --locked --python 3.12 --group test --group database python -m pytest -q
```

After the 2024 source tables have been loaded, run the raw rating trial with
`DATABASE_URL` set to development PostgreSQL.

```bash
uv run --locked --python 3.12 --group database python -m ingestion.shadow_2024
```

The pip workflow remains available by installing `requirements.txt` and
`requirements-test.txt` into the same environment and running
`python -m pytest -q`.

`pytest.ini` limits discovery to `tests/test_*.py`. Coverage starts with:

| Project files | Checks |
| --- | --- |
| `engine/probability.py` | Statistical formulas, equal ratings, zero denominators, Elo updates |
| `engine/predict.py` | Rating lookup, missing teams, all four registered season models |
| `services/frontend_services.py` | Team normalization, probability display, profiles, repeatable seasons and aggregate results |
| `engine/features.py`, `engine/player_injection.py` | Player aggregation, archetype flags, roster filtering and formatting |
| Shipped data and saved model | Player and team views, position rooms, matchup inference, seeded standings and game order, CLI and Streamlit smoke tests |
| `database/repositories.py`, `app/groq.py` | Read-only query behavior, key priority and fallback, safe error responses |

Database and schedule checks use temporary SQLite/CSV fixtures. Random draws
are controlled for repeatable results. The suite does not call external APIs,
train models, or modify the shipped databases or model artifact.

`app.main` and `app/streamlit_app.py` have smoke tests. Interactive Finder scripts,
scraping and reset scripts, model training, and legacy rating pipelines are
outside this suite. In particular, `Finders/z_db_to_rating_test.py` and the two
`Legacy_Files/Ratings/*_test.py` files are legacy scripts with old import/path
assumptions, not pytest test cases, and are not automatically collected.

Failures and errors should be reported as observed; adding this suite does not
change application logic to make checks pass.

---

## Roadmap

*

---

## Contribute or Review

This is an open and growing system. Contributions are welcome — whether you’re testing, tuning, or proposing new features.

If you’re experienced in sports analytics, machine learning, or systems design, feel free to clone it, fork it, and provide feedback.

---

## About

**Caleb (ChillCaleb)**
Computer Science @ Morgan State
Focused on predictive modeling and applied data systems.
