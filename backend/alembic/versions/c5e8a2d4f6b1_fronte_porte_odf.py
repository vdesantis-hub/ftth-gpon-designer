"""Fronte delle porte ODF (porta PON, porta di splitter) e note per porta

Revision ID: c5e8a2d4f6b1
Revises: b8d3f1a5c9e2
Create Date: 2026-12-16 10:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c5e8a2d4f6b1'
down_revision: Union[str, Sequence[str], None] = 'b8d3f1a5c9e2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'odf_fronts',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('odf_id', sa.Integer(), nullable=False),
        sa.Column('port', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(length=16), nullable=True),
        sa.Column('olt_port', sa.Integer(), nullable=True),
        sa.Column('splitter_id', sa.Integer(), nullable=True),
        sa.Column('splitter_port', sa.Integer(), nullable=True),
        sa.Column('notes', sa.String(length=500), nullable=True),
        # DEFERRABLE come le altre chiavi della rete: annulla e ripristina le controllano alla fine.
        sa.ForeignKeyConstraint(['odf_id'], ['odfs.id'], ondelete='CASCADE', deferrable=True, initially='IMMEDIATE'),
        sa.ForeignKeyConstraint(['splitter_id'], ['splitters.id'], ondelete='CASCADE', deferrable=True, initially='IMMEDIATE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('odf_id', 'port', name='uq_odf_fronts_odf_port'),
        sa.UniqueConstraint('splitter_id', 'splitter_port', name='uq_odf_fronts_splitter_port'),
    )
    op.create_index(op.f('ix_odf_fronts_odf_id'), 'odf_fronts', ['odf_id'], unique=False)
    op.create_index(op.f('ix_odf_fronts_splitter_id'), 'odf_fronts', ['splitter_id'], unique=False)
    # Le note delle porte con una fibra passano qui: ora ogni porta ha le sue note, anche senza fibra.
    op.execute(
        "INSERT INTO odf_fronts (odf_id, port, notes) SELECT odf_id, port, notes FROM odf_ports WHERE notes IS NOT NULL"
    )
    op.execute("UPDATE odf_ports SET notes = NULL")
    op.execute(
        "CREATE TRIGGER zz_ftth_log AFTER INSERT OR UPDATE OR DELETE ON odf_fronts "
        "FOR EACH ROW EXECUTE FUNCTION ftth_log_change('id')"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS zz_ftth_log ON odf_fronts")
    op.execute(
        "UPDATE odf_ports p SET notes = f.notes FROM odf_fronts f WHERE f.odf_id = p.odf_id AND f.port = p.port"
    )
    op.drop_index(op.f('ix_odf_fronts_splitter_id'), table_name='odf_fronts')
    op.drop_index(op.f('ix_odf_fronts_odf_id'), table_name='odf_fronts')
    op.drop_table('odf_fronts')
