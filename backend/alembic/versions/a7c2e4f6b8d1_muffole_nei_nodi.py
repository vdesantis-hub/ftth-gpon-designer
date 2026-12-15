"""Muffole dentro i nodi (pozzetti, pali, armadi...) con le loro cartelle

Revision ID: a7c2e4f6b8d1
Revises: f6a4b0d2e5c7
Create Date: 2026-12-15 18:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'a7c2e4f6b8d1'
down_revision: Union[str, Sequence[str], None] = 'f6a4b0d2e5c7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'closures',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('node_id', sa.Integer(), nullable=False),
        sa.Column('number', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=64), nullable=True),
        sa.Column('model', sa.String(length=64), nullable=True),
        sa.Column('max_trays', sa.Integer(), nullable=True),
        sa.Column('notes', sa.String(length=500), nullable=True),
        # DEFERRABLE come le altre chiavi della rete: annulla e ripristina le controllano alla fine.
        sa.ForeignKeyConstraint(['node_id'], ['nodes.id'], ondelete='CASCADE', deferrable=True, initially='IMMEDIATE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_closures_node_id'), 'closures', ['node_id'], unique=False)
    op.add_column('splice_trays', sa.Column('closure_id', sa.Integer(), nullable=True))
    op.create_index(op.f('ix_splice_trays_closure_id'), 'splice_trays', ['closure_id'], unique=False)
    op.create_foreign_key(
        'splice_trays_closure_id_fkey', 'splice_trays', 'closures', ['closure_id'], ['id'],
        ondelete='CASCADE', deferrable=True, initially='IMMEDIATE',
    )
    op.execute(
        "CREATE TRIGGER zz_ftth_log AFTER INSERT OR UPDATE OR DELETE ON closures "
        "FOR EACH ROW EXECUTE FUNCTION ftth_log_change('id')"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS zz_ftth_log ON closures")
    op.drop_constraint('splice_trays_closure_id_fkey', 'splice_trays', type_='foreignkey')
    op.drop_index(op.f('ix_splice_trays_closure_id'), table_name='splice_trays')
    op.drop_column('splice_trays', 'closure_id')
    op.drop_index(op.f('ix_closures_node_id'), table_name='closures')
    op.drop_table('closures')
