"""Cartelle di giunzione, giunzioni fibra-fibra e ODF nei nodi, con il piano di giunzione in Excel."""

import io
import re

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Building, Cable, Closure, Link, Node, Odf, OdfFront, OdfPatch, OdfPort, Splice, SpliceTray, Splitter, User
from app.routers.fiber import _node
from app.schemas import (
    ClosureIn, ClosureUpdate, OdfConnectIn, OdfIn, OdfPatchIn, OdfPortIn, OdfPortSave, OdfUpdate, SpliceCreate, SpliceUpdate, TrayIn, TrayUpdate,
)
from app.security import get_current_user
from app.services import splices as svc

router = APIRouter(prefix="/api/projects/{project_id}", tags=["splices"])


def _tray(db: Session, project_id: int, tray_id: int) -> SpliceTray:
    tray = db.get(SpliceTray, tray_id)
    if tray is None or db.get(Node, tray.node_id).project_id != project_id:
        raise HTTPException(status_code=404, detail="Cartella non trovata")
    return tray


def _splice(db: Session, project_id: int, splice_id: int) -> Splice:
    splice = db.get(Splice, splice_id)
    if splice is None or db.get(Node, splice.node_id).project_id != project_id:
        raise HTTPException(status_code=404, detail="Giunzione non trovata")
    return splice


def _closure(db: Session, project_id: int, closure_id: int) -> Closure:
    closure = db.get(Closure, closure_id)
    if closure is None or db.get(Node, closure.node_id).project_id != project_id:
        raise HTTPException(status_code=404, detail="Muffola non trovata")
    return closure


def _closure_name(c: Closure) -> str:
    return f"Muffola {c.number}" + (f" ({c.name})" if c.name else "")


def _tray_name(db: Session, tray: SpliceTray) -> str:
    if tray.closure_id is None:
        return f"La cartella {tray.number}"
    return f"La cartella {tray.number} della muffola {db.get(Closure, tray.closure_id).number}"


def _check_room(db: Session, closure: Closure, extra: int = 1) -> None:
    if closure.max_trays is None:
        return
    count = db.scalar(select(func.count(SpliceTray.id)).where(SpliceTray.closure_id == closure.id)) or 0
    if count + extra > closure.max_trays:
        raise HTTPException(
            status_code=409, detail=f"{_closure_name(closure)} contiene al massimo {closure.max_trays} cartelle (ne ha {count})"
        )


def _place(db: Session, splice: Splice, tray: SpliceTray | None, position: int | None) -> None:
    """Assegna cartella e posizione (prima libera se non indicata)."""
    if tray is None:
        splice.tray_id = splice.position = None
        return
    if tray.node_id != splice.node_id:
        raise HTTPException(status_code=422, detail="La cartella è in un altro nodo")
    if position is None:
        slot = svc.free_slot(db, splice.node_id, tray)
        if slot is None:
            raise HTTPException(status_code=409, detail=f"{_tray_name(db, tray)} è piena ({tray.capacity} giunti)")
        position = slot[1]
    if position > tray.capacity:
        raise HTTPException(status_code=422, detail=f"{_tray_name(db, tray)} ha {tray.capacity} posizioni")
    other = db.scalar(select(Splice).where(Splice.tray_id == tray.id, Splice.position == position, Splice.id != splice.id))
    if other is not None:
        raise HTTPException(status_code=409, detail=f"La posizione {position} di {_tray_name(db, tray).lower()} è occupata")
    splice.tray_id, splice.position = tray.id, position



def _splitter_name(sp: Splitter | None, codes: dict[int, str]) -> str:
    if sp is None:
        return "splitter"
    return f"splitter 1:{sp.ratio} in {codes.get(sp.node_id) or 'nodo'}"


def node_splitters(db: Session, node: Node, end, codes: dict[int, str]) -> list[dict]:
    """Splitter del nodo per la vista a colonne: da dove arriva l'ingresso e dove vanno le uscite, con la fibra
    del cavo che entra o esce dal nodo (se c'è: tra due splitter dello stesso nodo non c'è cavo)."""
    splitters = list(db.scalars(select(Splitter).where(Splitter.node_id == node.id).order_by(Splitter.level, Splitter.id)))
    out = []
    for i, sp in enumerate(splitters, start=1):
        feed = db.scalar(select(Link).where(Link.target_splitter_id == sp.id))
        input_ = None
        if feed is not None:
            last = feed.fibers[-1] if feed.fibers else None
            if feed.source_splitter_id is not None:
                src = db.get(Splitter, feed.source_splitter_id)
                source = f"Uscita {feed.source_output} dello {_splitter_name(src, codes)}"
            else:
                source = f"OLT {codes.get(feed.source_node_id) or ''} · porta PON {feed.olt_port}".replace("  ", " ")
            input_ = {"source": source,
                      "end": end(last.cable_id, last.fiber) if last is not None and last.to_node_id == node.id else None}
        children = {
            lk.source_output: lk
            for lk in db.scalars(select(Link).where(Link.source_splitter_id == sp.id))
        }
        outputs = []
        for o in range(1, sp.ratio + 1):
            lk = children.get(o)
            if lk is None:
                outputs.append({"output": o, "target": None, "end": None})
                continue
            first = lk.fibers[0] if lk.fibers else None
            target = db.get(Splitter, lk.target_splitter_id)
            outputs.append({
                "output": o,
                "target": _splitter_name(target, codes),
                "end": end(first.cable_id, first.fiber) if first is not None and first.from_node_id == node.id else None,
            })
        out.append({"id": sp.id, "number": i, "ratio": sp.ratio, "level": sp.level, "loss_db": sp.loss_db,
                    "input": input_, "outputs": outputs})
    return out


