"""Cartelle di giunzione, giunzioni fibra-fibra e ODF nei nodi, con il piano di giunzione in Excel."""

import io
import re

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Cable, Node, Odf, OdfPort, Splice, SpliceTray, User
from app.routers.fiber import _node
from app.schemas import OdfConnectIn, OdfIn, OdfPortIn, OdfUpdate, SpliceCreate, SpliceUpdate, TrayIn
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
    ports_by_odf: dict[int, list[OdfPort]] = {}
    for p in svc.odf_ports(db, node.id):
        ports_by_odf.setdefault(p.odf_id, []).append(p)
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
        "odfs": [
            {
                "id": o.id,
                "number": o.number,
                "capacity": o.capacity,
                "name": o.name,
                "used": len(ports_by_odf.get(o.id, [])),
                "ports": [
                    {"id": p.id, "port": p.port, "notes": p.notes, "end": end(p.cable_id, p.fiber)}
                    for p in ports_by_odf.get(o.id, [])
                ],
            }
            for o in svc.odfs(db, node.id)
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
        highest = db.scalar(select(func.max(OdfPort.port)).where(OdfPort.odf_id == odf.id)) or 0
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
    db.add(OdfPort(odf_id=odf.id, port=port, cable_id=data.cable_id, fiber=data.fiber, notes=data.notes))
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
            s["tray_number"] or "—", s["position"] or "—",
            a["cable_code"], a["toward"], f"T{a['tube']} {a['tube_color']}", f"F{a['fiber']} {a['color']}",
            b["cable_code"], b["toward"], f"T{b['tube']} {b['tube_color']}", f"F{b['fiber']} {b['color']}",
            "automatica" if s["kind"] == "auto" else "manuale", s["notes"] or "",
        ])
    return rows


ODF_HEADERS = ["ODF", "Porta", "Cavo", "Verso", "Tubetto", "Fibra", "Note"]


def odf_plan_rows(plan: dict) -> list[list]:
    rows = []
    for o in plan.get("odfs", []):
        label = f"ODF {o['number']}" + (f" {o['name']}" if o["name"] else "") + f" ({o['capacity']})"
        for p in o["ports"]:
            e = p["end"]
            rows.append([label, p["port"], e["cable_code"], e["toward"], f"T{e['tube']} {e['tube_color']}", f"F{e['fiber']} {e['color']}", p["notes"] or ""])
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
    odf_rows = odf_plan_rows(plan)
    if odf_rows:
        ws.append([])
        ws.append([f"ODF · {len(plan['odfs'])} pannelli, {len(odf_rows)} porte occupate"])
        ws.cell(ws.max_row, 1).font = Font(bold=True, size=12)
        ws.append(ODF_HEADERS)
        for cell in ws[ws.max_row]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = _fill("#1f2933")
        for p, values in zip((p for o in plan["odfs"] for p in o["ports"]), odf_rows, strict=True):
            ws.append(values)
            row = ws.max_row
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
