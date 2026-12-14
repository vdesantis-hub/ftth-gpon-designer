"""Operazioni su tutto ciò che sta dentro un'area disegnata sulla mappa (cancellazione, cambio di stato),
con riepilogo prima di confermare."""

from fastapi import APIRouter, Depends, HTTPException
from geoalchemy2.shape import from_shape
from shapely.geometry import Polygon
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import SRID, Building, Cable, CableRoute, Link, LinkFiber, Node, Route, User
from app.routers.projects import get_project_or_404
from app.schemas import AreaDeleteIn, AreaStatusIn
from app.security import get_current_user

router = APIRouter(prefix="/api/projects/{project_id}", tags=["network"])


def _polygon(data: AreaDeleteIn | AreaStatusIn):
    ring = [tuple(c) for c in data.area.coordinates[0]]
    if len(ring) < 3:
        raise HTTPException(422, "L'area deve avere almeno tre vertici")
    polygon = Polygon(ring)
    if not polygon.is_valid:
        polygon = polygon.buffer(0)
    if polygon.is_empty or polygon.area == 0:
        raise HTTPException(422, "L'area disegnata non è valida")
    return from_shape(polygon, srid=SRID)


def _cables_within(db: Session, project_id: int, area) -> list[Cable]:
    """Cavi con tutte le tratte dentro l'area."""
    outside = select(CableRoute.cable_id).join(Route, Route.id == CableRoute.route_id).where(~func.ST_Within(Route.geom, area))
    return list(db.scalars(
        select(Cable).where(Cable.project_id == project_id, Cable.id.in_(select(CableRoute.cable_id)), Cable.id.not_in(outside))
    ))


def _codes(values) -> list[str]:
    return sorted(v for v in values if v)[:30]


@router.post("/area-delete")
def area_delete(project_id: int, data: AreaDeleteIn, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """Riepilogo (confirm=false) o cancellazione (confirm=true) di nodi, tratte, cavi ed edifici tutti dentro l'area.

    Cancellando un nodo o una tratta si cancellano anche i cavi che vi passano; cancellando un cavo si scollegano
    i percorsi ottici (alimentazione degli splitter) che lo usano."""
    get_project_or_404(project_id, db)
    area = _polygon(data)
    types = set(data.types)

    nodes = (
        list(db.scalars(select(Node).where(Node.project_id == project_id, func.ST_Within(Node.location, area))))
        if "nodi" in types else []
    )
    routes = (
        list(db.scalars(select(Route).where(Route.project_id == project_id, func.ST_Within(Route.geom, area))))
        if "tratte" in types else []
    )
    buildings = (
        list(db.scalars(select(Building.id).where(Building.project_id == project_id, func.ST_Within(Building.location, area))))
        if "edifici" in types else []
    )
    node_ids = {n.id for n in nodes}
    route_ids = {r.id for r in routes}

    cables: dict[int, Cable] = {c.id: c for c in _cables_within(db, project_id, area)} if "cavi" in types else {}
    chosen = set(cables)
    # Cavi che finiscono su un nodo cancellato o passano da una tratta cancellata.
    dependent = []
    if node_ids or route_ids:
        query = select(Cable).where(
            Cable.project_id == project_id,
            Cable.start_node_id.in_(node_ids) | Cable.end_node_id.in_(node_ids)
            | Cable.id.in_(select(CableRoute.cable_id).where(CableRoute.route_id.in_(route_ids))),
        )
        for c in db.scalars(query):
            if c.id not in cables:
                cables[c.id] = c
                dependent.append(c.code)
    cable_ids = set(cables)
    links = set(db.scalars(select(LinkFiber.link_id).where(LinkFiber.cable_id.in_(cable_ids)))) if cable_ids else set()
    if node_ids:
        links |= set(db.scalars(select(LinkFiber.link_id).where(LinkFiber.from_node_id.in_(node_ids) | LinkFiber.to_node_id.in_(node_ids))))
        links |= set(db.scalars(select(Link.id).where(Link.source_node_id.in_(node_ids))))

    summary = {
        "nodi": len(nodes),
        "tratte": len(routes),
        "cavi": len(chosen),
        "cavi_collegati": len(dependent),
        "edifici": len(buildings),
        "percorsi_ottici": len(links),
        "codici_nodi": _codes(n.code for n in nodes),
        "codici_cavi": _codes(cables[i].code for i in chosen),
        "codici_cavi_collegati": _codes(dependent),
        "confirmed": False,
    }
    if not data.confirm:
        return summary
    if links:
        db.execute(delete(Link).where(Link.id.in_(links)))
    if cable_ids:
        db.execute(delete(Cable).where(Cable.id.in_(cable_ids)))
    if route_ids:
        db.execute(delete(Route).where(Route.id.in_(route_ids)))
    if buildings:
        db.execute(delete(Building).where(Building.id.in_(buildings)))
    if node_ids:
        db.execute(delete(Node).where(Node.id.in_(node_ids)))
    db.commit()
    return {**summary, "confirmed": True}


@router.post("/area-status")
def area_status(project_id: int, data: AreaStatusIn, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """Riepilogo (confirm=false) o cambio di stato (confirm=true) di nodi, tratte e cavi tutti dentro l'area."""
    get_project_or_404(project_id, db)
    area = _polygon(data)
    types = set(data.types)
    node_ids = (
        list(db.scalars(select(Node.id).where(Node.project_id == project_id, func.ST_Within(Node.location, area))))
        if "nodi" in types else []
    )
    route_ids = (
        list(db.scalars(select(Route.id).where(Route.project_id == project_id, func.ST_Within(Route.geom, area))))
        if "tratte" in types else []
    )
    cable_ids = [c.id for c in _cables_within(db, project_id, area)] if "cavi" in types else []
    summary = {"nodi": len(node_ids), "tratte": len(route_ids), "cavi": len(cable_ids), "status": data.status, "confirmed": False}
    if not data.confirm:
        return summary
    for model, ids in ((Node, node_ids), (Route, route_ids), (Cable, cable_ids)):
        if ids:
            db.execute(update(model).where(model.id.in_(ids)).values(status=data.status))
    db.commit()
    return {**summary, "confirmed": True}
