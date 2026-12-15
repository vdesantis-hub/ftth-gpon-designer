"""Regole di progetto, controlli, budget ottico e distinta materiali."""

import io
from collections import Counter, defaultdict
from datetime import date

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import func, select, true
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Building, Cable, CableRoute, Closure, Duct, Link, LinkFiber, Node, Odf, OdfPatch, Route, Splice, SpliceTray, Splitter, User
from app.routers.fiber import all_building_paths
from app.routers.projects import get_project_or_404
from app.routers.splices import HEADERS as SPLICE_HEADERS
from app.routers.splices import ODF_HEADERS
from app.routers.splices import node_splice_plan, odf_plan_rows, splice_plan_rows
from app.schemas import DesignRules
from app.security import get_current_user
from app.services.design import project_rules
from app.services.fiber import cable_length, node_codes, used_fibers

router = APIRouter(prefix="/api/projects/{project_id}", tags=["design"])

NODE_NAMES = {"pop": "POP / OLT", "armadio": "Armadio stradale", "muffola": "Muffola", "pte": "PTE", "pozzetto": "Pozzetto", "palo": "Palo", "ont": "ONT (cliente)"}
LAYING_NAMES = {"scavo": "Scavo tradizionale", "minitrincea": "Minitrincea", "aereo": "Posa aerea", "esistente": "Infrastruttura esistente"}


