"""Stato di nodi, tratte e cavi (progetto, in costruzione, in esercizio, guasto, dismesso)

Revision ID: c3d1e7a9b2f4
Revises: a843dad4e87f
Create Date: 2026-12-14 23:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c3d1e7a9b2f4'
down_revision: Union[str, Sequence[str], None] = 'a843dad4e87f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLES = ("nodes", "routes", "cables")


def upgrade() -> None:
    for table in TABLES:
        op.add_column(table, sa.Column('status', sa.String(length=16), nullable=False, server_default='progetto'))


def downgrade() -> None:
    for table in TABLES:
        op.drop_column(table, 'status')
