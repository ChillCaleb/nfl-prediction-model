"""Store parallel rating results and player watchlists."""

from alembic import op
import sqlalchemy as sa

revision = "0004_ratings_watchlists"
down_revision = "0003_rating_sources"
branch_labels = None
depends_on = None

TEAM_FIELDS = (
    "rushing_offense", "passing_offense", "scoring_offense", "offense_total",
    "rushing_defense", "passing_defense", "scoring_defense", "defense_total",
    "offensive_line",
)


# Add rating and watchlist tables independently of the app's SQLite reads.
def upgrade() -> None:
    op.create_table(
        "rating_runs",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("season_year", sa.Integer(), sa.ForeignKey("seasons.year"), nullable=False),
        sa.Column("season_type", sa.String(8), nullable=False),
        sa.Column("data_through", sa.Date(), nullable=False),
        sa.Column("input_digest", sa.String(64), nullable=False),
        sa.Column("method", sa.String(80), nullable=False),
    )
    op.create_table(
        "player_ratings",
        sa.Column("run_id", sa.String(64), sa.ForeignKey("rating_runs.id"), primary_key=True),
        sa.Column("stint_id", sa.Integer(), sa.ForeignKey("team_stints.id"), primary_key=True),
        sa.Column("rating_position", sa.String(8), primary_key=True),
        sa.Column("raw", sa.Numeric(10, 2), nullable=False),
        sa.Column("normalized", sa.Numeric(5, 2)),
        sa.Column("archetype", sa.String()),
        sa.CheckConstraint("normalized IS NULL OR normalized BETWEEN 0 AND 100", name="player_rating_normalized_range"),
    )
    op.create_table(
        "team_ratings",
        sa.Column("run_id", sa.String(64), sa.ForeignKey("rating_runs.id"), primary_key=True),
        sa.Column("team_id", sa.String(8), sa.ForeignKey("teams.id"), primary_key=True),
        *(sa.Column(name, sa.Numeric(10, 2)) for name in TEAM_FIELDS),
    )
    op.create_table(
        "user_accounts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("identity_issuer", sa.String(), nullable=False),
        sa.Column("identity_subject", sa.String(), nullable=False),
        sa.UniqueConstraint("identity_issuer", "identity_subject"),
    )
    op.create_table(
        "watchlist_entries",
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("user_accounts.id"), primary_key=True),
        sa.Column("player_id", sa.String(16), sa.ForeignKey("players.gsis_id"), primary_key=True),
    )


# Remove only the rating and watchlist tables created by this revision.
def downgrade() -> None:
    for table in ("watchlist_entries", "user_accounts", "team_ratings", "player_ratings", "rating_runs"):
        op.drop_table(table)