@router.get("/rules", response_model=DesignRules)
def get_rules(project_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> DesignRules:
    return project_rules(get_project_or_404(project_id, db))


@router.put("/rules", response_model=DesignRules)
def put_rules(project_id: int, data: DesignRules, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> DesignRules:
    project = get_project_or_404(project_id, db)
    project.rules = data.model_dump()
    db.commit()
    return data


@router.get("/budget")
def budget(project_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    paths = all_building_paths(db, project_id)
    rows = [
        {
            "building_id": p["building_id"],
            "address": p["address"],
            "units": p["units"],
            "pte_code": p["pte_code"],
            "olt": p["olt"],
            "total_length_m": p["total_length_m"],
            "splices": p["splices"],
            **p["budget"],
        }
        for p in paths
    ]
    counts = Counter(r["status"] for r in rows)
    worst = max((r for r in rows if r["status"] != "incompleto"), key=lambda r: r["total_db"], default=None)
    return {
        "rules": project_rules(get_project_or_404(project_id, db)).model_dump(),
        "summary": {"ok": counts["ok"], "fuori_budget": counts["fuori budget"], "incompleti": counts["incompleto"], "peggiore": worst},
        "rows": rows,
    }


# --- controlli -------------------------------------------------------------


def _issue(severity: str, code: str, message: str, target: dict | None, coords) -> dict:
    return {"severity": severity, "code": code, "message": message, "target": target, "coordinates": coords}


def _coords(db: Session, model, ids) -> dict[int, list[float]]:
    if not ids:
        return {}
    geom = model.location
    rows = db.execute(select(model.id, func.ST_X(geom), func.ST_Y(geom)).where(model.id.in_(ids))).all()
    return {i: [x, y] for i, x, y in rows}


def run_checks(db: Session, project_id: int) -> list[dict]:
    project = get_project_or_404(project_id, db)
    rules = project_rules(project)
    codes = node_codes(db, project_id)
    issues: list[dict] = []
    paths = all_building_paths(db, project_id)
    building_xy = _coords(db, Building, [p["building_id"] for p in paths])

    for p in paths:
        label = p["address"] or f"Edificio {p['building_id']}"
        target = {"type": "building", "id": p["building_id"]}
        xy = building_xy.get(p["building_id"])
        b = p["budget"]
        if p["pte_code"] is None:
            issues.append(_issue("avviso", "edificio_senza_pte", f"{label}: nessun PTE assegnato.", target, xy))
        elif b["status"] == "fuori budget":
            issues.append(_issue("errore", "fuori_budget", f"{label}: {b['total_db']} dB oltre il budget di {b['budget_db']} dB.", target, xy))
        elif b["status"] == "incompleto":
            issues.append(_issue("avviso", "percorso_incompleto", f"{label}: percorso ottico incompleto ({'; '.join(p['problems'])}).", target, xy))
        if p["drop_length_m"] is not None and p["drop_length_m"] > rules.max_drop_m:
            issues.append(
                _issue("avviso", "drop_lungo", f"{label}: collegamento d'utente di {p['drop_length_m']:.0f} m (massimo {rules.max_drop_m:.0f} m).", target, xy)
            )

    splitters = db.scalars(select(Splitter).join(Node, Node.id == Splitter.node_id).where(Node.project_id == project_id)).all()
    node_xy = _coords(db, Node, list(codes))
    links = {l.target_splitter_id: l for l in db.scalars(select(Link).where(Link.project_id == project_id))}
    by_id = {s.id: s for s in splitters}

    def cumulative_ratio(s: Splitter) -> int:
        ratio, current, seen = s.ratio, s, set()
        while (link := links.get(current.id)) and link.source_splitter_id and current.id not in seen:
            seen.add(current.id)
            current = by_id[link.source_splitter_id]
            ratio *= current.ratio
        return ratio

    for s in splitters:
        target = {"type": "node", "id": s.node_id}
        name = f"Splitter 1:{s.ratio} in {codes.get(s.node_id)}"
        if s.id not in links:
            issues.append(_issue("errore", "splitter_non_alimentato", f"{name}: non alimentato.", target, node_xy.get(s.node_id)))
        total = cumulative_ratio(s)
        if total > rules.max_ratio_per_pon:
            issues.append(
                _issue("errore", "rapporto_pon", f"{name}: rapporto complessivo 1:{total} oltre 1:{rules.max_ratio_per_pon} per porta PON.", target, node_xy.get(s.node_id))
            )

    capacity = defaultdict(int)
    for s in splitters:
        capacity[s.node_id] += s.ratio
    load = dict(
        db.execute(
            select(Building.pte_node_id, func.sum(Building.units))
            .where(Building.project_id == project_id, Building.pte_node_id.is_not(None))
            .group_by(Building.pte_node_id)
        ).all()
    )
    for node in db.scalars(select(Node).where(Node.project_id == project_id, Node.kind == "pte")):
        target = {"type": "node", "id": node.id}
        if node.id not in capacity:
            issues.append(_issue("avviso", "pte_senza_splitter", f"{node.code}: nessuno splitter.", target, node_xy.get(node.id)))
        elif load.get(node.id, 0) > capacity[node.id]:
            issues.append(
                _issue("errore", "pte_pieno", f"{node.code}: {load[node.id]} UI su {capacity[node.id]} uscite.", target, node_xy.get(node.id))
            )

    loose = db.execute(
        select(Route.id, func.ST_X(func.ST_StartPoint(Route.geom)), func.ST_Y(func.ST_StartPoint(Route.geom)))
        .where(Route.project_id == project_id, (Route.start_node_id.is_(None)) | (Route.end_node_id.is_(None)))
    ).all()
    for route_id, x, y in loose:
        issues.append(_issue("avviso", "tratta_sganciata", f"Tratta {route_id}: un estremo non è agganciato a un nodo.", {"type": "route", "id": route_id}, [x, y]))

    for cable in db.scalars(select(Cable).where(Cable.project_id == project_id)):
        used = len(used_fibers(db, cable.id))
        if used / cable.fiber_count >= rules.cable_fill_warning:
            issues.append(
                _issue("avviso", "cavo_pieno", f"{cable.code}: {used} fibre usate su {cable.fiber_count}.", {"type": "cable", "id": cable.id}, node_xy.get(cable.start_node_id))
            )

    order = {"errore": 0, "avviso": 1}
    return sorted(issues, key=lambda i: order[i["severity"]])


@router.get("/checks")
def checks(project_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    issues = run_checks(db, project_id)
    return {
        "errors": sum(1 for i in issues if i["severity"] == "errore"),
        "warnings": sum(1 for i in issues if i["severity"] == "avviso"),
        "issues": issues,
    }


# --- distinta materiali ---------------------------------------------------


def bill_of_materials(db: Session, project_id: int, area=None) -> list[dict]:
    """Distinta del progetto o, con area (poligono shapely WGS84), degli elementi che la toccano."""
    get_project_or_404(project_id, db)
    rows: list[dict] = []
    area_geom = func.ST_GeomFromText(area.wkt, 4326) if area is not None else None

    def inside(column):
        return func.ST_Intersects(column, area_geom) if area_geom is not None else true()

    cables_in_area = select(CableRoute.cable_id).join(Route, Route.id == CableRoute.route_id).where(inside(Route.geom))

    def add(category: str, item: str, qty: float, unit: str) -> None:
        if qty:
            rows.append({"category": category, "item": item, "quantity": round(qty, 1) if unit == "m" else int(qty), "unit": unit})

    for laying, length in db.execute(
        select(Route.laying, func.sum(Route.length_m)).where(Route.project_id == project_id, inside(Route.geom)).group_by(Route.laying).order_by(Route.laying)
    ):
        add("Infrastruttura", LAYING_NAMES.get(laying, laying), length, "m")

    for kind, diameter, length in db.execute(
        select(Duct.kind, Duct.diameter_mm, func.sum(Route.length_m * Duct.quantity))
        .join(Route, Duct.route_id == Route.id)
        .where(Route.project_id == project_id, inside(Route.geom))
        .group_by(Duct.kind, Duct.diameter_mm)
        .order_by(Duct.kind, Duct.diameter_mm)
    ):
        add("Tubi", f"{'Tubo' if kind == 'tubo' else 'Minitubo'} Ø{diameter} mm", length, "m")

    cable_meters: dict[tuple[int, str], float] = defaultdict(float)
    for cable in db.scalars(select(Cable).where(Cable.project_id == project_id, Cable.id.in_(cables_in_area))):
        cable_meters[(cable.fiber_count, cable.cable_type)] += cable_length(db, cable)
    for (fibers, ctype), length in sorted(cable_meters.items()):
        if fibers <= 2:
            add("Cavi ottici", f"Cavo drop {fibers} {'fibra' if fibers == 1 else 'fibre'} {ctype}", length, "m")
        else:
            add("Cavi ottici", f"Cavo {fibers} fibre {ctype}", length, "m")

    for kind, count in db.execute(select(Node.kind, func.count(Node.id)).where(Node.project_id == project_id, inside(Node.location)).group_by(Node.kind)):
        add("Nodi", NODE_NAMES.get(kind, kind), count, "pz")

    for ratio, count in db.execute(
        select(Splitter.ratio, func.count(Splitter.id))
        .join(Node, Node.id == Splitter.node_id)
        .where(Node.project_id == project_id, inside(Node.location))
        .group_by(Splitter.ratio)
        .order_by(Splitter.ratio)
    ):
        add("Splitter", f"Splitter PLC 1:{ratio}", count, "pz")

    splices = db.scalar(
        select(func.count())
        .select_from(LinkFiber)
        .join(Link, Link.id == LinkFiber.link_id)
        .join(Node, Node.id == LinkFiber.from_node_id)
        .where(Link.project_id == project_id, LinkFiber.seq > 0, inside(Node.location))
    )
    add("Giunzioni", "Giunzioni a fusione sul percorso", splices, "pz")
    manual = db.scalar(
        select(func.count(Splice.id))
        .join(Node, Node.id == Splice.node_id)
        .where(Node.project_id == project_id, Splice.kind == "manuale", inside(Node.location))
    )
    add("Giunzioni", "Giunzioni a fusione inserite a mano", manual, "pz")
    closures = db.scalar(
        select(func.count(Closure.id)).join(Node, Node.id == Closure.node_id).where(Node.project_id == project_id, inside(Node.location))
    )
    add("Giunzioni", "Muffola in pozzetto, palo o armadio", closures, "pz")
    for capacity, count in db.execute(
        select(SpliceTray.capacity, func.count(SpliceTray.id))
        .join(Node, Node.id == SpliceTray.node_id)
        .where(Node.project_id == project_id, inside(Node.location))
        .group_by(SpliceTray.capacity)
        .order_by(SpliceTray.capacity)
    ):
        add("Giunzioni", f"Cartella di giunzione da {capacity}", count, "pz")
    for capacity, count in db.execute(
        select(Odf.capacity, func.count(Odf.id))
        .join(Node, Node.id == Odf.node_id)
        .where(Node.project_id == project_id, inside(Node.location))
        .group_by(Odf.capacity)
        .order_by(Odf.capacity)
    ):
        add("ODF", f"ODF da {capacity} porte", count, "pz")
    patches = db.scalar(
        select(func.count(OdfPatch.id)).join(Node, Node.id == OdfPatch.node_id).where(Node.project_id == project_id, inside(Node.location))
    )
    add("ODF", "Bretelle ottiche", patches, "pz")

    drops = db.execute(
        select(func.count(Building.id), func.sum(Building.drop_length_m), func.sum(Building.units)).where(
            Building.project_id == project_id, Building.pte_node_id.is_not(None), inside(Building.location)
        )
    ).one()
    add("Collegamenti d'utente", "Edifici collegati ai PTE", drops[0], "pz")
    add("Collegamenti d'utente", "Distanza edificio-PTE (in linea d'aria)", drops[1] or 0, "m")
    add("Collegamenti d'utente", "Unità immobiliari servite", drops[2] or 0, "pz")
    return rows


@router.get("/bom")
def bom(project_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[dict]:
    return bill_of_materials(db, project_id)


def _sheet(wb: Workbook, title: str, headers: list[str], rows: list[list], first: bool = False):
    ws = wb.active if first else wb.create_sheet()
    ws.title = title
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F2933")
    for row in rows:
        ws.append(row)
    for i, header in enumerate(headers, start=1):
        width = max([len(str(header))] + [len(str(r[i - 1])) for r in rows if r[i - 1] is not None])
        ws.column_dimensions[get_column_letter(i)].width = min(60, width + 2)
    ws.freeze_panes = "A2"
    return ws


def splice_rows(db: Session, project_id: int, node_ids_in: set[int] | None = None) -> list[list]:
    """Piano di giunzione dei nodi con cartelle o giunzioni (anche quelle dei percorsi), eventualmente solo quelli indicati."""
    node_ids = set(db.scalars(select(LinkFiber.to_node_id).join(Link, Link.id == LinkFiber.link_id).where(Link.project_id == project_id)))
    node_ids |= set(db.scalars(select(SpliceTray.node_id).join(Node, Node.id == SpliceTray.node_id).where(Node.project_id == project_id)))
    node_ids |= set(db.scalars(select(Splice.node_id).join(Node, Node.id == Splice.node_id).where(Node.project_id == project_id)))
    if node_ids_in is not None:
        node_ids &= node_ids_in
    rows = []
    for node in sorted((db.get(Node, i) for i in node_ids), key=lambda n: n.code or ""):
        for r in splice_plan_rows(node_splice_plan(db, node)):
            rows.append([node.code, *r])
    return rows


def odf_rows(db: Session, project_id: int, node_ids_in: set[int] | None = None) -> list[list]:
    """Porte occupate degli ODF di tutti i nodi (o solo di quelli indicati)."""
    node_ids = set(db.scalars(select(Odf.node_id).join(Node, Node.id == Odf.node_id).where(Node.project_id == project_id)))
    if node_ids_in is not None:
        node_ids &= node_ids_in
    rows = []
    for node in sorted((db.get(Node, i) for i in node_ids), key=lambda n: n.code or ""):
        for r in odf_plan_rows(node_splice_plan(db, node)):
            rows.append([node.code, *r])
    return rows


@router.get("/bom.xlsx")
def bom_excel(project_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> StreamingResponse:
    project = get_project_or_404(project_id, db)
    wb = Workbook()
    _sheet(wb, "Distinta materiali", ["Categoria", "Voce", "Quantità", "Unità"],
           [[r["category"], r["item"], r["quantity"], r["unit"]] for r in bill_of_materials(db, project_id)], first=True)
    paths = all_building_paths(db, project_id)
    _sheet(
        wb,
        "Budget ottico",
        ["Edificio", "UI", "PTE", "OLT", "Porta PON", "Lunghezza (m)", "Giunzioni", "Fibra (dB)", "Giunzioni (dB)",
         "Connettori (dB)", "Splitter (dB)", "Margine (dB)", "Totale (dB)", "Budget (dB)", "Riserva (dB)", "Esito"],
        [
            [p["address"] or f"Edificio {p['building_id']}", p["units"], p["pte_code"],
             p["olt"]["node_code"] if p["olt"] else None, p["olt"]["port"] if p["olt"] else None,
             p["total_length_m"], p["splices"], p["budget"]["fiber_db"], p["budget"]["splices_db"],
             p["budget"]["connectors_db"], p["budget"]["splitters_db"], p["budget"]["margin_db"],
             p["budget"]["total_db"], p["budget"]["budget_db"], p["budget"]["reserve_db"], p["budget"]["status"]]
            for p in paths
        ],
    )
    _sheet(wb, "Controlli", ["Gravità", "Controllo", "Descrizione"],
           [[i["severity"], i["code"], i["message"]] for i in run_checks(db, project_id)])
    _sheet(wb, "Giunzioni", ["Nodo", *SPLICE_HEADERS], splice_rows(db, project_id))
    _sheet(wb, "ODF", ["Nodo", *ODF_HEADERS], odf_rows(db, project_id))
    rules = project_rules(project).model_dump()
    _sheet(wb, "Regole", ["Regola", "Valore"], [[k, v] for k, v in rules.items()])

    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in project.name)[:60] or "progetto"
    filename = f"distinta_{safe}_{date.today():%Y%m%d}.xlsx"
    return StreamingResponse(
        buffer,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