def node_splice_plan(db: Session, node: Node) -> dict:
    conflicts = svc.sync_node(db, node.id)
    db.commit()
    codes = dict(db.execute(select(Node.id, Node.code).where(Node.project_id == node.project_id)).all())
    cables = {c.id: c for c in svc.node_cables(db, node)}

    def end(cable_id: int, fiber: int) -> dict:
        c = cables.get(cable_id) or db.get(Cable, cable_id)
        far = c.end_node_id if c.start_node_id == node.id else c.start_node_id
        return {"cable_id": c.id, "cable_code": c.code, "toward": codes.get(far), **svc.fiber_info(fiber, c)}

    closure_list = svc.closures(db, node.id)
    closure_numbers = {c.id: c.number for c in closure_list}
    tray_list = svc.trays(db, node.id)
    numbers = {t.id: t.number for t in tray_list}
    order = {t.id: i for i, t in enumerate(tray_list)}
    labels = {t.id: svc.tray_label(t, closure_numbers) for t in tray_list}
    short_labels = {t.id: svc.tray_label(t, closure_numbers, short=True) for t in tray_list}
    splices = sorted(
        svc.node_splices(db, node.id),
        key=lambda s: (s.tray_id is None, order.get(s.tray_id, 0), s.position or 0, s.id),
    )
    used = {t.id: 0 for t in tray_list}
    for s in splices:
        if s.tray_id in used:
            used[s.tray_id] += 1
    status_map = svc.fiber_status(db, node)
    ports_by_odf: dict[int, list[OdfPort]] = {}
    for p in svc.odf_ports(db, node.id):
        ports_by_odf.setdefault(p.odf_id, []).append(p)
    odf_list = svc.odfs(db, node.id)
    odf_by_id = {o.id: o for o in odf_list}
    fiber_on = {(p.odf_id, p.port): p for ps in ports_by_odf.values() for p in ps}

    def port_ref(odf_id: int, port: int) -> dict:
        o = odf_by_id[odf_id]
        p = fiber_on.get((odf_id, port))
        return {"odf_id": o.id, "odf_number": o.number, "odf_name": o.name, "port": port,
                "end": end(p.cable_id, p.fiber) if p else None}

    patches = list(db.scalars(select(OdfPatch).where(OdfPatch.node_id == node.id).order_by(OdfPatch.id)))
    splitter_list = node_splitters(db, node, end, codes)
    splitter_by_id = {sp["id"]: sp for sp in splitter_list}
    pon_targets = {
        lk.olt_port: _splitter_name(db.get(Splitter, lk.target_splitter_id), codes)
        for lk in db.scalars(select(Link).where(Link.source_node_id == node.id, Link.olt_port.is_not(None)))
    }
    fronts_by_odf: dict[int, list[OdfFront]] = {}
    for f in db.scalars(
        select(OdfFront).join(Odf, Odf.id == OdfFront.odf_id).where(Odf.node_id == node.id).order_by(OdfFront.port)
    ):
        fronts_by_odf.setdefault(f.odf_id, []).append(f)
    notes_at = {(f.odf_id, f.port): f.notes for fs in fronts_by_odf.values() for f in fs}

    def front_label(f: OdfFront) -> str | None:
        if f.kind == "pon":
            target = pon_targets.get(f.olt_port)
            return f"Porta PON {f.olt_port}" + (f" → {target}" if target else "")
        if f.kind == "splitter":
            sp = splitter_by_id.get(f.splitter_id)
            name = f"Splitter {sp['number']} (1:{sp['ratio']})" if sp else "Splitter"
            return f"{name} · " + ("ingresso" if f.splitter_port == 0 else f"uscita {f.splitter_port}")
        return None
    units_served = db.scalar(select(func.coalesce(func.sum(Building.units), 0)).where(Building.pte_node_id == node.id)) or 0
    return {
        "node_id": node.id,
        "node_code": node.code,
        "node_kind": node.kind,
        "can_have_closures": node.kind in svc.CLOSURE_NODE_KINDS,
        "closures": [
            {
                "id": c.id, "number": c.number, "name": c.name, "model": c.model, "max_trays": c.max_trays, "notes": c.notes,
                "trays": sum(1 for t in tray_list if t.closure_id == c.id),
            }
            for c in closure_list
        ],
        "trays": [
            {"id": t.id, "number": t.number, "capacity": t.capacity, "used": used[t.id], "closure_id": t.closure_id,
             "closure_number": closure_numbers.get(t.closure_id), "label": labels[t.id]}
            for t in tray_list
        ],
        "splices": [
            {
                "id": s.id,
                "tray_id": s.tray_id,
                "tray_number": numbers.get(s.tray_id),
                "tray_label": labels.get(s.tray_id),
                "tray_short": short_labels.get(s.tray_id),
                "position": s.position,
                "kind": s.kind,
                "notes": s.notes,
                "a": end(s.cable_a_id, s.fiber_a),
                "b": end(s.cable_b_id, s.fiber_b),
            }
            for s in splices
        ],
        "cables": [
            {
                "id": c.id,
                "code": c.code,
                "fiber_count": c.fiber_count,
                "toward": codes.get(c.end_node_id if c.start_node_id == node.id else c.start_node_id),
                "fibers": [{**svc.fiber_info(n, c), "status": status_map[c.id][n]} for n in range(1, c.fiber_count + 1)],
            }
            for c in cables.values()
        ],
        "odfs": [
            {
                "id": o.id,
                "number": o.number,
                "capacity": o.capacity,
                "name": o.name,
                "used": len(ports_by_odf.get(o.id, [])),
                "ports": [
                    {"id": p.id, "port": p.port, "notes": notes_at.get((o.id, p.port)), "end": end(p.cable_id, p.fiber)}
                    for p in ports_by_odf.get(o.id, [])
                ],
                "fronts": [
                    {"port": f.port, "kind": f.kind, "olt_port": f.olt_port, "splitter_id": f.splitter_id,
                     "splitter_port": f.splitter_port, "label": front_label(f), "notes": f.notes}
                    for f in fronts_by_odf.get(o.id, [])
                ],
            }
            for o in odf_list
        ],
        "pon_ports": [{"port": k, "target": v} for k, v in sorted(pon_targets.items())],
        "patches": [
            {"id": x.id, "notes": x.notes, "a": port_ref(x.odf_a_id, x.port_a), "b": port_ref(x.odf_b_id, x.port_b)}
            for x in patches
        ],
        "splitters": splitter_list,
        "units_served": int(units_served),
        "conflicts": [
            {"message": f"Il percorso ottico richiede {svc.fiber_label(cables[a[0]], a[1])} → "
                        f"{svc.fiber_label(cables[b[0]], b[1])}, ma una delle due fibre è già giuntata a mano",
             "splice_id": c["splice_id"]}
            for c in conflicts
            for a, b in [c["pair"]]
        ],
        "colors": [{"name": n, "hex": h} for n, h in svc.COLORS],
    }


