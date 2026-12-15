"""Tubetti dei cavi: fibre per tubetto e colori dei tubetti

Revision ID: b8d3f1a5c9e2
Revises: a7c2e4f6b8d1
Create Date: 2026-12-15 20:30:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = 'b8d3f1a5c9e2'
down_revision: Union[str, Sequence[str], None] = 'a7c2e4f6b8d1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('cables', sa.Column('fibers_per_tube', sa.Integer(), server_default='12', nullable=False))
    op.add_column('cables', sa.Column('tube_colors', postgresql.JSONB(astext_type=sa.Text()), nullable=True))


def downgrade() -> None:
    op.drop_column('cables', 'tube_colors')
    op.drop_column('cables', 'fibers_per_tube')
