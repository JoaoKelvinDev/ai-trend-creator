"""Persist narration audio and subtitle asset references on video projects.

Revision ID: 20261126_000004
Revises: 20261119_000003
Create Date: 2026-11-26
"""

from alembic import op
import sqlalchemy as sa

revision = "20261126_000004"
down_revision = "20261119_000003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("video_projects", sa.Column("audio_asset_id", sa.Uuid(), nullable=True))
    op.add_column("video_projects", sa.Column("subtitle_asset_id", sa.Uuid(), nullable=True))


def downgrade() -> None:
    op.drop_column("video_projects", "subtitle_asset_id")
    op.drop_column("video_projects", "audio_asset_id")