@router.get("/nodes/{node_id}/splices")
def get_splices(project_id: int, node_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """Piano di giunzione del nodo. Allinea prima le giunzioni automatiche ai percorsi ottici."""
    return node_splice_plan(db, _node(db, project_id, node_id))


def _default_closure(db: Session, node: Node) -> Closure | None:
    """Muffola in cui va una cartella aggiunta senza dire dove: l'ultima con posto, se il nodo ha muffole."""
    candidates = svc.closures(db, node.id)
    if not candidates:
        return None
    for c in reversed(candidates):
        count = db.scalar(select(func.count(SpliceTray.id)).where(SpliceTray.closure_id == c.id)) or 0
        if c.max_trays is None or count < c.max_trays:
            return c
    raise HTTPException(status_code=409, detail="Le muffole di questo nodo sono piene: aggiungi una muffola o alza il numero di cartelle")


@router.post("/nodes/{node_id}/trays", status_code=status.HTTP_201_CREATED)
def add_tray(project_id: int, node_id: int, data: TrayIn, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    node = _node(db, project_id, node_id)
    if data.closure_id is not None:
        closure = _closure(db, project_id, data.closure_id)
        if closure.node_id != node.id:
            raise HTTPException(status_code=422, detail="La muffola è in un altro nodo")
        _check_room(db, closure)
    else:
        closure = _default_closure(db, node)
    closure_id = closure.id if closure else None
    db.add(SpliceTray(node_id=node.id, closure_id=closure_id, number=svc.next_tray_number(db, node.id, closure_id), capacity=data.capacity))
    db.flush()
    svc.fill_trays(db, node.id)
    db.commit()
    return node_splice_plan(db, node)


@router.patch("/splice-trays/{tray_id}")
def update_tray(project_id: int, tray_id: int, data: TrayUpdate, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    tray = _tray(db, project_id, tray_id)
    if data.capacity is not None:
        highest = db.scalar(select(func.max(Splice.position)).where(Splice.tray_id == tray.id)) or 0
        if data.capacity < highest:
            raise HTTPException(status_code=409, detail=f"{_tray_name(db, tray)} usa già la posizione {highest}: sposta prima quei giunti")
        tray.capacity = data.capacity
    if "closure_id" in data.model_fields_set and data.closure_id != tray.closure_id:
        old = tray.closure_id
        if data.closure_id is not None:
            closure = _closure(db, project_id, data.closure_id)
            if closure.node_id != tray.node_id:
                raise HTTPException(status_code=422, detail="La muffola è in un altro nodo")
            _check_room(db, closure)
        number = svc.next_tray_number(db, tray.node_id, data.closure_id)
        tray.closure_id, tray.number = data.closure_id, number
        db.flush()
        svc.renumber_trays(db, tray.node_id, old)
    db.flush()
    svc.fill_trays(db, tray.node_id)
    db.commit()
    return node_splice_plan(db, db.get(Node, tray.node_id))


@router.delete("/splice-trays/{tray_id}")
def delete_tray(project_id: int, tray_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """Elimina la cartella: le sue giunzioni restano, senza cartella. Le altre cartelle della muffola vengono rinumerate."""
    tray = _tray(db, project_id, tray_id)
    node = db.get(Node, tray.node_id)
    closure_id = tray.closure_id
    for s in db.scalars(select(Splice).where(Splice.tray_id == tray.id)):
        s.tray_id = s.position = None
    db.flush()
    db.delete(tray)
    db.flush()
    svc.renumber_trays(db, node.id, closure_id)
    db.commit()
    return node_splice_plan(db, node)


# --- muffole dentro i nodi ----------------------------------------------------


@router.post("/nodes/{node_id}/closures", status_code=status.HTTP_201_CREATED)
def add_closure(project_id: int, node_id: int, data: ClosureIn, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """Mette una muffola nel nodo, con le cartelle iniziali. Alla prima muffola, le cartelle già nel nodo ci entrano dentro."""
    node = _node(db, project_id, node_id)
    if node.kind == "muffola":
        raise HTTPException(status_code=422, detail="Questo nodo è già una muffola: aggiungi direttamente le cartelle")
    if node.kind not in svc.CLOSURE_NODE_KINDS:
        raise HTTPException(status_code=422, detail="Una muffola va in un pozzetto, un palo, un armadio, un PTE o un POP")
    first = not svc.closures(db, node.id)
    loose = [t for t in svc.trays(db, node.id) if t.closure_id is None] if first else []
    if data.max_trays is not None and len(loose) + data.trays > data.max_trays:
        raise HTTPException(
            status_code=409,
            detail=f"La muffola contiene al massimo {data.max_trays} cartelle, ma ne servono {len(loose) + data.trays}",
        )
    number = (db.scalar(select(func.max(Closure.number)).where(Closure.node_id == node.id)) or 0) + 1
    closure = Closure(node_id=node.id, number=number, name=data.name, model=data.model, max_trays=data.max_trays, notes=data.notes)
    db.add(closure)
    db.flush()
    for t in loose:
        t.closure_id = closure.id
    for i in range(data.trays):
        db.add(SpliceTray(node_id=node.id, closure_id=closure.id, number=len(loose) + i + 1, capacity=data.tray_capacity))
    db.flush()
    svc.fill_trays(db, node.id)
    db.commit()
    return node_splice_plan(db, node)


@router.patch("/closures/{closure_id}")
def update_closure(
    project_id: int, closure_id: int, data: ClosureUpdate, _: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    closure = _closure(db, project_id, closure_id)
    changes = data.model_dump(exclude_unset=True)
    if changes.get("max_trays") is not None:
        count = db.scalar(select(func.count(SpliceTray.id)).where(SpliceTray.closure_id == closure.id)) or 0
        if changes["max_trays"] < count:
            raise HTTPException(status_code=409, detail=f"{_closure_name(closure)} ha già {count} cartelle")
    for key, value in changes.items():
        setattr(closure, key, value.strip() or None if isinstance(value, str) else value)
    db.commit()
    return node_splice_plan(db, db.get(Node, closure.node_id))


@router.delete("/closures/{closure_id}")
def delete_closure(project_id: int, closure_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """Toglie la muffola con le sue cartelle: le giunzioni restano nel nodo (quelle dei percorsi tornano nei posti liberi
    rimasti, le altre senza cartella). Le altre muffole vengono rinumerate."""
    closure = _closure(db, project_id, closure_id)
    node = db.get(Node, closure.node_id)
    tray_ids = select(SpliceTray.id).where(SpliceTray.closure_id == closure.id)
    for s in db.scalars(select(Splice).where(Splice.tray_id.in_(tray_ids))):
        s.tray_id = s.position = None
    db.flush()
    for t in db.scalars(select(SpliceTray).where(SpliceTray.closure_id == closure.id)):
        db.delete(t)
    db.flush()
    db.delete(closure)
    db.flush()
    for i, c in enumerate(svc.closures(db, node.id), start=1):
        c.number = i
    db.commit()
    return node_splice_plan(db, node)


@router.post("/nodes/{node_id}/splices", status_code=status.HTTP_201_CREATED)
def add_splice(project_id: int, node_id: int, data: SpliceCreate, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    node = _node(db, project_id, node_id)
    svc.sync_node(db, node.id)
    a, b = (data.a.cable_id, data.a.fiber), (data.b.cable_id, data.b.fiber)
    try:
        svc.check_manual(db, node, a, b)
    except svc.SpliceError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    splice = Splice(node_id=node.id, cable_a_id=a[0], fiber_a=a[1], cable_b_id=b[0], fiber_b=b[1], kind="manuale", notes=data.notes)
    db.add(splice)
    db.flush()
    if data.tray_id is not None:
        _place(db, splice, _tray(db, project_id, data.tray_id), data.position)
    else:
        slot = svc.free_slot(db, node.id)
        if slot:
            splice.tray_id, splice.position = slot
    db.commit()
    return node_splice_plan(db, node)


@router.patch("/splices/{splice_id}")
def move_splice(project_id: int, splice_id: int, data: SpliceUpdate, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    splice = _splice(db, project_id, splice_id)
    if "tray_id" in data.model_fields_set or "position" in data.model_fields_set:
        tray = _tray(db, project_id, data.tray_id) if data.tray_id is not None else None
        _place(db, splice, tray, data.position)
    if "notes" in data.model_fields_set:
        splice.notes = data.notes
    db.commit()
    return node_splice_plan(db, db.get(Node, splice.node_id))


@router.delete("/splices/{splice_id}")
def delete_splice(project_id: int, splice_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    splice = _splice(db, project_id, splice_id)
    if splice.kind == "auto":
        raise HTTPException(
            status_code=409,
            detail="Questa giunzione fa parte di un percorso ottico: per toglierla scollega lo splitter che la usa",
        )
    node = db.get(Node, splice.node_id)
    db.delete(splice)
    db.commit()
    return node_splice_plan(db, node)


# --- ODF ------------------------------------------------------------------------


def _odf(db: Session, project_id: int, odf_id: int) -> Odf:
    odf = db.get(Odf, odf_id)
    if odf is None or db.get(Node, odf.node_id).project_id != project_id:
        raise HTTPException(status_code=404, detail="ODF non trovato")
    return odf


def _odf_label(odf: Odf) -> str:
    return f"ODF {odf.number}" + (f" ({odf.name})" if odf.name else "")


def _free_ports(db: Session, odf: Odf, start: int = 1) -> list[int]:
    taken = set(db.scalars(select(OdfPort.port).where(OdfPort.odf_id == odf.id)))
    return [p for p in range(max(1, start), odf.capacity + 1) if p not in taken]


@router.post("/nodes/{node_id}/odfs", status_code=status.HTTP_201_CREATED)
def add_odf(project_id: int, node_id: int, data: OdfIn, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    node = _node(db, project_id, node_id)
    if node.kind == "ont":
        raise HTTPException(status_code=422, detail="Un ODF non si mette in una ONT")
    number = (db.scalar(select(func.max(Odf.number)).where(Odf.node_id == node.id)) or 0) + 1
    db.add(Odf(node_id=node.id, number=number, capacity=data.capacity, name=(data.name or "").strip() or None))
    db.commit()
    return node_splice_plan(db, node)


@router.patch("/odfs/{odf_id}")
def update_odf(project_id: int, odf_id: int, data: OdfUpdate, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    odf = _odf(db, project_id, odf_id)
    if data.capacity is not None:
        highest = max(
            db.scalar(select(func.max(OdfPort.port)).where(OdfPort.odf_id == odf.id)) or 0,
            db.scalar(select(func.max(OdfPatch.port_a)).where(OdfPatch.odf_a_id == odf.id)) or 0,
            db.scalar(select(func.max(OdfPatch.port_b)).where(OdfPatch.odf_b_id == odf.id)) or 0,
            db.scalar(select(func.max(OdfFront.port)).where(OdfFront.odf_id == odf.id, OdfFront.kind.is_not(None))) or 0,
        )
        if data.capacity < highest:
            raise HTTPException(status_code=409, detail=f"L'{_odf_label(odf)} usa già la porta {highest}: libera prima quelle porte")
        odf.capacity = data.capacity
    if "name" in data.model_fields_set:
        odf.name = (data.name or "").strip() or None
    db.commit()
    return node_splice_plan(db, db.get(Node, odf.node_id))


@router.delete("/odfs/{odf_id}")
def delete_odf(project_id: int, odf_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """Elimina l'ODF con i suoi collegamenti. Gli altri ODF del nodo vengono rinumerati."""
    odf = _odf(db, project_id, odf_id)
    node = db.get(Node, odf.node_id)
    db.delete(odf)
    db.flush()
    for i, o in enumerate(svc.odfs(db, node.id), start=1):
        o.number = i
    db.commit()
    return node_splice_plan(db, node)


@router.post("/odfs/{odf_id}/ports", status_code=status.HTTP_201_CREATED)
def add_odf_port(project_id: int, odf_id: int, data: OdfPortIn, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    odf = _odf(db, project_id, odf_id)
    node = db.get(Node, odf.node_id)
    try:
        svc.check_odf_fiber(db, node, (data.cable_id, data.fiber))
    except svc.SpliceError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    port = data.port
    if port is None:
        free = _free_ports(db, odf)
        if not free:
            raise HTTPException(status_code=409, detail=f"L'{_odf_label(odf)} è pieno ({odf.capacity} porte)")
        port = free[0]
    if port > odf.capacity:
        raise HTTPException(status_code=422, detail=f"L'{_odf_label(odf)} ha {odf.capacity} porte")
    if db.scalar(select(OdfPort.id).where(OdfPort.odf_id == odf.id, OdfPort.port == port)):
        raise HTTPException(status_code=409, detail=f"La porta {port} dell'{_odf_label(odf)} è occupata")
    db.add(OdfPort(odf_id=odf.id, port=port, cable_id=data.cable_id, fiber=data.fiber))
    if data.notes and data.notes.strip():
        row = db.scalar(select(OdfFront).where(OdfFront.odf_id == odf.id, OdfFront.port == port))
        if row is None:
            db.add(OdfFront(odf_id=odf.id, port=port, notes=data.notes.strip()))
        else:
            row.notes = data.notes.strip()
    db.commit()
    return node_splice_plan(db, node)


@router.post("/odfs/{odf_id}/connect")
def connect_odf_cable(project_id: int, odf_id: int, data: OdfConnectIn, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """Attesta in ordine sulle porte libere le fibre del cavo non ancora giuntate né su un ODF."""
    odf = _odf(db, project_id, odf_id)
    node = db.get(Node, odf.node_id)
    cable = next((c for c in svc.node_cables(db, node) if c.id == data.cable_id), None)
    if cable is None:
        raise HTTPException(status_code=422, detail="Il cavo non arriva in questo nodo")
    status_map = svc.fiber_status(db, node)[cable.id]
    fibers = [n for n in range(data.from_fiber, cable.fiber_count + 1) if status_map[n] not in ("giuntata", "odf")]
    if data.count is not None:
        fibers = fibers[: data.count]
    ports = _free_ports(db, odf, data.start_port)
    if not fibers:
        raise HTTPException(status_code=409, detail=f"Il cavo {cable.code} non ha fibre libere da attestare")
    if not ports:
        raise HTTPException(status_code=409, detail=f"L'{_odf_label(odf)} non ha porte libere")
    for port, fiber in zip(ports, fibers, strict=False):
        db.add(OdfPort(odf_id=odf.id, port=port, cable_id=cable.id, fiber=fiber))
    db.commit()
    return node_splice_plan(db, node)


@router.post("/nodes/{node_id}/odf-patches", status_code=status.HTTP_201_CREATED)
def add_odf_patch(project_id: int, node_id: int, data: OdfPatchIn, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """Bretella tra due porte di ODF del nodo. Ogni porta ha al massimo una bretella."""
    node = _node(db, project_id, node_id)
    ends = []
    for ref in (data.a, data.b):
        odf = _odf(db, project_id, ref.odf_id)
        if odf.node_id != node.id:
            raise HTTPException(status_code=422, detail="Le bretelle collegano ODF dello stesso nodo")
        if ref.port > odf.capacity:
            raise HTTPException(status_code=422, detail=f"L'{_odf_label(odf)} ha {odf.capacity} porte")
        busy = db.scalar(
            select(OdfPatch.id).where(
                ((OdfPatch.odf_a_id == odf.id) & (OdfPatch.port_a == ref.port))
                | ((OdfPatch.odf_b_id == odf.id) & (OdfPatch.port_b == ref.port))
            )
        )
        if busy:
            raise HTTPException(status_code=409, detail=f"La porta {ref.port} dell'{_odf_label(odf)} ha già una bretella")
        ends.append((odf.id, ref.port))
    if ends[0] == ends[1]:
        raise HTTPException(status_code=422, detail="Una bretella collega due porte diverse")
    db.add(OdfPatch(node_id=node.id, odf_a_id=ends[0][0], port_a=ends[0][1], odf_b_id=ends[1][0], port_b=ends[1][1], notes=data.notes))
    db.commit()
    return node_splice_plan(db, node)


@router.delete("/odf-patches/{patch_id}")
def delete_odf_patch(project_id: int, patch_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    patch = db.get(OdfPatch, patch_id)
    if patch is None:
        raise HTTPException(status_code=404, detail="Bretella non trovata")
    node = _node(db, project_id, patch.node_id)
    db.delete(patch)
    db.commit()
    return node_splice_plan(db, node)


def _patch_at(db: Session, odf_id: int, port: int) -> OdfPatch | None:
    return db.scalar(
        select(OdfPatch).where(
            ((OdfPatch.odf_a_id == odf_id) & (OdfPatch.port_a == port)) | ((OdfPatch.odf_b_id == odf_id) & (OdfPatch.port_b == port))
        )
    )


@router.put("/odfs/{odf_id}/ports/{port}")
def save_odf_port(
    project_id: int, odf_id: int, port: int, data: OdfPortSave, _: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    """Salva una porta ODF come nella sua scheda: retro (la fibra del cavo), fronte (porta PON, porta di un altro ODF
    con una bretella, porta di splitter o niente) e note. Se qualcosa non va non cambia nulla."""
    odf = _odf(db, project_id, odf_id)
    node = db.get(Node, odf.node_id)
    if not 1 <= port <= odf.capacity:
        raise HTTPException(status_code=422, detail=f"L'{_odf_label(odf)} ha {odf.capacity} porte")
    here = f"porta {port} dell'{_odf_label(odf)}"
    odf_ids = [o.id for o in svc.odfs(db, node.id)]
    front = data.front

    # Retro: la fibra del cavo attestata sulla porta.
    current = db.scalar(select(OdfPort).where(OdfPort.odf_id == odf.id, OdfPort.port == port))
    wanted = (data.back.cable_id, data.back.fiber) if data.back else None
    if current is not None and (current.cable_id, current.fiber) != wanted:
        db.delete(current)
        db.flush()
        current = None
    if wanted is not None and current is None:
        cable = next((c for c in svc.node_cables(db, node) if c.id == wanted[0]), None)
        if cable is None:
            raise HTTPException(status_code=422, detail="Il cavo non arriva in questo nodo")
        if wanted[1] > cable.fiber_count:
            raise HTTPException(status_code=422, detail=f"Il cavo {cable.code} ha {cable.fiber_count} fibre")
        try:
            svc.check_odf_fiber(db, node, wanted)
        except svc.SpliceError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        db.add(OdfPort(odf_id=odf.id, port=port, cable_id=wanted[0], fiber=wanted[1]))

    # Fronte verso un altro ODF: è una bretella.
    patch = _patch_at(db, odf.id, port)
    if front.kind == "odf":
        if front.odf_id is None or front.port is None:
            raise HTTPException(status_code=422, detail="Scegli l'ODF e la porta da collegare")
        other = _odf(db, project_id, front.odf_id)
        if other.node_id != node.id:
            raise HTTPException(status_code=422, detail="Le bretelle collegano ODF dello stesso nodo")
        if front.port > other.capacity:
            raise HTTPException(status_code=422, detail=f"L'{_odf_label(other)} ha {other.capacity} porte")
        if (other.id, front.port) == (odf.id, port):
            raise HTTPException(status_code=422, detail="Una bretella collega due porte diverse")
        ends = {(patch.odf_a_id, patch.port_a), (patch.odf_b_id, patch.port_b)} if patch else set()
        if (other.id, front.port) not in ends:
            if patch is not None:
                db.delete(patch)
                db.flush()
            there = f"La porta {front.port} dell'{_odf_label(other)}"
            if _patch_at(db, other.id, front.port):
                raise HTTPException(status_code=409, detail=f"{there} ha già una bretella")
            busy = db.scalar(select(OdfFront).where(OdfFront.odf_id == other.id, OdfFront.port == front.port, OdfFront.kind.is_not(None)))
            if busy is not None:
                raise HTTPException(status_code=409, detail=f"{there} ha già il fronte collegato")
            db.add(OdfPatch(node_id=node.id, odf_a_id=odf.id, port_a=port, odf_b_id=other.id, port_b=front.port))
    elif patch is not None:
        db.delete(patch)
        db.flush()

    # Fronte verso una porta PON o uno splitter, e note.
    kind = front.kind if front.kind in ("pon", "splitter") else None
    row = db.scalar(select(OdfFront).where(OdfFront.odf_id == odf.id, OdfFront.port == port))
    olt_port = splitter_id = splitter_port = None
    if kind == "pon":
        if front.olt_port is None:
            raise HTTPException(status_code=422, detail="Scegli la porta PON")
        olt_port = front.olt_port
        clash = db.scalar(
            select(OdfFront).where(OdfFront.odf_id.in_(odf_ids), OdfFront.kind == "pon", OdfFront.olt_port == olt_port)
        )
        if clash is not None and clash is not row:
            o = db.get(Odf, clash.odf_id)
            raise HTTPException(status_code=409, detail=f"La porta PON {olt_port} è già sulla porta {clash.port} dell'{_odf_label(o)}")
    elif kind == "splitter":
        sp = db.get(Splitter, front.splitter_id) if front.splitter_id is not None else None
        if sp is None or sp.node_id != node.id:
            raise HTTPException(status_code=422, detail="Scegli uno splitter di questo nodo")
        if front.splitter_port is None or front.splitter_port > sp.ratio:
            raise HTTPException(status_code=422, detail=f"Lo splitter 1:{sp.ratio} ha l'ingresso e {sp.ratio} uscite")
        splitter_id, splitter_port = sp.id, front.splitter_port
        clash = db.scalar(select(OdfFront).where(OdfFront.splitter_id == sp.id, OdfFront.splitter_port == splitter_port))
        if clash is not None and clash is not row:
            o = db.get(Odf, clash.odf_id)
            what = "L'ingresso" if splitter_port == 0 else f"L'uscita {splitter_port}"
            raise HTTPException(status_code=409, detail=f"{what} dello splitter è già sulla porta {clash.port} dell'{_odf_label(o)}")
    notes = (data.notes or "").strip() or None
    if kind is None and notes is None:
        if row is not None:
            db.delete(row)
    else:
        if row is None:
            row = OdfFront(odf_id=odf.id, port=port)
            db.add(row)
        row.kind, row.olt_port, row.splitter_id, row.splitter_port, row.notes = kind, olt_port, splitter_id, splitter_port, notes
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=f"Non riesco a salvare la {here}: è cambiata nel frattempo") from exc
    return node_splice_plan(db, node)


@router.delete("/odf-ports/{port_id}")
def delete_odf_port(project_id: int, port_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    port = db.get(OdfPort, port_id)
    odf = _odf(db, project_id, port.odf_id) if port is not None else None
    if port is None or odf is None:
        raise HTTPException(status_code=404, detail="Porta non trovata")
    db.delete(port)
    db.commit()
    return node_splice_plan(db, db.get(Node, odf.node_id))


# --- piano di giunzione in Excel --------------------------------------------------

HEADERS = ["Cartella", "Pos.", "Cavo A", "Verso", "Tubetto A", "Fibra A", "Cavo B", "Verso", "Tubetto B", "Fibra B", "Tipo", "Note"]


def _fill(hex_: str) -> PatternFill:
    return PatternFill("solid", fgColor=hex_.lstrip("#").upper())


def splice_plan_rows(plan: dict) -> list[list]:
    rows = []
    for s in plan["splices"]:
        a, b = s["a"], s["b"]
        rows.append([
            s["tray_short"] or "—", s["position"] or "—",
            a["cable_code"], a["toward"], f"T{a['tube']} {a['tube_color']}", f"F{a['fiber']} {a['color']}",
            b["cable_code"], b["toward"], f"T{b['tube']} {b['tube_color']}", f"F{b['fiber']} {b['color']}",
            "automatica" if s["kind"] == "auto" else "manuale", s["notes"] or "",
        ])
    return rows


ODF_HEADERS = ["ODF", "Porta", "Cavo", "Verso", "Tubetto", "Fibra", "Fronte", "Note"]


def _port_name(ref: dict) -> str:
    fiber = f" ({ref['end']['cable_code']} F{ref['end']['fiber']})" if ref["end"] else ""
    return f"ODF {ref['odf_number']} porta {ref['port']}{fiber}"


def odf_port_list(plan: dict) -> list[tuple[dict, dict | None, dict | None]]:
    """(ODF, porta con fibra o None, porta collegata dalla bretella o None) per ogni porta usata: fibra sul retro,
    bretella o altro sul fronte, note."""
    patch_of: dict[tuple[int, int], tuple[dict, str | None]] = {}
    for x in plan.get("patches", []):
        patch_of[(x["a"]["odf_id"], x["a"]["port"])] = (x["b"], x["notes"])
        patch_of[(x["b"]["odf_id"], x["b"]["port"])] = (x["a"], x["notes"])
    out = []
    for o in plan.get("odfs", []):
        fibers = {p["port"]: p for p in o["ports"]}
        fronts = {f["port"]: f for f in o.get("fronts", [])}
        for port in sorted(set(fibers) | set(fronts) | {k[1] for k in patch_of if k[0] == o["id"]}):
            f = fronts.get(port)
            p = dict(fibers.get(port) or {"port": port, "end": None})
            p["notes"] = f["notes"] if f else None
            p["front"] = f["label"] if f else None
            out.append((o, p, patch_of.get((o["id"], port))))
    return out


def odf_plan_rows(plan: dict) -> list[list]:
    rows = []
    for o, p, patch in odf_port_list(plan):
        label = f"ODF {o['number']}" + (f" {o['name']}" if o["name"] else "") + f" ({o['capacity']})"
        e = p["end"]
        notes = " · ".join(n for n in (p["notes"], patch[1] if patch else None) if n)
        rows.append([
            label, p["port"],
            e["cable_code"] if e else "—", e["toward"] if e else "",
            f"T{e['tube']} {e['tube_color']}" if e else "", f"F{e['fiber']} {e['color']}" if e else "",
            ("Bretella → " + _port_name(patch[0])) if patch else (p.get("front") or ""), notes,
        ])
    return rows


def write_plan_sheet(ws, plan: dict) -> None:
    ws.append([f"Piano di giunzione · {plan['node_code'] or ''}"])
    ws["A1"].font = Font(bold=True, size=13)
    closures = plan.get("closures", [])
    head = ""
    if closures:
        names = "; ".join(
            f"M{c['number']}" + "".join(f" {x}" for x in (c["name"], c["model"]) if x) + f" ({c['trays']} cartelle)" for c in closures
        )
        head = f"{len(closures)} {'muffola' if len(closures) == 1 else 'muffole'}: {names} · "
    ws.append([f"{head}{len(plan['trays'])} cartelle, {len(plan['splices'])} giunzioni"])
    ws.append([])
    ws.append(HEADERS)
    for cell in ws[4]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = _fill("#1f2933")
    for s, values in zip(plan["splices"], splice_plan_rows(plan), strict=True):
        a, b = s["a"], s["b"]
        ws.append(values)
        row = ws.max_row
        for col, info, key in ((5, a, "tube_hex"), (6, a, "hex"), (9, b, "tube_hex"), (10, b, "hex")):
            ws.cell(row, col).fill = _fill(info[key])
            if info[key] in ("#212529", "#1c7ed6", "#7048e8", "#8b5a2b", "#e03131", "#2f9e44"):
                ws.cell(row, col).font = Font(color="FFFFFF")
    for col, width in zip("ABCDEFGHIJKL", (9, 6, 10, 10, 14, 16, 10, 10, 14, 16, 11, 30), strict=True):
        ws.column_dimensions[col].width = width
    ws.freeze_panes = "A5"
    odf_rows = odf_plan_rows(plan)
    if odf_rows:
        ws.append([])
        ws.append([f"ODF · {len(plan['odfs'])} pannelli, {sum(o['used'] for o in plan['odfs'])} fibre attestate, {len(plan['patches'])} bretelle"])
        ws.cell(ws.max_row, 1).font = Font(bold=True, size=12)
        ws.append(ODF_HEADERS)
        for cell in ws[ws.max_row]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = _fill("#1f2933")
        for (_, p, _), values in zip(odf_port_list(plan), odf_rows, strict=True):
            ws.append(values)
            row = ws.max_row
            if p["end"] is None:
                continue
            for col, key in ((5, "tube_hex"), (6, "hex")):
                ws.cell(row, col).fill = _fill(p["end"][key])
                if p["end"][key] in ("#212529", "#1c7ed6", "#7048e8", "#8b5a2b", "#e03131", "#2f9e44"):
                    ws.cell(row, col).font = Font(color="FFFFFF")


@router.get("/nodes/{node_id}/splices.xlsx")
def splices_excel(project_id: int, node_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> StreamingResponse:
    node = _node(db, project_id, node_id)
    plan = node_splice_plan(db, node)
    wb = Workbook()
    ws = wb.active
    ws.title = (node.code or "Giunzioni")[:31]
    write_plan_sheet(ws, plan)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    name = re.sub(r"[^A-Za-z0-9-]+", "_", node.code or f"nodo_{node.id}")
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="giunzioni_{name}.xlsx"'},
    )
