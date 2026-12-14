"""Storico delle modifiche di un progetto, con annulla e ripristina."""

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import TRACKED_TABLES, ChangeLog, ChangeSet, User
from app.routers.projects import get_project_or_404
from app.security import get_current_user, has_permission
from app.services import history

router = APIRouter(prefix="/api/projects/{project_id}/history", tags=["history"])


class HistoryAction(BaseModel):
    """Modifica da annullare o ripristinare; senza, l'ultima dell'utente."""

    changeset_id: int | None = None


def _out(cs: ChangeSet) -> dict:
    return {
        "id": cs.id,
        "at": cs.at,
        "user_email": cs.user_email,
        "kind": cs.kind,
        "target_id": cs.target_id,
        "undone": cs.undone,
        "summary": cs.summary,
    }


def _last_undo(db: Session, project_id: int, user: User) -> ChangeSet | None:
    return db.scalar(
        select(ChangeSet)
        .where(ChangeSet.project_id == project_id, ChangeSet.user_id == user.id, ChangeSet.kind == "modifica", ChangeSet.undone.is_(False))
        .order_by(ChangeSet.id.desc())
        .limit(1)
    )


def _last_redo(db: Session, project_id: int, user: User) -> ChangeSet | None:
    """La modifica annullata per ultima dall'utente, se dopo non ha fatto altre modifiche."""
    last = db.scalar(
        select(ChangeSet)
        .where(ChangeSet.project_id == project_id, ChangeSet.user_id == user.id, ChangeSet.kind.in_(("modifica", "annulla")))
        .order_by(ChangeSet.id.desc())
        .limit(1)
    )
    if last is None or last.kind != "annulla" or last.undone or last.target_id is None:
        return None
    target = db.get(ChangeSet, last.target_id)
    return target if target is not None and target.undone else None


@router.get("")
def project_history(
    project_id: int,
    limit: int = Query(100, ge=1, le=500),
    before_id: int | None = None,
    table: str | None = None,
    pk: int | None = None,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    """Modifiche del progetto, dalla più recente. Con table e pk solo quelle che toccano quell'elemento."""
    get_project_or_404(project_id, db)
    query = select(ChangeSet).where(ChangeSet.project_id == project_id).order_by(ChangeSet.id.desc()).limit(limit)
    if before_id is not None:
        query = query.where(ChangeSet.id < before_id)
    if table is not None:
        if table not in TRACKED_TABLES or pk is None:
            raise HTTPException(status_code=422, detail="Elemento non valido")
        query = query.where(
            ChangeSet.request_id.in_(
                select(ChangeLog.request_id).where(
                    ChangeLog.project_id == project_id, ChangeLog.table_name == table, ChangeLog.pk == {"id": pk}
                )
            )
        )
    return [_out(cs) for cs in db.scalars(query)]


@router.get("/state")
def history_state(project_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """Cosa annullerebbero e ripristinerebbero i pulsanti Annulla e Ripristina per l'utente."""
    get_project_or_404(project_id, db)
    u, r = _last_undo(db, project_id, user), _last_redo(db, project_id, user)
    return {"undo": _out(u) if u else None, "redo": _out(r) if r else None}


def _target(db: Session, project_id: int, user: User, data: HistoryAction, fallback) -> ChangeSet:
    if data.changeset_id is None:
        cs = fallback(db, project_id, user)
        if cs is None:
            raise HTTPException(status_code=409, detail="Niente da annullare o ripristinare")
        return cs
    cs = db.get(ChangeSet, data.changeset_id)
    if cs is None or cs.project_id != project_id:
        raise HTTPException(status_code=404, detail="Modifica non trovata")
    if cs.kind != "modifica":
        raise HTTPException(status_code=422, detail="Si possono annullare o ripristinare solo le modifiche, non gli annullamenti")
    if cs.user_id != user.id and not has_permission(user, "disegno"):
        raise HTTPException(status_code=403, detail="Il tuo ruolo permette di annullare solo le tue modifiche")
    return cs


@router.post("/undo")
def undo(project_id: int, data: HistoryAction, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    get_project_or_404(project_id, db)
    cs = _target(db, project_id, user, data, _last_undo)
    if cs.undone:
        raise HTTPException(status_code=409, detail="Questa modifica è già annullata")
    try:
        history.undo(db, cs)
        db.commit()
    except history.HistoryConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Non si può: lo stato attuale della rete non lo permette (elementi collegati cambiati dopo).") from exc
    request.state.change_kind, request.state.change_target = "annulla", cs.id
    return _out(cs)


@router.post("/redo")
def redo(project_id: int, data: HistoryAction, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    get_project_or_404(project_id, db)
    cs = _target(db, project_id, user, data, _last_redo)
    if not cs.undone:
        raise HTTPException(status_code=409, detail="Questa modifica non è annullata")
    try:
        history.redo(db, cs)
        db.commit()
    except history.HistoryConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Non si può: lo stato attuale della rete non lo permette (elementi collegati cambiati dopo).") from exc
    request.state.change_kind, request.state.change_target = "ripristina", cs.id
    return _out(cs)
