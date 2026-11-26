"""Stock video scenes: new visual kind and persisted scene narration/overlay/transition.

Revision ID: 20261126_000005
Revises: 20261126_000004
Create Date: 2026-11-26
"""

from alembic import op
import sqlalchemy as sa

revision = "20261126_000005"
down_revision = "20261126_000004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        # ADD VALUE não pode rodar dentro de transação em versões antigas do Postgres.
        with op.get_context().autocommit_block():
            op.execute("ALTER TYPE visual_kind_enum ADD VALUE IF NOT EXISTS 'licensed_stock_video'")
    op.add_column("storyboard_scenes", sa.Column("narration_text", sa.Text(), nullable=True))
    op.add_column("storyboard_scenes", sa.Column("overlay_text", sa.Text(), nullable=True))
    op.add_column("storyboard_scenes", sa.Column("transition", sa.String(length=20), nullable=True))


def downgrade() -> None:
    op.drop_column("storyboard_scenes", "transition")
    op.drop_column("storyboard_scenes", "overlay_text")
    op.drop_column("storyboard_scenes", "narration_text")
    # Valores de enum no Postgres não são removidos no downgrade (limitação do tipo).
