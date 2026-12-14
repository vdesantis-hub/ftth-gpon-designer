"""Guasti e interventi

Revision ID: e5f3a9c1d4b6
Revises: d4e2f8b0c3a5
Create Date: 2026-12-15 00:30:00

"""
from typing import Sequence, Union

from alembic import op
import geoalchemy2
import sqlalchemy as sa


revision: str = 'e5f3a9c1d4b6'
down_revision: Union[str, Sequence[str], None] = 'd4e2f8b0c3a5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'incidents',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('project_id', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(length=16), nullable=False),
        sa.Column('status', sa.String(length=16), nullable=False),
        sa.Column('title', sa.String(length=200), nullable=False),
        sa.Column('description', sa.String(length=4000), nullable=True),
        sa.Column('resolution', sa.String(length=4000), nullable=True),
        sa.Column('node_id', sa.Integer(), nullable=True),
        sa.Column('route_id', sa.Integer(), nullable=True),
        sa.Column('cable_id', sa.Integer(), nullable=True),
        sa.Column('fiber', sa.Integer(), nullable=True),
        sa.Column('location', geoalchemy2.types.Geometry(geometry_type='POINT', srid=4326, spatial_index=False), nullable=True),
        sa.Column('affected_buildings', sa.Integer(), nullable=False),
        sa.Column('affected_units', sa.Integer(), nullable=False),
        sa.Column('opened_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
        sa.Column('opened_by', sa.String(length=255), nullable=True),
        sa.Column('closed_at', sa.DateTime(), nullable=True),
        sa.Column('closed_by', sa.String(length=255), nullable=True),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['node_id'], ['nodes.id'], ondelete='SET NULL', deferrable=True),
        sa.ForeignKeyConstraint(['route_id'], ['routes.id'], ondelete='SET NULL', deferrable=True),
        sa.ForeignKeyConstraint(['cable_id'], ['cables.id'], ondelete='SET NULL', deferrable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_incidents_project_id', 'incidents', ['project_id'])
    op.create_index('ix_incidents_node_id', 'incidents', ['node_id'])
    op.create_index('ix_incidents_route_id', 'incidents', ['route_id'])
    op.create_index('ix_incidents_cable_id', 'incidents', ['cable_id'])


def downgrade() -> None:
    op.drop_table('incidents')
