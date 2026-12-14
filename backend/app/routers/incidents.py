"""Guasti e interventi, con i clienti coinvolti (edifici il cui percorso ottico passa dall'elemento)."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from geoalchemy2.shape import from_shape, to_shape
from shapely.geometry import Point
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import SRID, Building, Cable, CableRoute, Incident, Node, Project, Route, User
from app.routers.fiber import _building_path, all_building_paths, ont_drops
from app.services import otdr
from app.services.design import project_rules
from app.services.fiber import node_codes
from app.routers.projects import get_project_or_404
from app.schemas import IncidentCreate, IncidentTarget, IncidentUpdate, OtdrIn
from app.security import get_current_user

router = APIRouter(prefix="/api/projects/{project_id}", tags=["incidents"])


def _check_target(db: Session, project_id: int, t: IncidentTarget) -> tuple[str, object]:
    for kind, model, value in (("node", Node, t.node_id), ("route", Route, t.route_id), ("cable", Cable, t.cable_id)):
        if value is not None:
            obj = db.get(model, value)
            if obj is None or obj.project_id != project_id:
                raise HTTPException(status_code=404, detail="Elemento non trovato")
            if kind == "cable" and t.fiber is not None and t.fiber > obj.fiber_count:
                raise HTTPException(status_code=422, detail=f"Il cavo {obj.code} ha {obj.fiber_count} fibre")
            return kind, obj
    raise HTTPException(status_code=422, detail="Indica un elemento")


def impact(db: Session, project_id: int, t: IncidentTarget) -> dict:
    """Edifici il cui percorso ottico usa l'elemento. Un nodo coinvolge anche i cavi che vi passano senza fermarsi."""
    kind, obj = _check_target(db, project_id, t)
    cable_ids: set[int] = set()
    node_id = None
    if kind == "cable":
        cable_ids = {obj.id}
    elif kind == "route":
        cable_ids = set(db.scalars(select(CableRoute.cable_id).where(CableRoute.route_id == obj.id)))
    else:
        node_id = obj.id
        routes = select(Route.id).where(or_(Route.start_node_id == node_id, Route.end_node_id == node_id))
        cable_ids = set(db.scalars(select(CableRoute.cable_id).where(CableRoute.route_id.in_(routes))))
        cable_ids |= set(db.scalars(select(Cable.id).where(or_(Cable.start_node_id == node_id, Cable.end_node_id == node_id))))
    cable_codes = {c.id: c.code for c in db.scalars(select(Cable).where(Cable.id.in_(cable_ids)))} if cable_ids else {}

    def uses(path: dict) -> bool:
        if node_id is not None and path.get("pte_node_id") == node_id:
            return True
        for s in path.get("steps", []):
            if node_id is not None and s.get("node_id") == node_id:
                return True
            if s["type"] == "fiber" and s["cable_id"] in cable_codes and (t.fiber is None or s["fiber"] == t.fiber):
                return True
            if s["type"] == "drop" and s.get("cable_code") in cable_codes.values() and t.fiber is None:
                return True
        return False

    hit = [p for p in all_building_paths(db, project_id) if uses(p)]
    return {
        "buildings": len(hit),
        "units": sum(p["units"] or 0 for p in hit),
        "building_ids": [p["building_id"] for p in hit],
        "list": [{"building_id": p["building_id"], "address": p["address"], "units": p["units"], "pte_code": p["pte_code"]} for p in hit[:500]],
    }


def _out(db: Session, i: Incident) -> dict:
    target = None
    if i.node_id:
        n = db.get(Node, i.node_id)
        target = {"type": "node", "id": n.id, "label": n.code}
    elif i.cable_id:
        c = db.get(Cable, i.cable_id)
        target = {"type": "cable", "id": c.id, "label": c.code + (f" fibra {i.fiber}" if i.fiber else "")}
    elif i.route_id:
        r = db.get(Route, i.route_id)
        ends = [db.get(Node, n).code if n else "?" for n in (r.start_node_id, r.end_node_id)]
        target = {"type": "route", "id": r.id, "label": f"tratta {ends[0]} – {ends[1]}"}
    point = to_shape(i.location) if i.location is not None else None
    return {
        "id": i.id,
        "kind": i.kind,
        "status": i.status,
        "title": i.title,
        "description": i.description,
        "resolution": i.resolution,
        "target": target,
        "fiber": i.fiber,
        "coordinates": [point.x, point.y] if point else None,
        "affected_buildings": i.affected_buildings,
        "affected_units": i.affected_units,
        "opened_at": i.opened_at,
        "opened_by": i.opened_by,
        "closed_at": i.closed_at,
        "closed_by": i.closed_by,
    }


def _incident(db: Session, project_id: int, incident_id: int) -> Incident:
    i = db.get(Incident, incident_id)
    if i is None or i.project_id != project_id:
        raise HTTPException(status_code=404, detail="Guasto o intervento non trovato")
    return i


def _set_status(obj, value: str) -> None:
    if obj is not None and hasattr(obj, "status"):
        obj.status = value


