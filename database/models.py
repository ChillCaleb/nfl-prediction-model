"""Relational mappings for the player stint and game-stat read path."""

from datetime import date
from decimal import Decimal

from sqlalchemy import CheckConstraint, Float, ForeignKey, ForeignKeyConstraint, Numeric, String, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Player(Base):
    __tablename__ = "players"

    gsis_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    display_name: Mapped[str]
    pfr_id: Mapped[str | None] = mapped_column(String(16))


class Team(Base):
    __tablename__ = "teams"

    id: Mapped[str] = mapped_column(String(8), primary_key=True)
    name: Mapped[str]


class Season(Base):
    __tablename__ = "seasons"

    year: Mapped[int] = mapped_column(primary_key=True)


class WeeklyRoster(Base):
    __tablename__ = "weekly_rosters"
    __table_args__ = (CheckConstraint("week BETWEEN 1 AND 18", name="weekly_roster_regular_week"),)

    season_year: Mapped[int] = mapped_column(ForeignKey("seasons.year"), primary_key=True)
    week: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[str] = mapped_column(ForeignKey("players.gsis_id"), primary_key=True)
    team_id: Mapped[str] = mapped_column(ForeignKey("teams.id"))
    source_position: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16))


class TeamStint(Base):
    __tablename__ = "team_stints"
    __table_args__ = (
        UniqueConstraint("player_id", "team_id", "season_year", "starts_on"),
        CheckConstraint("ends_before IS NULL OR ends_before > starts_on", name="stint_date_order"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[str] = mapped_column(ForeignKey("players.gsis_id"))
    team_id: Mapped[str] = mapped_column(ForeignKey("teams.id"))
    season_year: Mapped[int] = mapped_column(ForeignKey("seasons.year"))
    starts_on: Mapped[date]
    ends_before: Mapped[date | None]
    boundary_source: Mapped[str | None] = mapped_column(String(32))


class Game(Base):
    __tablename__ = "games"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    season_year: Mapped[int] = mapped_column(ForeignKey("seasons.year"))
    game_date: Mapped[date]
    week: Mapped[int]
    season_type: Mapped[str] = mapped_column(String(8))


class TeamGame(Base):
    __tablename__ = "team_games"
    __table_args__ = (UniqueConstraint("game_id", "is_home"),)

    game_id: Mapped[str] = mapped_column(ForeignKey("games.id"), primary_key=True)
    team_id: Mapped[str] = mapped_column(ForeignKey("teams.id"), primary_key=True)
    is_home: Mapped[bool]


class PlayerGameStats(Base):
    __tablename__ = "player_game_stats"
    __table_args__ = (
        ForeignKeyConstraint(
            ["game_id", "team_id"],
            ["team_games.game_id", "team_games.team_id"],
        ),
    )

    player_id: Mapped[str] = mapped_column(ForeignKey("players.gsis_id"), primary_key=True)
    game_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    team_id: Mapped[str] = mapped_column(String(8))

    # Passing and rushing stats come from the weekly player feed.
    passing_attempts: Mapped[int | None]
    passing_completions: Mapped[int | None]
    passing_yards: Mapped[int | None]
    passing_touchdowns: Mapped[int | None]
    interceptions_thrown: Mapped[int | None]
    passing_first_downs: Mapped[int | None]
    sacks_suffered: Mapped[int | None]
    rushing_yards: Mapped[int | None]
    rushing_attempts: Mapped[int | None]
    rushing_touchdowns: Mapped[int | None]
    rushing_first_downs: Mapped[int | None]
    fumbles_total: Mapped[int | None]

    # Receiving and defensive stats preserve missing values and partial credits.
    targets: Mapped[int | None]
    receptions: Mapped[int | None]
    receiving_yards: Mapped[int | None]
    receiving_tds: Mapped[int | None]
    receiving_first_downs: Mapped[int | None]
    interceptions_on_defense: Mapped[int | None]
    passes_defended: Mapped[int | None]
    solo_tackles: Mapped[int | None]
    defensive_sacks: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    tackles_for_loss: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))


class PlayerGameSnaps(Base):
    __tablename__ = "player_game_snaps"
    __table_args__ = (
        ForeignKeyConstraint(["game_id", "team_id"], ["team_games.game_id", "team_games.team_id"]),
    )

    player_id: Mapped[str] = mapped_column(ForeignKey("players.gsis_id"), primary_key=True)
    game_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    team_id: Mapped[str] = mapped_column(String(8))
    source_position: Mapped[str | None] = mapped_column(String(16))
    offense_snaps: Mapped[int | None]
    defense_snaps: Mapped[int | None]
    special_teams_snaps: Mapped[int | None]


