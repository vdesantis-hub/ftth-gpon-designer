"""Rete ottica: cavi, splitter, collegamenti in fibra e percorsi ottici degli edifici."""

import json

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from app.db import get_db
from app.models import Building, Cable, CableRoute, Closure, Link, LinkFiber, Node, Project, Route, Splitter, User
from app.routers.projects import get_project_or_404
from app.schemas import (
    AssignBuildingsIn,
    AssignBuildingsOut,
    CableCreate,
    CableUpdate,
    FeatureCollection,
    SplitterCreate,
    SplitterInput,
    SplitterOut,
)
from app.security import get_current_user, has_permission
from app.services.design import compute_budget, project_rules
from app.services.splices import COLOR_HEX, cable_tubes, tube_count
from app.services.fiber import (
    SPLITTER_LOSS_DB,
    NetworkError,
    allocate_link_fibers,
    cable_length,
    link_fibers,
    node_codes,
    pon_ports,
    route_path,
    splitter_chain_path,
    used_fibers,
)

router = APIRouter(prefix="/api/projects/{project_id}", tags=["fiber"])


def _bad(exc: Exception) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))


def _node(db: Session, project_id: int, node_id: int) -> Node:
    node = db.get(Node, node_id)
    if node is None or node.project_id != project_id:
        raise HTTPException(status_code=404, detail="Nodo non trovato")
    return node


def _cable(db: Session, project_id: int, cable_id: int) -> Cable:
    cable = db.get(Cable, cable_id)
    if cable is None or cable.project_id != project_id:
        raise HTTPException(status_code=404, detail="Cavo non trovato")
    return cable


def _splitter(db: Session, project_id: int, splitter_id: int) -> Splitter:
    splitter = db.get(Splitter, splitter_id)
    if splitter is None or db.get(Node, splitter.node_id).project_id != project_id:
        raise HTTPException(status_code=404, detail="Splitter non trovato")
    return splitter


# --- cavi ------------------------------------------------------------------


def _cable_feature(db: Session, cable: Cable, codes: dict[int, str]) -> dict:
    geometry = db.scalar(
        select(func.ST_AsGeoJSON(func.ST_LineMerge(func.ST_Collect(Route.geom))))
        .join(CableRoute, CableRoute.route_id == Route.id)
        .where(CableRoute.cable_id == cable.id)
    )
    used = len(used_fibers(db, cable.id))
    return {
        "type": "Feature",
        "id": cable.id,
        "geometry": json.loads(geometry) if geometry else None,
        "properties": {
            "id": cable.id,
            "code": cable.code,
            "fiber_count": cable.fiber_count,
            "used_fibers": used,
            "cable_type": cable.cable_type,
            "slack_m": cable.slack_m,
            "length_m": round(cable_length(db, cable), 1),
            "start_node_id": cable.start_node_id,
            "end_node_id": cable.end_node_id,
            "start_code": codes.get(cable.start_node_id),
            "end_code": codes.get(cable.end_node_id),
            "notes": cable.notes,
            "status": cable.status,
            "fibers_per_tube": cable.fibers_per_tube,
            "custom_tube_colors": bool(cable.tube_colors),
            "tubes": cable_tubes(cable),
            "route_ids": [s.route_id for s in cable.segments],
        },
    }


def _next_cable_code(db: Session, project_id: int) -> str:
    existing = set(db.scalars(select(Cable.code).where(Cable.project_id == project_id)))
    n = len(existing) + 1
    while f"CV-{n:03d}" in existing:
        n += 1
    return f"CV-{n:03d}"


