"""advisory extensions (release 1.1: evidence class, assumptions, projection, safety options and their reviews)

Revision ID: 0003_advisory_extensions
Revises: 0002_terrain_revisions
"""
from alembic import op
import sqlalchemy as sa


revision = '0003_advisory_extensions'
down_revision = '0002_terrain_revisions'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('decision_receipts', sa.Column('extensions', sa.JSON(), nullable=True))
    op.add_column('decision_receipts', sa.Column('option_reviews', sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column('decision_receipts', 'option_reviews')
    op.drop_column('decision_receipts', 'extensions')
