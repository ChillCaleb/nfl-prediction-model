"""Store team game totals, snap counts, and advanced team-season inputs."""

from alembic import op
import sqlalchemy as sa


revision = "0003_rating_sources"
down_revision = "0002_player_game_inputs"
branch_labels = None
depends_on = None


# Add the source tables without replacing the existing game-stat rows.
def upgrade() -> None:
    op.add_column("team_stints", sa.Column("boundary_source", sa.String(32)))
    op.create_table(
        "player_game_snaps",
        sa.Column("player_id", sa.String(16), sa.ForeignKey("players.gsis_id"), primary_key=True),
        sa.Column("game_id", sa.String(32), primary_key=True),
        sa.Column("team_id", sa.String(8), nullable=False),
        sa.Column("source_position", sa.String(16)),
        sa.Column("offense_snaps", sa.Integer()),
        sa.Column("defense_snaps", sa.Integer()),
        sa.Column("special_teams_snaps", sa.Integer()),
        sa.ForeignKeyConstraint(["game_id", "team_id"], ["team_games.game_id", "team_games.team_id"]),
    )
    op.create_table(
        "player_team_season_advanced",
        sa.Column("player_id", sa.String(16), sa.ForeignKey("players.gsis_id"), primary_key=True),
        sa.Column("team_id", sa.String(8), sa.ForeignKey("teams.id"), primary_key=True),
        sa.Column("season_year", sa.Integer(), sa.ForeignKey("seasons.year"), primary_key=True),
        sa.Column("rushing_broken_tackles", sa.Integer()),
        sa.Column("rushing_yards_before_contact_per_attempt", sa.Float()),
        sa.Column("receiving_first_downs", sa.Integer()),
        sa.Column("receiving_yards_after_catch", sa.Integer()),
        sa.Column("receiving_yac_per_reception", sa.Float()),
        sa.Column("average_depth_of_target", sa.Float()),
        sa.Column("receiving_drop_rate", sa.Float()),
        sa.Column("combined_tackles", sa.Integer()),
        sa.Column("coverage_targets", sa.Integer()),
        sa.Column("coverage_completions_allowed", sa.Integer()),
        sa.Column("coverage_touchdowns_allowed", sa.Integer()),
        sa.Column("passer_rating_allowed", sa.Float()),
        sa.Column("pressures", sa.Integer()),
        sa.Column("missed_tackles", sa.Integer()),
        sa.Column("passes_batted", sa.Integer()),
    )
    op.create_table(
        "team_game_stats",
        sa.Column("game_id", sa.String(32), primary_key=True),
        sa.Column("team_id", sa.String(8), primary_key=True),
        sa.Column("points_for", sa.Integer(), nullable=False),
        sa.Column("rushing_yards", sa.Integer()),
        sa.Column("rushing_attempts", sa.Integer()),
        sa.Column("rushing_tds", sa.Integer()),
        sa.Column("gross_passing_yards", sa.Integer()),
        sa.Column("passing_attempts", sa.Integer()),
        sa.Column("passing_completions", sa.Integer()),
        sa.Column("passing_tds", sa.Integer()),
        sa.Column("passing_interceptions", sa.Integer()),
        sa.Column("sacks_suffered", sa.Integer()),
        sa.Column("sack_yards_lost", sa.Integer()),
        sa.Column("rushing_epa", sa.Float()),
        sa.Column("passing_epa", sa.Float()),
        sa.Column("field_goals_made", sa.Integer()),
        sa.Column("field_goals_attempted", sa.Integer()),
        sa.Column("extra_points_made", sa.Integer()),
        sa.Column("extra_points_attempted", sa.Integer()),
        sa.ForeignKeyConstraint(["game_id", "team_id"], ["team_games.game_id", "team_games.team_id"]),
    )


# Roll back the source tables without removing the original game schema.
def downgrade() -> None:
    op.drop_table("team_game_stats")
    op.drop_table("player_team_season_advanced")
    op.drop_table("player_game_snaps")
    op.drop_column("team_stints", "boundary_source")
