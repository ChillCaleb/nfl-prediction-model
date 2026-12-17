"""Add the weekly player-game fields needed for rating inputs."""

from alembic import op
import sqlalchemy as sa


revision = "0002_player_game_inputs"
down_revision = "0001_player_stints"
branch_labels = None
depends_on = None

INTEGER_FIELDS = (
    "passing_attempts",
    "passing_completions",
    "passing_yards",
    "passing_touchdowns",
    "interceptions_thrown",
    "passing_first_downs",
    "sacks_suffered",
    "rushing_yards",
    "rushing_attempts",
    "rushing_touchdowns",
    "rushing_first_downs",
    "fumbles_total",
    "targets",
    "receiving_first_downs",
    "interceptions_on_defense",
    "passes_defended",
    "solo_tackles",
)
FRACTIONAL_FIELDS = ("defensive_sacks", "tackles_for_loss")


# Add optional columns so existing rows and missing values are preserved.
def upgrade() -> None:
    for name in INTEGER_FIELDS:
        op.add_column("player_game_stats", sa.Column(name, sa.Integer()))
    for name in FRACTIONAL_FIELDS:
        op.add_column("player_game_stats", sa.Column(name, sa.Numeric(8, 2)))


# Remove the weekly stat additions while keeping the original game rows.
def downgrade() -> None:
    for name in reversed(INTEGER_FIELDS + FRACTIONAL_FIELDS):
        op.drop_column("player_game_stats", name)