@router.get("/impact")
def element_impact(
    project_id: int,
    node_id: int | None = None,
    route_id: int | None = None,
    cable_id: int | None = None,
    fiber: int | None = Query(None, ge=1),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    get_project_or_404(project_id, db)
    try:
        target = IncidentTarget(node_id=node_id, route_id=route_id, cable_id=cable_id, fiber=fiber)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Indica un solo elemento: nodo, tratta o cavo") from exc
    return impact(db, project_id, target)


@router.get("/incidents")
def list_incidents(
    project_id: int, open_only: bool = False, _: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> list[dict]:
    get_project_or_404(project_id, db)
    query = select(Incident).where(Incident.project_id == project_id).order_by(Incident.id.desc())
    if open_only:
        query = query.where(Incident.status != "chiuso")
    return [_out(db, i) for i in db.scalars(query)]


@router.get("/incidents/{incident_id}/impact")
def incident_impact(project_id: int, incident_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    i = _incident(db, project_id, incident_id)
    if not (i.node_id or i.route_id or i.cable_id):
        return {"buildings": 0, "units": 0, "building_ids": [], "list": []}
    return impact(db, project_id, IncidentTarget(node_id=i.node_id, route_id=i.route_id, cable_id=i.cable_id, fiber=i.fiber))


@router.post("/incidents", status_code=status.HTTP_201_CREATED)
def create_incident(project_id: int, data: IncidentCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    get_project_or_404(project_id, db)
    _kind, obj = _check_target(db, project_id, data)
    hit = impact(db, project_id, data)
    incident = Incident(
        project_id=project_id, kind=data.kind, status="aperto", title=data.title.strip(), description=data.description,
        node_id=data.node_id, route_id=data.route_id, cable_id=data.cable_id, fiber=data.fiber,
        location=from_shape(Point(data.coordinates), srid=SRID) if data.coordinates else None,
        affected_buildings=hit["buildings"], affected_units=hit["units"], opened_by=user.email,
    )
    db.add(incident)
    if data.kind == "guasto" and data.mark_faulty:
        _set_status(obj, "guasto")
    db.commit()
    return _out(db, incident)


@router.patch("/incidents/{incident_id}")
def update_incident(
    project_id: int, incident_id: int, data: IncidentUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    i = _incident(db, project_id, incident_id)
    changes = data.model_dump(exclude_unset=True, exclude={"restore_service"})
    if changes.get("status", "") is None or changes.get("title", "") is None:
        raise HTTPException(status_code=422, detail="Stato e titolo sono obbligatori")
    closing = changes.get("status") == "chiuso" and i.status != "chiuso"
    for key, value in changes.items():
        setattr(i, key, value)
    if closing:
        i.closed_at = datetime.now(timezone.utc).replace(tzinfo=None)
        i.closed_by = user.email
        if i.kind == "guasto" and data.restore_service:
            for model, value in ((Node, i.node_id), (Route, i.route_id), (Cable, i.cable_id)):
                obj = db.get(model, value) if value else None
                if obj is not None and obj.status == "guasto":
                    obj.status = "in_esercizio"
    elif changes.get("status") in ("aperto", "in_corso"):
        i.closed_at = i.closed_by = None
    db.commit()
    return _out(db, i)


@router.delete("/incidents/{incident_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_incident(project_id: int, incident_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> None:
    db.delete(_incident(db, project_id, incident_id))
    db.commit()


@router.post("/otdr")
def otdr_locate(project_id: int, data: OtdrIn, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """Punto sulla mappa a una distanza misurata con l'OTDR, lungo un cavo o lungo il percorso ottico di un edificio
    (strumento sulla porta OLT)."""
    project = get_project_or_404(project_id, db)
    tail = None
    tail_label = None
    if data.cable_id is not None:
        cable = db.get(Cable, data.cable_id)
        if cable is None or cable.project_id != project_id:
            raise HTTPException(status_code=404, detail="Cavo non trovato")
        if data.from_node_id not in (cable.start_node_id, cable.end_node_id):
            raise HTTPException(status_code=422, detail="Il nodo di misura deve essere un estremo del cavo")
        other = cable.end_node_id if data.from_node_id == cable.start_node_id else cable.start_node_id
        legs = [otdr.Leg(cable, data.from_node_id, other)]
    else:
        building = db.get(Building, data.building_id)
        if building is None or building.project_id != project_id:
            raise HTTPException(status_code=404, detail="Edificio non trovato")
        rules = project_rules(db.get(Project, project.id))
        drops = ont_drops(db, project_id, rules.ont_radius_m, building.id)
        path = _building_path(db, building, node_codes(db, project_id), drops.get(building.id))
        if not path["complete"]:
            raise HTTPException(status_code=422, detail="Il percorso ottico dell'edificio non è completo fino all'OLT")
        legs = [otdr.Leg(db.get(Cable, s["cable_id"]), s["from_node_id"], s["to_node_id"]) for s in path["steps"] if s["type"] == "fiber"]
        drop = next(s for s in path["steps"] if s["type"] == "drop")
        if drop.get("cable_code"):
            cable = db.scalar(select(Cable).where(Cable.project_id == project_id, Cable.code == drop["cable_code"]))
            ont = cable.end_node_id if cable.start_node_id == building.pte_node_id else cable.start_node_id
            legs.append(otdr.Leg(cable, building.pte_node_id, ont))
        else:
            pte = to_shape(db.get(Node, building.pte_node_id).location)
            home = to_shape(building.location)
            tail = [(pte.x, pte.y), (home.x, home.y)]
            tail_label = "collegamento d'utente (in linea d'aria)"
    try:
        result = otdr.locate(db, legs, data.distance_m, data.excess_pct, tail, tail_label)
        result["path_length_m"] = otdr.path_length(db, legs, data.excess_pct, tail)
    except otdr.OtdrError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return result
