"""Storico delle modifiche: riepilogo, annulla e ripristina.

Le righe cambiate sono scritte da un trigger del database in change_log (vedi la migrazione d4e2f8b0c3a5). Una
modifica (ChangeSet) è l'insieme delle righe cambiate da una richiesta."""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime

from geoalchemy2 import Geometry
from sqlalchemy import DateTime, and_, func, select, text
from sqlalchemy.orm import Session, aliased

from app.db import Base
from app.models import TRACKED_TABLES, ChangeLog, ChangeSet


class HistoryConflict(Exception):
    pass


def build_summary(db: Session, request_id: str) -> dict | None:
    """Conteggi per tabella (creati, modificati, cancellati), più i codici di nodi e cavi toccati. Una riga creata
    e poi modificata nella stessa richiesta conta come creata. None se la richiesta non ha cambiato nulla."""
    rows = db.execute(
        select(ChangeLog.table_name, ChangeLog.pk, ChangeLog.op, ChangeLog.new_row["code"].astext, ChangeLog.old_row["code"].astext)
        .where(ChangeLog.request_id == request_id)
        .order_by(ChangeLog.id)
    ).all()
    if not rows:
        return None
    first: dict[tuple, str] = {}
    last: dict[tuple, str] = {}
    codes: dict[str, list[str]] = {}
    for table, pk, op, new_code, old_code in rows:
        key = (table, json.dumps(pk, sort_keys=True))
        first.setdefault(key, op)
        last[key] = op
        code = new_code or old_code
        if table in ("nodes", "cables") and code and code not in codes.setdefault(table, []) and len(codes[table]) < 10:
            codes[table].append(code)
    counts: Counter = Counter()
    for key, op0 in first.items():
        created, deleted = op0 == "INSERT", last[key] == "DELETE"
        if created and deleted:
            continue
        counts[(key[0], "created" if created else "deleted" if deleted else "updated")] += 1
    result: dict = {"created": {}, "updated": {}, "deleted": {}, "codes": {k: v for k, v in codes.items() if v}}
    for (table, kind), n in counts.items():
        result[kind][table] = n
    return result


def _rows(db: Session, cs: ChangeSet) -> list[ChangeLog]:
    return list(db.scalars(select(ChangeLog).where(ChangeLog.request_id == cs.request_id).order_by(ChangeLog.id)))


def _values(table, row: dict) -> dict:
    values = {}
    for col in table.columns:
        if col.name not in row:
            continue
        v = row[col.name]
        if v is not None and isinstance(col.type, Geometry):
            v = func.ST_GeomFromGeoJSON(json.dumps(v))
        elif v is not None and isinstance(col.type, DateTime):
            v = datetime.fromisoformat(v)
        values[col.name] = v
    return values


def _where(table, pk: dict):
    return and_(*(table.c[k] == v for k, v in pk.items()))


def _apply(db: Session, rows: list[ChangeLog], undo: bool) -> None:
    """Riporta ogni riga toccata allo stato di prima (undo) o di dopo la modifica.

    Le chiavi esterne sono DEFERRABLE: si controllano alla fine, così l'ordine tra tabelle non conta. Prima si
    sistemano le righe che restano, poi si tolgono quelle da togliere (senza cascate su righe che restano) e infine
    si rimettono quelle da rimettere."""
    first: dict[tuple, ChangeLog] = {}
    last: dict[tuple, ChangeLog] = {}
    for r in rows:
        key = (r.table_name, json.dumps(r.pk, sort_keys=True))
        first.setdefault(key, r)
        last[key] = r
    updates, deletes, inserts = [], [], []
    for key, r0 in first.items():
        before, after = r0.old_row, last[key].new_row
        target, current = (before, after) if undo else (after, before)
        table = Base.metadata.tables[r0.table_name]
        if target is not None and current is not None:
            updates.append((table, r0.pk, target))
        elif current is not None:
            deletes.append((table, r0.pk))
        elif target is not None:
            inserts.append((table, target))
    db.execute(text("SET CONSTRAINTS ALL DEFERRED"))
    for table, pk, row in updates:
        values = _values(table, row)
        for k in pk:
            values.pop(k, None)
        db.execute(table.update().where(_where(table, pk)).values(**values))
    for table, pk in deletes:
        db.execute(table.delete().where(_where(table, pk)))
    for table, row in inserts:
        db.execute(table.insert().values(**_values(table, row)))
    db.flush()


def check_conflicts(db: Session, cs: ChangeSet) -> None:
    """Rifiuta se righe della modifica sono state cambiate dopo da altre modifiche ancora valide."""
    later = aliased(ChangeLog)
    mine = aliased(ChangeLog)
    other = aliased(ChangeSet)
    target = aliased(ChangeSet)
    last_id = db.scalar(select(func.max(ChangeLog.id)).where(ChangeLog.request_id == cs.request_id)) or 0
    query = (
        select(other)
        .join(later, later.request_id == other.request_id)
        .join(mine, and_(mine.request_id == cs.request_id, mine.table_name == later.table_name, mine.pk == later.pk))
        .outerjoin(target, target.id == other.target_id)
        .where(
            later.project_id == cs.project_id,
            later.id > last_id,
            other.undone.is_(False),
            (other.target_id.is_(None)) | (other.target_id != cs.id),
            ~((other.kind == "annulla") & target.undone.is_(True)),
        )
        .order_by(other.id)
        .limit(1)
    )
    blocking = db.scalar(query)
    if blocking is not None:
        who = blocking.user_email or "un altro utente"
        raise HistoryConflict(
            f"Non si può: gli stessi elementi sono stati cambiati dopo ({who}, {blocking.at:%d/%m %H:%M}). "
            "Annulla prima le modifiche successive."
        )


def undo(db: Session, cs: ChangeSet) -> None:
    check_conflicts(db, cs)
    _apply(db, _rows(db, cs), undo=True)
    cs.undone = True


def redo(db: Session, cs: ChangeSet) -> None:
    check_conflicts(db, cs)
    _apply(db, _rows(db, cs), undo=False)
    cs.undone = False
    # L'annullamento che questa modifica ripristina non conta più.
    for u in db.scalars(select(ChangeSet).where(ChangeSet.target_id == cs.id, ChangeSet.kind == "annulla", ChangeSet.undone.is_(False))):
        u.undone = True


assert set(TRACKED_TABLES) <= set(Base.metadata.tables)
