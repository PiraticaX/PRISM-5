"""terrain revisions (release 1.1 terrain and resilience expansion)

Revision ID: 0002_terrain_revisions
Revises: 0001_initial
"""
from alembic import op
import sqlalchemy as sa


revision = '0002_terrain_revisions'
down_revision = '0001_initial'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('terrain_revisions',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('world_id', sa.String(length=48), nullable=False),
    sa.Column('revision', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=128), nullable=False),
    sa.Column('biome', sa.String(length=32), nullable=False),
    sa.Column('seed', sa.BigInteger(), nullable=False),
    sa.Column('params', sa.JSON(), nullable=False),
    sa.Column('generator_version', sa.String(length=16), nullable=False),
    sa.Column('spec_hash', sa.String(length=96), nullable=False),
    sa.Column('world_sha384', sa.String(length=96), nullable=False),
    sa.Column('measured_bytes', sa.BigInteger(), nullable=False),
    sa.Column('builtin', sa.Boolean(), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('created_by', sa.String(length=32), nullable=True),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('world_id', 'revision', name='uq_terrain_world_revision')
    )
    op.create_index(op.f('ix_terrain_revisions_world_id'), 'terrain_revisions', ['world_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_terrain_revisions_world_id'), table_name='terrain_revisions')
    op.drop_table('terrain_revisions')
