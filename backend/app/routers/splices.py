"""Cartelle di giunzione e giunzioni fibra-fibra nei nodi, con il piano di giunzione in Excel."""

import io
import re

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Cable, Node, Splice, SpliceTray, User
from app.routers.fiber import _node
from app.schemas import SpliceCreate, SpliceUpdate, TrayIn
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
            raise HTTPException(status_code=409, detail=f"La cartella {tray.number} è piena ({tray.capacity} giunti)")
        position = slot[1]
    if position > tray.capacity:
        raise HTTPException(status_code=422, detail=f"La cartella {tray.number} ha {tray.capacity} posizioni")
    other = db.scalar(select(Splice).where(Splice.tray_id == tray.id, Splice.position == position, Splice.id != splice.id))
    if other is not None:
        raise HTTPException(status_code=409, detail=f"La posizione {position} della cartella {tray.number} è occupata")
    splice.tray_id, splice.position = tray.id, position


def node_splice_plan(db: Session, node: Node) -> dict:
    conflicts = svc.sync_node(db, node.id)
    db.commit()
    codes = dict(db.execute(select(Node.id, Node.code).where(Node.project_id == node.project_id)).all())
    cables = {c.id: c for c in svc.node_cables(db, node)}

    def end(cable_id: int, fiber: int) -> dict:
        c = cables.get(cable_id) or db.get(Cable, cable_id)
        far = c.end_node_id if c.start_node_id == node.id else c.start_node_id
        return {"cable_id": c.id, "cable_code": c.code, "toward": codes.get(far), **svc.fiber_info(fiber)}

    tray_list = svc.trays(db, node.id)
    numbers = {t.id: t.number for t in tray_list}
    splices = sorted(
        svc.node_splices(db, node.id),
        key=lambda s: (s.tray_id is None, numbers.get(s.tray_id, 0), s.position or 0, s.id),
    )
    used = {t.id: 0 for t in tray_list}
    for s in splices:
        if s.tray_id in used:
            used[s.tray_id] += 1
    status_map = svc.fiber_status(db, node)
    return {
        "node_id": node.id,
        "node_code": node.code,
        "trays": [{"id": t.id, "number": t.number, "capacity": t.capacity, "used": used[t.id]} for t in tray_list],
        "splices": [
            {
                "id": s.id,
                "tray_id": s.tray_id,
                "tray_number": numbers.get(s.tray_id),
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
                "fibers": [{**svc.fiber_info(n), "status": status_map[c.id][n]} for n in range(1, c.fiber_count + 1)],
            }
            for c in cables.values()
        ],
        "conflicts": [
            {"message": f"Il percorso ottico richiede {svc.fiber_label(cables[a[0]].code, a[1])} → "
                        f"{svc.fiber_label(cables[b[0]].code, b[1])}, ma una delle due fibre è già giuntata a mano",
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


@router.post("/nodes/{node_id}/trays", status_code=status.HTTP_201_CREATED)
def add_tray(project_id: int, node_id: int, data: TrayIn, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    node = _node(db, project_id, node_id)
    number = (db.scalar(select(func.max(SpliceTray.number)).where(SpliceTray.node_id == node.id)) or 0) + 1
    db.add(SpliceTray(node_id=node.id, number=number, capacity=data.capacity))
    db.flush()
    svc.fill_trays(db, node.id)
    db.commit()
    return node_splice_plan(db, node)


@router.patch("/splice-trays/{tray_id}")
def update_tray(project_id: int, tray_id: int, data: TrayIn, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    tray = _tray(db, project_id, tray_id)
    highest = db.scalar(select(func.max(Splice.position)).where(Splice.tray_id == tray.id)) or 0
    if data.capacity < highest:
        raise HTTPException(status_code=409, detail=f"La cartella {tray.number} usa già la posizione {highest}: sposta prima quei giunti")
    tray.capacity = data.capacity
    db.flush()
    svc.fill_trays(db, tray.node_id)
    db.commit()
    return node_splice_plan(db, db.get(Node, tray.node_id))


@router.delete("/splice-trays/{tray_id}")
def delete_tray(project_id: int, tray_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """Elimina la cartella: le sue giunzioni restano, senza cartella. Le altre cartelle vengono rinumerate."""
    tray = _tray(db, project_id, tray_id)
    node = db.get(Node, tray.node_id)
    for s in db.scalars(select(Splice).where(Splice.tray_id == tray.id)):
        s.tray_id = s.position = None
    db.flush()
    db.delete(tray)
    db.flush()
    for i, t in enumerate(svc.trays(db, node.id), start=1):
        t.number = i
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


# --- piano di giunzione in Excel --------------------------------------------------

HEADERS = ["Cartella", "Pos.", "Cavo A", "Verso", "Tubetto A", "Fibra A", "Cavo B", "Verso", "Tubetto B", "Fibra B", "Tipo", "Note"]


def _fill(hex_: str) -> PatternFill:
    return PatternFill("solid", fgColor=hex_.lstrip("#").upper())


def splice_plan_rows(plan: dict) -> list[list]:
    rows = []
    for s in plan["splices"]:
        a, b = s["a"], s["b"]
        rows.append([
            s["tray_number"] or "—", s["position"] or "—",
            a["cable_code"], a["toward"], f"T{a['tube']} {a['tube_color']}", f"F{a['fiber']} {a['color']}",
            b["cable_code"], b["toward"], f"T{b['tube']} {b['tube_color']}", f"F{b['fiber']} {b['color']}",
            "automatica" if s["kind"] == "auto" else "manuale", s["notes"] or "",
        ])
    return rows


def write_plan_sheet(ws, plan: dict) -> None:
    ws.append([f"Piano di giunzione · {plan['node_code'] or ''}"])
    ws["A1"].font = Font(bold=True, size=13)
    ws.append([f"{len(plan['trays'])} cartelle, {len(plan['splices'])} giunzioni"])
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
