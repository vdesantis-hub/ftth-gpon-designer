"""Storico delle modifiche (change_log, change_sets) con trigger sulle tabelle della rete

Revision ID: d4e2f8b0c3a5
Revises: c3d1e7a9b2f4
Create Date: 2026-12-14 23:30:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = 'd4e2f8b0c3a5'
down_revision: Union[str, Sequence[str], None] = 'c3d1e7a9b2f4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TRACKED = {
    "nodes": ("id",), "routes": ("id",), "ducts": ("id",), "cables": ("id",), "cable_routes": ("cable_id", "seq"),
    "splitters": ("id",), "links": ("id",), "link_fibers": ("link_id", "seq"), "buildings": ("id",),
    "splice_trays": ("id",), "splices": ("id",), "odfs": ("id",), "odf_ports": ("id",), "odf_patches": ("id",),
}

# La richiesta in corso imposta ftth.request = "<id richiesta>:<id progetto>" nella transazione; senza, non si registra.
# Il trigger è AFTER e il suo nome viene dopo quelli dei vincoli (RI_...): le righe figlie cancellate a cascata sono
# registrate prima della riga madre, così annullando (in ordine inverso) la madre torna per prima.
FUNCTION = """
CREATE OR REPLACE FUNCTION ftth_log_change() RETURNS trigger AS $$
DECLARE
    ctx text := current_setting('ftth.request', true);
    src jsonb;
    key jsonb;
BEGIN
    IF ctx IS NULL OR ctx = '' THEN
        RETURN NULL;
    END IF;
    IF TG_OP = 'UPDATE' AND to_jsonb(OLD) = to_jsonb(NEW) THEN
        RETURN NULL;
    END IF;
    src := CASE WHEN TG_OP = 'DELETE' THEN to_jsonb(OLD) ELSE to_jsonb(NEW) END;
    SELECT jsonb_object_agg(k, src -> k) INTO key FROM unnest(TG_ARGV) AS k;
    INSERT INTO change_log (request_id, project_id, table_name, pk, op, old_row, new_row)
    VALUES (
        split_part(ctx, ':', 1), split_part(ctx, ':', 2)::int, TG_TABLE_NAME, key, TG_OP,
        CASE WHEN TG_OP <> 'INSERT' THEN to_jsonb(OLD) END,
        CASE WHEN TG_OP <> 'DELETE' THEN to_jsonb(NEW) END
    );
    RETURN NULL;
END
$$ LANGUAGE plpgsql;
"""


DEFERRABLE_SQL = """
DO $$
DECLARE c record;
BEGIN
    FOR c IN SELECT conrelid::regclass AS tbl, conname FROM pg_constraint
             WHERE contype = 'f' AND conrelid::regclass::text = ANY(%s) LOOP
        EXECUTE format('ALTER TABLE %%s ALTER CONSTRAINT %%I %s', c.tbl, c.conname);
    END LOOP;
END $$;
"""


def _tables_array() -> str:
    return "ARRAY[" + ", ".join(f"'{t}'" for t in TRACKED) + "]"


def upgrade() -> None:
    # Le chiavi esterne della rete diventano DEFERRABLE: annulla e ripristina le controllano alla fine.
    op.execute(DEFERRABLE_SQL % (_tables_array(), "DEFERRABLE INITIALLY IMMEDIATE"))
    op.create_table(
        'change_log',
        sa.Column('id', sa.BigInteger(), nullable=False),
        sa.Column('request_id', sa.String(length=64), nullable=False),
        sa.Column('project_id', sa.Integer(), nullable=False),
        sa.Column('table_name', sa.String(length=32), nullable=False),
        sa.Column('pk', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('op', sa.String(length=8), nullable=False),
        sa.Column('old_row', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('new_row', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_change_log_request_id', 'change_log', ['request_id'])
    op.create_index('ix_change_log_project_id', 'change_log', ['project_id'])
    op.create_index('ix_change_log_row', 'change_log', ['project_id', 'table_name', 'pk'])
    op.create_table(
        'change_sets',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('project_id', sa.Integer(), nullable=False),
        sa.Column('request_id', sa.String(length=64), nullable=False),
        sa.Column('at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=True),
        sa.Column('user_email', sa.String(length=255), nullable=True),
        sa.Column('method', sa.String(length=8), nullable=False),
        sa.Column('path', sa.String(length=255), nullable=False),
        sa.Column('kind', sa.String(length=16), nullable=False),
        sa.Column('target_id', sa.Integer(), nullable=True),
        sa.Column('undone', sa.Boolean(), nullable=False),
        sa.Column('summary', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['target_id'], ['change_sets.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('request_id'),
    )
    op.create_index('ix_change_sets_project_id', 'change_sets', ['project_id'])
    op.create_index('ix_change_sets_at', 'change_sets', ['at'])
    op.execute(FUNCTION)
    for table, pk in TRACKED.items():
        args = ", ".join(f"'{c}'" for c in pk)
        op.execute(
            f"CREATE TRIGGER zz_ftth_log AFTER INSERT OR UPDATE OR DELETE ON {table} "
            f"FOR EACH ROW EXECUTE FUNCTION ftth_log_change({args})"
        )


def downgrade() -> None:
    op.execute(DEFERRABLE_SQL % (_tables_array(), "NOT DEFERRABLE"))
    for table in TRACKED:
        op.execute(f"DROP TRIGGER IF EXISTS zz_ftth_log ON {table}")
    op.execute("DROP FUNCTION IF EXISTS ftth_log_change()")
    op.drop_table('change_sets')
    op.drop_table('change_log')
