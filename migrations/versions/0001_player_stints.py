"""Create the initial player, team stint, and game statistics schema."""

from alembic import op
import sqlalchemy as sa


revision = "0001_player_stints"
down_revision = None
branch_labels = None
depends_on = None


# Create the tables from independent identities through dependent game stats.
def upgrade() -> None:
    op.create_table(
        "players",
        sa.Column("gsis_id", sa.String(16), primary_key=True),
        sa.Column("display_name", sa.String(), nullable=False),
        sa.Column("pfr_id", sa.String(16)),
    )
    op.create_table(
        "teams",
        sa.Column("id", sa.String(8), primary_key=True),
        sa.Column("name", sa.String(), nullable=False),
    )
    op.create_table(
        "seasons",
        sa.Column("year", sa.Integer(), primary_key=True),
    )
    op.create_table(
        "games",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("season_year", sa.Integer(), sa.ForeignKey("seasons.year"), nullable=False),
        sa.Column("game_date", sa.Date(), nullable=False),
        sa.Column("week", sa.Integer(), nullable=False),
        sa.Column("season_type", sa.String(8), nullable=False),
    )
    op.create_table(
        "team_stints",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("player_id", sa.String(16), sa.ForeignKey("players.gsis_id"), nullable=False),
        sa.Column("team_id", sa.String(8), sa.ForeignKey("teams.id"), nullable=False),
        sa.Column("season_year", sa.Integer(), sa.ForeignKey("seasons.year"), nullable=False),
        sa.Column("starts_on", sa.Date(), nullable=False),
        sa.Column("ends_before", sa.Date()),
        sa.UniqueConstraint("player_id", "team_id", "season_year", "starts_on"),
        sa.CheckConstraint("ends_before IS NULL OR ends_before > starts_on", name="stint_date_order"),
    )
    op.create_table(
        "team_games",
        sa.Column("game_id", sa.String(32), sa.ForeignKey("games.id"), primary_key=True),
        sa.Column("team_id", sa.String(8), sa.ForeignKey("teams.id"), primary_key=True),
        sa.Column("is_home", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("game_id", "is_home"),
    )
    op.create_table(
        "player_game_stats",
        sa.Column("player_id", sa.String(16), sa.ForeignKey("players.gsis_id"), primary_key=True),
        sa.Column("game_id", sa.String(32), primary_key=True),
        sa.Column("team_id", sa.String(8), nullable=False),
        sa.Column("receptions", sa.Integer()),
        sa.Column("receiving_yards", sa.Integer()),
        sa.Column("receiving_tds", sa.Integer()),
        sa.ForeignKeyConstraint(
            ["game_id", "team_id"],
            ["team_games.game_id", "team_games.team_id"],
        ),
    )


# Drop the initial tables in reverse dependency order.
def downgrade() -> None:
    op.drop_table("player_game_stats")
    op.drop_table("team_games")
    op.drop_table("team_stints")
    op.drop_table("games")
    op.drop_table("seasons")
    op.drop_table("teams")
    op.drop_table("players")