@router.get("/cables", response_model=FeatureCollection)
def list_cables(project_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> FeatureCollection:
    get_project_or_404(project_id, db)
    codes = node_codes(db, project_id)
    cables = db.scalars(select(Cable).where(Cable.project_id == project_id).order_by(Cable.id)).all()
    return FeatureCollection(features=[_cable_feature(db, c, codes) for c in cables])


@router.post("/cables", status_code=status.HTTP_201_CREATED)
def create_cable(project_id: int, data: CableCreate, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    get_project_or_404(project_id, db)
    _node(db, project_id, data.start_node_id)
    _node(db, project_id, data.end_node_id)
    if data.start_node_id == data.end_node_id:
        raise HTTPException(status_code=422, detail="Il cavo deve collegare due nodi diversi")
    try:
        path = route_path(db, project_id, data.start_node_id, data.end_node_id)
    except NetworkError as exc:
        raise _bad(exc) from exc
    cable = Cable(
        project_id=project_id,
        code=data.code or _next_cable_code(db, project_id),
        fiber_count=data.fiber_count,
        cable_type=data.cable_type,
        slack_m=data.slack_m,
        fibers_per_tube=data.fibers_per_tube,
        start_node_id=data.start_node_id,
        end_node_id=data.end_node_id,
        segments=[CableRoute(seq=i, route_id=route.id) for i, (route, _a, _b) in enumerate(path)],
    )
    db.add(cable)
    db.commit()
    return _cable_feature(db, cable, node_codes(db, project_id))


@router.patch("/cables/{cable_id}")
def update_cable(
    project_id: int, cable_id: int, data: CableUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    cable = _cable(db, project_id, cable_id)
    changes = data.model_dump(exclude_unset=True)
    if not has_permission(user, "disegno") and set(changes) - {"status"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Il tuo ruolo permette di modificare solo lo stato del cavo")
    if "fiber_count" in changes:
        used = used_fibers(db, cable_id)
        if used and changes["fiber_count"] < max(used):
            raise HTTPException(status_code=422, detail=f"La fibra {max(used)} è in uso: il cavo non può averne meno")
    if changes.get("tube_colors"):
        bad = [c for c in changes["tube_colors"] if c not in COLOR_HEX]
        if bad:
            raise HTTPException(status_code=422, detail=f"Colore non previsto: {bad[0]}")
    for key, value in changes.items():
        if key == "tube_colors":
            cable.tube_colors = value or None
        elif value is not None or key == "notes":
            setattr(cable, key, value)
    if cable.tube_colors:
        # Un colore per tubetto: si tolgono quelli in più se il cavo ha meno tubetti.
        cable.tube_colors = cable.tube_colors[: tube_count(cable)] or None
    db.commit()
    return _cable_feature(db, cable, node_codes(db, project_id))


@router.delete("/cables/{cable_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_cable(project_id: int, cable_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> None:
    cable = _cable(db, project_id, cable_id)
    in_use = len(link_fibers(db, cable_id))
    if in_use:
        raise HTTPException(
            status_code=409,
            detail=f"Il cavo {cable.code} ha {in_use} fibre in uso: scollega prima gli splitter che lo attraversano",
        )
    db.delete(cable)
    db.commit()


# --- splitter --------------------------------------------------------------


def _splitter_out(db: Session, s: Splitter, codes: dict[int, str]) -> SplitterOut:
    link = db.scalar(select(Link).where(Link.target_splitter_id == s.id))
    source = None
    fibers: list[dict] = []
    if link:
        if link.source_splitter_id is not None:
            parent = db.get(Splitter, link.source_splitter_id)
            source = {
                "splitter": {
                    "splitter_id": parent.id,
                    "output": link.source_output,
                    "node_code": codes.get(parent.node_id),
                    "ratio": parent.ratio,
                }
            }
        else:
            source = {"olt": {"node_id": link.source_node_id, "port": link.olt_port, "node_code": codes.get(link.source_node_id)}}
        for lf in link.fibers:
            fibers.append(
                {
                    "cable_code": db.get(Cable, lf.cable_id).code,
                    "fiber": lf.fiber,
                    "from_code": codes.get(lf.from_node_id),
                    "to_code": codes.get(lf.to_node_id),
                }
            )
    used = sorted(db.scalars(select(Link.source_output).where(Link.source_splitter_id == s.id)))
    return SplitterOut(
        id=s.id,
        node_id=s.node_id,
        node_code=codes.get(s.node_id),
        ratio=s.ratio,
        level=s.level,
        loss_db=s.loss_db,
        source=source,
        used_outputs=used,
        fibers=fibers,
    )


@router.get("/splitters", response_model=list[SplitterOut])
def list_splitters(project_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[SplitterOut]:
    get_project_or_404(project_id, db)
    codes = node_codes(db, project_id)
    splitters = db.scalars(
        select(Splitter).join(Node, Node.id == Splitter.node_id).where(Node.project_id == project_id).order_by(Splitter.id)
    ).all()
    return [_splitter_out(db, s, codes) for s in splitters]


@router.post("/nodes/{node_id}/splitters", response_model=SplitterOut, status_code=status.HTTP_201_CREATED)
def create_splitter(
    project_id: int, node_id: int, data: SplitterCreate, _: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> SplitterOut:
    node = _node(db, project_id, node_id)
    has_closure = db.scalar(select(func.count(Closure.id)).where(Closure.node_id == node.id)) or 0
    if node.kind == "ont" or (node.kind in ("pozzetto", "palo") and not has_closure):
        raise HTTPException(
            status_code=422, detail="Gli splitter vanno in POP, armadi, muffole o PTE (in un pozzetto o un palo, prima metti una muffola)"
        )
    level = data.level or (1 if node.kind in ("armadio", "pop") else 2)
    rules = project_rules(db.get(Project, project_id))
    ratio = data.ratio or (rules.level1_ratio if level == 1 else rules.level2_ratio)
    splitter = Splitter(
        node_id=node_id, ratio=ratio, level=level, loss_db=data.loss_db if data.loss_db is not None else SPLITTER_LOSS_DB[ratio]
    )
    db.add(splitter)
    db.commit()
    return _splitter_out(db, splitter, node_codes(db, project_id))


@router.delete("/splitters/{splitter_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_splitter(project_id: int, splitter_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> None:
    splitter = _splitter(db, project_id, splitter_id)
    db.delete(splitter)  # i collegamenti in ingresso e in uscita vengono eliminati in cascata
    db.commit()


@router.put("/splitters/{splitter_id}/input", response_model=SplitterOut)
def set_splitter_input(
    project_id: int, splitter_id: int, data: SplitterInput, _: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> SplitterOut:
    splitter = _splitter(db, project_id, splitter_id)
    if (data.olt is None) == (data.splitter is None):
        raise HTTPException(status_code=422, detail="Indica come sorgente una porta OLT oppure l'uscita di uno splitter")

    old = db.scalar(select(Link).where(Link.target_splitter_id == splitter_id))
    if old:
        db.delete(old)
        db.flush()

    if data.olt:
        pop = _node(db, project_id, data.olt.node_id)
        if pop.kind != "pop":
            raise HTTPException(status_code=422, detail="Le porte OLT sono nei nodi POP")
        if data.olt.port > pon_ports(pop):
            raise HTTPException(status_code=422, detail=f"{pop.code} ha {pon_ports(pop)} porte PON")
        link = Link(project_id=project_id, target_splitter_id=splitter_id, source_node_id=pop.id, olt_port=data.olt.port)
        from_node = pop.id
    else:
        parent = _splitter(db, project_id, data.splitter.splitter_id)
        if parent.id == splitter_id:
            raise HTTPException(status_code=422, detail="Uno splitter non può alimentare se stesso")
        if data.splitter.output > parent.ratio:
            raise HTTPException(status_code=422, detail=f"Lo splitter 1:{parent.ratio} ha {parent.ratio} uscite")
        # Evita cicli: lo splitter sorgente non deve essere a valle di questo.
        current = parent
        while current is not None:
            up = db.scalar(select(Link).where(Link.target_splitter_id == current.id))
            if up is None or up.source_splitter_id is None:
                break
            if up.source_splitter_id == splitter_id:
                raise HTTPException(status_code=422, detail="Collegamento circolare tra splitter")
            current = db.get(Splitter, up.source_splitter_id)
        link = Link(
            project_id=project_id,
            target_splitter_id=splitter_id,
            source_splitter_id=parent.id,
            source_output=data.splitter.output,
        )
        from_node = parent.node_id

    db.add(link)
    try:
        db.flush()
        allocate_link_fibers(db, link, project_id, from_node, splitter.node_id)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Porta OLT o uscita dello splitter già occupata") from None
    except NetworkError as exc:
        db.rollback()
        raise _bad(exc) from exc
    return _splitter_out(db, splitter, node_codes(db, project_id))


@router.delete("/splitters/{splitter_id}/input", status_code=status.HTTP_204_NO_CONTENT)
def clear_splitter_input(project_id: int, splitter_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> None:
    _splitter(db, project_id, splitter_id)
    link = db.scalar(select(Link).where(Link.target_splitter_id == splitter_id))
    if link:
        db.delete(link)
        db.commit()


@router.get("/olt-ports")
def olt_ports(project_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[dict]:
    get_project_or_404(project_id, db)
    pops = db.scalars(select(Node).where(Node.project_id == project_id, Node.kind == "pop").order_by(Node.id)).all()
    result = []
    for pop in pops:
        used = dict(db.execute(select(Link.olt_port, Link.target_splitter_id).where(Link.source_node_id == pop.id)).all())
        result.append({"node_id": pop.id, "node_code": pop.code, "ports": pon_ports(pop), "used": used})
    return result


# --- edifici e percorsi ottici ----------------------------------------------


def _pte_capacity(db: Session, node_id: int) -> int | None:
    """Uscite degli splitter nel PTE; None se il PTE non ha splitter."""
    ratios = db.scalars(select(Splitter.ratio).where(Splitter.node_id == node_id)).all()
    return sum(ratios) if ratios else None


@router.post("/buildings/assign-pte", response_model=AssignBuildingsOut)
def assign_buildings(
    project_id: int, data: AssignBuildingsIn, _: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> AssignBuildingsOut:
    get_project_or_404(project_id, db)
    if data.replace:
        db.execute(update(Building).where(Building.project_id == project_id).values(pte_node_id=None, drop_length_m=None))

    ptes = db.scalars(select(Node).where(Node.project_id == project_id, Node.kind == "pte")).all()
    if not ptes:
        raise HTTPException(status_code=422, detail="Nel progetto non ci sono PTE")
    capacity = {p.id: _pte_capacity(db, p.id) for p in ptes}
    load = dict(
        db.execute(
            select(Building.pte_node_id, func.sum(Building.units))
            .where(Building.project_id == project_id, Building.pte_node_id.is_not(None))
            .group_by(Building.pte_node_id)
        ).all()
    )
    distance = func.ST_Distance(func.Geography(Building.location), func.Geography(Node.location))
    pairs = db.execute(
        select(Building.id, Building.units, Node.id, distance)
        .join(Node, (Node.project_id == Building.project_id) & (Node.kind == "pte"))
        .where(
            Building.project_id == project_id,
            Building.pte_node_id.is_(None),
            func.ST_DWithin(func.Geography(Building.location), func.Geography(Node.location), data.max_distance_m),
        )
        .order_by(distance)
    ).all()

    assigned: dict[int, tuple[int, float]] = {}
    full_hit: set[int] = set()
    for building_id, units, pte_id, dist in pairs:
        if building_id in assigned:
            continue
        cap = capacity[pte_id]
        if cap is not None and load.get(pte_id, 0) + units > cap:
            full_hit.add(pte_id)
            continue
        assigned[building_id] = (pte_id, dist)
        load[pte_id] = load.get(pte_id, 0) + units
    for building_id, (pte_id, dist) in assigned.items():
        db.execute(update(Building).where(Building.id == building_id).values(pte_node_id=pte_id, drop_length_m=dist))
    db.commit()

    unassigned = db.scalar(
        select(func.count(Building.id)).where(Building.project_id == project_id, Building.pte_node_id.is_(None))
    )
    codes = node_codes(db, project_id)
    warnings = []
    no_splitter = [codes[p] for p, c in capacity.items() if c is None]
    if no_splitter:
        warnings.append(f"PTE senza splitter, capacità non controllata: {', '.join(sorted(no_splitter))}.")
    if full_hit:
        warnings.append(f"PTE pieni che hanno rifiutato edifici: {', '.join(sorted(codes[p] for p in full_hit))}.")
    if unassigned:
        warnings.append(f"{unassigned} edifici senza PTE entro {data.max_distance_m:.0f} m.")
    return AssignBuildingsOut(assigned=len(assigned), unassigned=unassigned, warnings=warnings)


def ont_drops(db: Session, project_id: int, radius_m: float, building_id: int | None = None) -> dict[int, dict]:
    """Per ogni edificio, il cavo drop dal suo PTE verso l'ONT più vicino entro radius_m.

    Il cavo può arrivare all'ONT direttamente dal PTE assegnato all'edificio; altri ONT vicini sono ignorati."""
    ont = aliased(Node)
    query = (
        select(Building.id, Building.pte_node_id, ont.id, ont.code)
        .join(ont, (ont.project_id == Building.project_id) & (ont.kind == "ont"))
        .where(
            Building.project_id == project_id,
            Building.pte_node_id.is_not(None),
            func.ST_DWithin(func.Geography(Building.location), func.Geography(ont.location), radius_m),
        )
        .order_by(Building.id, func.ST_Distance(func.Geography(Building.location), func.Geography(ont.location)))
    )
    if building_id is not None:
        query = query.where(Building.id == building_id)
    pairs = db.execute(query).all()
    if not pairs:
        return {}
    ont_ids = {p[2] for p in pairs}
    cables = db.scalars(
        select(Cable).where(Cable.project_id == project_id, Cable.start_node_id.in_(ont_ids) | Cable.end_node_id.in_(ont_ids))
    ).all()
    by_pair = {}
    for c in cables:
        for a, b in ((c.start_node_id, c.end_node_id), (c.end_node_id, c.start_node_id)):
            by_pair.setdefault((a, b), c)
    result: dict[int, dict] = {}
    for bid, pte_id, ont_id, ont_code in pairs:
        cable = by_pair.get((pte_id, ont_id))
        if bid in result or cable is None:
            continue
        result[bid] = {"ont_code": ont_code, "cable_code": cable.code, "length_m": round(cable_length(db, cable), 1)}
    return result


def _building_path(db: Session, building: Building, codes: dict[int, str], drop_cable: dict | None = None) -> dict:
    drop_length = drop_cable["length_m"] if drop_cable else building.drop_length_m
    result = {
        "building_id": building.id,
        "address": " ".join(x for x in (building.address, building.house_number) if x) or None,
        "units": building.units,
        "pte_node_id": building.pte_node_id,
        "pte_code": codes.get(building.pte_node_id) if building.pte_node_id else None,
        "drop_length_m": round(drop_length, 1) if drop_length is not None else None,
        "ont_code": drop_cable["ont_code"] if drop_cable else None,
        "steps": [],
        "fiber_length_m": 0.0,
        "total_length_m": 0.0,
        "splices": 0,
        "splitter_loss_db": 0.0,
        "olt": None,
        "complete": False,
        "problems": [],
    }
    if building.pte_node_id is None:
        result["problems"].append("Edificio non assegnato a un PTE.")
        return result
    splitters = db.scalars(select(Splitter).where(Splitter.node_id == building.pte_node_id).order_by(Splitter.level.desc(), Splitter.id)).all()
    fed = [s for s in splitters if db.scalar(select(Link.id).where(Link.target_splitter_id == s.id))]
    if not splitters:
        result["problems"].append(f"Il PTE {result['pte_code']} non ha splitter.")
        return result
    chain = splitter_chain_path(db, (fed or splitters)[0], codes)
    drop = drop_length or 0.0
    drop_step = {"type": "drop", "pte_code": result["pte_code"], "length_m": result["drop_length_m"]}
    if drop_cable:
        drop_step |= {"cable_code": drop_cable["cable_code"], "ont_code": drop_cable["ont_code"]}
    steps = chain["steps"] + [
        drop_step,
        {"type": "building", "address": result["address"], "units": building.units},
    ]
    olt = next((s for s in steps if s["type"] == "olt"), None)
    result.update(
        steps=steps,
        fiber_length_m=round(chain["fiber_length_m"], 1),
        total_length_m=round(chain["fiber_length_m"] + drop, 1),
        splices=chain["splices"],
        splitter_loss_db=chain["splitter_loss_db"],
        olt={"node_code": olt["node_code"], "port": olt["port"]} if olt else None,
        complete=chain["complete"],
        problems=chain["problems"],
    )
    return result


@router.get("/buildings/{building_id}/optical-path")
def building_optical_path(
    project_id: int, building_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    building = db.get(Building, building_id)
    if building is None or building.project_id != project_id:
        raise HTTPException(status_code=404, detail="Edificio non trovato")
    rules = project_rules(db.get(Project, project_id))
    drops = ont_drops(db, project_id, rules.ont_radius_m, building.id)
    path = _building_path(db, building, node_codes(db, project_id), drops.get(building.id))
    path["budget"] = compute_budget(path, rules)
    return path


@router.get("/optical-paths")
def optical_paths(project_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[dict]:
    """Percorso ottico sintetico di tutti gli edifici (senza i singoli passi)."""
    return [{k: v for k, v in p.items() if k != "steps"} for p in all_building_paths(db, project_id)]


def all_building_paths(db: Session, project_id: int) -> list[dict]:
    """Percorso ottico e budget di tutti gli edifici del progetto."""
    project = get_project_or_404(project_id, db)
    rules = project_rules(project)
    codes = node_codes(db, project_id)
    drops = ont_drops(db, project_id, rules.ont_radius_m)
    paths = []
    for b in db.scalars(select(Building).where(Building.project_id == project_id).order_by(Building.id)):
        path = _building_path(db, b, codes, drops.get(b.id))
        path["budget"] = compute_budget(path, rules)
        paths.append(path)
    return paths
