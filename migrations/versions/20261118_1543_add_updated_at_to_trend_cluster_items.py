"""Add updated_at to trend_cluster_items

Revision ID: 20261118_1543
Revises: 000001
Create Date: 2026-11-18 15:43:00.000000

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = '20261118_1543'
down_revision = '000001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add updated_at column to trend_cluster_items
    op.add_column('trend_cluster_items', sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))


def downgrade() -> None:
    # Remove updated_at column from trend_cluster_items
    op.drop_column('trend_cluster_items', 'updated_at')