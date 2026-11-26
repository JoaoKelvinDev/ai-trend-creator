"""Add persistent job context and quality gate fields.

Revision ID: 20261119_000003
Revises: 20261118_1543
Create Date: 2026-11-19
"""

from alembic import op
import sqlalchemy as sa

revision = "20261119_000003"
down_revision = "20261118_1543"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("jobs", sa.Column("context_json", sa.JSON(), nullable=False, server_default="{}"))
    op.add_column("video_projects", sa.Column("quality_passed", sa.Boolean(), nullable=True))
    op.add_column(
        "video_projects",
        sa.Column("quality_report_json", sa.JSON(), nullable=False, server_default="{}"),
    )


def downgrade() -> None:
    op.drop_column("video_projects", "quality_report_json")
    op.drop_column("video_projects", "quality_passed")
    op.drop_column("jobs", "context_json")