class PlayerTeamSeasonAdvanced(Base):
    __tablename__ = "player_team_season_advanced"

    player_id: Mapped[str] = mapped_column(ForeignKey("players.gsis_id"), primary_key=True)
    team_id: Mapped[str] = mapped_column(ForeignKey("teams.id"), primary_key=True)
    season_year: Mapped[int] = mapped_column(ForeignKey("seasons.year"), primary_key=True)
    pocket_time: Mapped[float | None]
    times_pressured: Mapped[int | None]
    pressure_pct: Mapped[float | None]
    times_hurried: Mapped[int | None]
    times_hit: Mapped[int | None]
    on_target_throws: Mapped[int | None]
    bad_throws: Mapped[int | None]
    throwaways: Mapped[int | None]
    scrambles: Mapped[int | None]
    rushing_broken_tackles: Mapped[int | None]
    rushing_yards_before_contact_per_attempt: Mapped[float | None]
    receiving_first_downs: Mapped[int | None]
    receiving_yards_after_catch: Mapped[int | None]
    receiving_yac_per_reception: Mapped[float | None]
    average_depth_of_target: Mapped[float | None]
    receiving_drop_rate: Mapped[float | None]
    combined_tackles: Mapped[int | None]
    coverage_targets: Mapped[int | None]
    coverage_completions_allowed: Mapped[int | None]
    coverage_touchdowns_allowed: Mapped[int | None]
    passer_rating_allowed: Mapped[float | None]
    pressures: Mapped[int | None]
    missed_tackles: Mapped[int | None]
    passes_batted: Mapped[int | None]


class TeamGameStats(Base):
    __tablename__ = "team_game_stats"
    __table_args__ = (
        ForeignKeyConstraint(["game_id", "team_id"], ["team_games.game_id", "team_games.team_id"]),
    )

    game_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    team_id: Mapped[str] = mapped_column(String(8), primary_key=True)
    points_for: Mapped[int]
    fumbles_lost: Mapped[int | None]
    third_down_conversions: Mapped[int | None]
    third_down_attempts: Mapped[int | None]
    rushing_yards: Mapped[int | None]
    rushing_attempts: Mapped[int | None]
    rushing_tds: Mapped[int | None]
    gross_passing_yards: Mapped[int | None]
    passing_attempts: Mapped[int | None]
    passing_completions: Mapped[int | None]
    passing_tds: Mapped[int | None]
    passing_interceptions: Mapped[int | None]
    sacks_suffered: Mapped[int | None]
    sack_yards_lost: Mapped[int | None]
    rushing_epa: Mapped[float | None] = mapped_column(Float())
    passing_epa: Mapped[float | None] = mapped_column(Float())
    field_goals_made: Mapped[int | None]
    field_goals_attempted: Mapped[int | None]
    extra_points_made: Mapped[int | None]
    extra_points_attempted: Mapped[int | None]
    punts: Mapped[int | None]
    punt_yards: Mapped[int | None]
    punt_net_yards: Mapped[int | None]
    punts_inside_20: Mapped[int | None]
    punt_touchbacks: Mapped[int | None]
    punts_blocked: Mapped[int | None]
    field_goals_blocked: Mapped[int | None]
    extra_points_blocked: Mapped[int | None]
    kickoff_returns: Mapped[int | None]
    kickoff_return_yards: Mapped[int | None]
    punt_returns: Mapped[int | None]
    punt_return_yards: Mapped[int | None]
    special_teams_tds: Mapped[int | None]
    kickoff_attempts: Mapped[int | None]
    kickoff_touchbacks: Mapped[int | None]
    kickoff_distance_yards: Mapped[int | None]


class RatingRun(Base):
    __tablename__ = "rating_runs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    season_year: Mapped[int] = mapped_column(ForeignKey("seasons.year"))
    season_type: Mapped[str] = mapped_column(String(8))
    data_through: Mapped[date]
    input_digest: Mapped[str] = mapped_column(String(64))
    method: Mapped[str] = mapped_column(String(80))


class PlayerRating(Base):
    __tablename__ = "player_ratings"
    __table_args__ = (
        CheckConstraint("normalized IS NULL OR normalized BETWEEN 0 AND 100", name="player_rating_normalized_range"),
    )

    run_id: Mapped[str] = mapped_column(ForeignKey("rating_runs.id"), primary_key=True)
    stint_id: Mapped[int] = mapped_column(ForeignKey("team_stints.id"), primary_key=True)
    rating_position: Mapped[str] = mapped_column(String(8), primary_key=True)
    raw: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    normalized: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    archetype: Mapped[str | None]


class TeamRating(Base):
    __tablename__ = "team_ratings"

    run_id: Mapped[str] = mapped_column(ForeignKey("rating_runs.id"), primary_key=True)
    team_id: Mapped[str] = mapped_column(ForeignKey("teams.id"), primary_key=True)
    rushing_offense: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    passing_offense: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    scoring_offense: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    offense_total: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    rushing_defense: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    passing_defense: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    scoring_defense: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    defense_total: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    offensive_line: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))


class UserAccount(Base):
    __tablename__ = "user_accounts"
    __table_args__ = (UniqueConstraint("identity_issuer", "identity_subject"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    identity_issuer: Mapped[str]
    identity_subject: Mapped[str]


class WatchlistEntry(Base):
    __tablename__ = "watchlist_entries"

    user_id: Mapped[int] = mapped_column(ForeignKey("user_accounts.id"), primary_key=True)
    player_id: Mapped[str] = mapped_column(ForeignKey("players.gsis_id"), primary_key=True)
