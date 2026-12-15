"""Rete civile: nodi (POP, armadi, muffole, PTE, pozzetti, pali) e tratte con tubi."""

import json
from typing import get_args

from fastapi import APIRouter, Depends, HTTPException, status
from geoalchemy2.shape import from_shape, to_shape
from pyproj import Transformer
from shapely.geometry import LineString, Point
from shapely.ops import substring
from shapely.ops import transform as shapely_transform
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session, selectinload

from app.config import get_settings
from app.db import get_db
from app.models import SRID, Cable, CableRoute, Closure, Duct, Node, Route, User
from app.routers.projects import get_project_or_404
from app.schemas import (
    DuctOut,
    DuctSummary,
    FeatureCollection,
    LayingSummary,
    LayingType,
    NetworkOut,
    NetworkSummary,
    NodeCreate,
    NodeKind,
    NodeUpdate,
    RouteCreate,
    FollowRoadsIn,
    SplitEveryIn,
    RouteUpdate,
)
from app.security import get_current_user, has_permission
from app.services import road_routing

router = APIRouter(prefix="/api/projects/{project_id}", tags=["network"])

# Distanza entro cui l'estremo di una tratta si aggancia a un nodo esistente.
SNAP_TOLERANCE_M = 3.0

CODE_PREFIX = {"pop": "POP", "armadio": "ARM", "muffola": "MUF", "pte": "PTE", "pozzetto": "PZ", "palo": "PL", "ont": "ONT"}

# --- serializzazione -------------------------------------------------------


def _closure_count(db: Session, node_id: int) -> int:
    return db.scalar(select(func.count(Closure.id)).where(Closure.node_id == node_id)) or 0


def _node_feature(node: Node, geojson: str, closures: int = 0) -> dict:
    return {
        "type": "Feature",
        "id": node.id,
        "geometry": json.loads(geojson),
        "properties": {
            "id": node.id,
            "kind": node.kind,
            "code": node.code,
            "notes": node.notes,
            "attributes": node.attributes,
            "status": node.status,
            # Muffole messe dentro il nodo (pozzetto, palo...): in mappa il nodo si vede con l'anello della muffola.
            "closures": closures,
        },
    }


def _route_feature(route: Route, geojson: str) -> dict:
    return {
        "type": "Feature",
        "id": route.id,
        "geometry": json.loads(geojson),
        "properties": {
            "id": route.id,
            "laying": route.laying,
            "depth_cm": route.depth_cm,
            "notes": route.notes,
            "status": route.status,
            "length_m": round(route.length_m, 2),
            "start_node_id": route.start_node_id,
            "end_node_id": route.end_node_id,
            "ducts": [DuctOut.model_validate(d).model_dump() for d in route.ducts],
        },
    }


def _load_node(db: Session, project_id: int, node_id: int) -> tuple[Node, str]:
    row = db.execute(
        select(Node, func.ST_AsGeoJSON(Node.location)).where(Node.id == node_id, Node.project_id == project_id)
    ).one_or_none()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Nodo non trovato")
    return row[0], row[1]


def _load_route(db: Session, project_id: int, route_id: int) -> tuple[Route, str]:
    row = db.execute(
        select(Route, func.ST_AsGeoJSON(Route.geom))
        .where(Route.id == route_id, Route.project_id == project_id)
        .options(selectinload(Route.ducts))
    ).one_or_none()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tratta non trovata")
    return row[0], row[1]


# --- logica ----------------------------------------------------------------


def _next_code(db: Session, project_id: int, kind: str) -> str:
    count = db.scalar(select(func.count(Node.id)).where(Node.project_id == project_id, Node.kind == kind)) or 0
    prefix = CODE_PREFIX[kind]
    existing = set(db.scalars(select(Node.code).where(Node.project_id == project_id, Node.kind == kind)))
    n = count + 1
    while f"{prefix}-{n:03d}" in existing:
        n += 1
    return f"{prefix}-{n:03d}"


def _nearest_node(db: Session, project_id: int, lon: float, lat: float) -> tuple[int, float, float] | None:
    """Nodo più vicino entro la tolleranza: (id, lon, lat)."""
    point = func.Geography(func.ST_SetSRID(func.ST_MakePoint(lon, lat), SRID))
    row = db.execute(
        select(Node.id, func.ST_X(Node.location), func.ST_Y(Node.location))
        .where(
            Node.project_id == project_id,
            func.ST_DWithin(func.Geography(Node.location), point, SNAP_TOLERANCE_M),
        )
        .order_by(func.ST_Distance(func.Geography(Node.location), point))
        .limit(1)
    ).one_or_none()
    return (row[0], row[1], row[2]) if row else None


def _recompute_length(db: Session, route_id: int) -> None:
    db.execute(update(Route).where(Route.id == route_id).values(length_m=func.ST_Length(func.Geography(Route.geom))))


# --- endpoint --------------------------------------------------------------


@router.get("/network", response_model=NetworkOut)
def get_network(project_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> NetworkOut:
    get_project_or_404(project_id, db)
    nodes = db.execute(
        select(Node, func.ST_AsGeoJSON(Node.location)).where(Node.project_id == project_id).order_by(Node.id)
    ).all()
    routes = db.execute(
        select(Route, func.ST_AsGeoJSON(Route.geom))
        .where(Route.project_id == project_id)
        .options(selectinload(Route.ducts))
        .order_by(Route.id)
    ).all()
    closure_counts = dict(
        db.execute(
            select(Closure.node_id, func.count(Closure.id))
            .join(Node, Node.id == Closure.node_id)
            .where(Node.project_id == project_id)
            .group_by(Closure.node_id)
        ).all()
    )
    return NetworkOut(
        nodes=FeatureCollection(features=[_node_feature(n, g, closure_counts.get(n.id, 0)) for n, g in nodes]),
        routes=FeatureCollection(features=[_route_feature(r, g) for r, g in routes]),
    )


@router.post("/nodes", status_code=status.HTTP_201_CREATED)
def create_node(project_id: int, data: NodeCreate, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    get_project_or_404(project_id, db)
    node = Node(
        project_id=project_id,
        kind=data.kind,
        code=data.code or _next_code(db, project_id, data.kind),
        notes=data.notes,
        attributes=data.attributes,
        location=from_shape(Point(data.coordinates), srid=SRID),
    )
    db.add(node)
    db.flush()
    _attach_node(db, project_id, node.id)
    db.commit()
    return _node_feature(*_load_node(db, project_id, node.id), _closure_count(db, node.id))


@router.patch("/nodes/{node_id}")
def update_node(
    project_id: int, node_id: int, data: NodeUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    node, _geo = _load_node(db, project_id, node_id)
    changes = data.model_dump(exclude_unset=True)
    # Il tecnico (senza permesso di disegno) può cambiare solo le note e lo stato.
    if not has_permission(user, "disegno") and set(changes) - {"notes", "status"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Il tuo ruolo permette di modificare solo note e stato del nodo")
    if changes.get("status", "") is None:
        raise HTTPException(status_code=422, detail="Lo stato è obbligatorio")
    for key in ("code", "notes", "attributes", "status"):
        if key in changes:
            setattr(node, key, changes[key])
    if data.coordinates is not None:
        new_point = func.ST_SetSRID(func.ST_MakePoint(*data.coordinates), SRID)
        node.location = from_shape(Point(data.coordinates), srid=SRID)
        # Le tratte agganciate al nodo lo seguono.
        attached = db.scalars(
            select(Route.id).where((Route.start_node_id == node_id) | (Route.end_node_id == node_id))
        ).all()
        db.execute(update(Route).where(Route.start_node_id == node_id).values(geom=func.ST_SetPoint(Route.geom, 0, new_point)))
        db.execute(update(Route).where(Route.end_node_id == node_id).values(geom=func.ST_SetPoint(Route.geom, -1, new_point)))
        for route_id in attached:
            _recompute_length(db, route_id)
        db.flush()
        _attach_node(db, project_id, node_id)
    db.commit()
    return _node_feature(*_load_node(db, project_id, node_id), _closure_count(db, node_id))


@router.delete("/nodes/{node_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_node(project_id: int, node_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> None:
    node, _geo = _load_node(db, project_id, node_id)
    cables = db.scalars(
        select(Cable.code).where((Cable.start_node_id == node_id) | (Cable.end_node_id == node_id))
    ).all()
    if cables:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Il nodo è l'estremo dei cavi {', '.join(sorted(cables))}: eliminali prima",
        )
    db.delete(node)
    db.commit()


@router.post("/routes", status_code=status.HTTP_201_CREATED)
def create_route(project_id: int, data: RouteCreate, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    get_project_or_404(project_id, db)
    coords = [tuple(c) for c in data.coordinates]
    # Toglie i vertici consecutivi ripetuti (doppio clic in fase di disegno).
    coords = [c for i, c in enumerate(coords) if i == 0 or c != coords[i - 1]]
    if len(coords) < 2:
        raise HTTPException(status_code=422, detail="Una tratta richiede almeno due punti distinti")

    start = _nearest_node(db, project_id, *coords[0])
    end = _nearest_node(db, project_id, *coords[-1])
    if start:
        coords[0] = (start[1], start[2])
    if end:
        coords[-1] = (end[1], end[2])
    if start and end and start[0] == end[0] and len(coords) == 2:
        raise HTTPException(status_code=422, detail="La tratta inizia e finisce sullo stesso nodo")
    if data.follow_roads:
        coords = _along_roads(coords, data.road_offset_m)

    route = Route(
        project_id=project_id,
        laying=data.laying,
        depth_cm=data.depth_cm,
        notes=data.notes,
        geom=from_shape(LineString(coords), srid=SRID),
        length_m=0,
        start_node_id=start[0] if start else None,
        end_node_id=end[0] if end else None,
        ducts=[Duct(**d.model_dump()) for d in data.ducts],
    )
    db.add(route)
    db.flush()
    _recompute_length(db, route.id)
    _join_free_ends(db, project_id, [route.id])
    db.commit()
    db.refresh(route)
    return _route_feature(*_load_route(db, project_id, route.id))


@router.patch("/routes/{route_id}")
def update_route(
    project_id: int, route_id: int, data: RouteUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    route, _geo = _load_route(db, project_id, route_id)
    changes = data.model_dump(exclude_unset=True)
    if not has_permission(user, "disegno") and set(changes) - {"status"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Il tuo ruolo permette di modificare solo lo stato della tratta")
    for key in ("laying", "depth_cm", "notes", "status"):
        if key in changes:
            if key in ("laying", "status") and changes[key] is None:
                raise HTTPException(status_code=422, detail="Il tipo di posa e lo stato sono obbligatori")
            setattr(route, key, changes[key])
    if data.ducts is not None:
        route.ducts = [Duct(**d.model_dump()) for d in data.ducts]
    if data.coordinates is not None:
        _reshape_route(db, project_id, route, data.coordinates)
    db.commit()
    db.expire_all()
    return _route_feature(*_load_route(db, project_id, route_id))


def _along_roads(coords: list[tuple[float, float]], offset_m: float) -> list[tuple[float, float]]:
    """Tracciato lungo le strade passando per i punti dati, spostato di lato. Gli estremi restano dove sono
    (sui nodi): il tratto dall'estremo alla strada è dritto."""
    url = get_settings().router_url
    if not url:
        raise HTTPException(status_code=422, detail="Seguire le strade non è attivo su questo server (ROUTER_URL)")
    try:
        road = road_routing.side_of_road(road_routing.follow_roads(url, coords), offset_m)
    except road_routing.RoutingError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return [coords[0], *(c for c in road if c not in (coords[0], coords[-1])), coords[-1]]


def _guide_points(line: LineString) -> list[tuple[float, float]]:
    """Pochi punti guida di una tratta già disegnata, per ripassarla lungo le strade.

    Una tratta già agganciata ha tanti vertici, tutti spostati di lato: ripassare da ognuno supera il limite del servizio
    e fa zig-zag tra i due lati. Si tengono gli estremi e i punti dove la linea cambia davvero direzione (più di 15 m)."""
    to_m, to_deg = _utm(line)
    line_m = shapely_transform(to_m, line)
    tolerance = 15.0
    simple = line_m.simplify(tolerance, preserve_topology=False)
    while len(simple.coords) > road_routing.MAX_POINTS:
        tolerance *= 2
        simple = line_m.simplify(tolerance, preserve_topology=False)
    coords = [(float(x), float(y)) for x, y in shapely_transform(to_deg, simple).coords]
    original = list(line.coords)
    coords[0], coords[-1] = (float(original[0][0]), float(original[0][1])), (float(original[-1][0]), float(original[-1][1]))
    return coords


@router.post("/routes/{route_id}/follow-roads")
def route_follow_roads(
    project_id: int, route_id: int, data: FollowRoadsIn, _: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    """Riporta una tratta già disegnata lungo il bordo della strada, passando per i suoi vertici attuali."""
    route, _geo = _load_route(db, project_id, route_id)
    line = to_shape(route.geom)
    _reshape_route(db, project_id, route, _along_roads(_guide_points(line), data.road_offset_m))
    db.commit()
    db.expire_all()
    return _route_feature(*_load_route(db, project_id, route_id))


@router.post("/routes/{route_id}/split-every")
def route_split_every(
    project_id: int, route_id: int, data: SplitEveryIn, _: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    """Mette un nodo ogni interval_m metri dall'inizio della tratta e la divide in tratte più corte, con gli stessi
    dati (posa, profondità, tubi, note). I cavi che la percorrono passano dalle nuove tratte."""
    route, _geo = _load_route(db, project_id, route_id)
    line = to_shape(route.geom)
    to_m, to_deg = _utm(line)
    line_m = shapely_transform(to_m, line)
    length = line_m.length
    cuts = []
    d = data.interval_m
    while d < length - 1:  # niente nodo a meno di un metro dalla fine
        cuts.append(d)
        d += data.interval_m
    if not cuts:
        raise HTTPException(status_code=422, detail=f"La tratta è lunga {length:.0f} m: niente da dividere ogni {data.interval_m:g} m")
    if len(cuts) > 500:
        raise HTTPException(status_code=422, detail="Troppi nodi: scegli una distanza più grande")
    new_nodes = []
    for d in cuts:
        x, y = shapely_transform(to_deg, line_m.interpolate(d)).coords[0]
        node = Node(project_id=project_id, kind=data.kind, code=_next_code(db, project_id, data.kind),
                    location=from_shape(Point(x, y), srid=SRID))
        db.add(node)
        db.flush()
        new_nodes.append(node)
    chain = _split_route(db, project_id, route, [(d, n.id) for d, n in zip(cuts, new_nodes, strict=True)])
    db.commit()
    return {"nodes": len(new_nodes), "routes": [r.id for r in chain], "interval_m": data.interval_m}


def _utm(line: LineString):
    lon, lat = line.interpolate(0.5, normalized=True).coords[0]
    epsg = road_routing._utm_epsg(lon, lat)
    return Transformer.from_crs(4326, epsg, always_xy=True).transform, Transformer.from_crs(epsg, 4326, always_xy=True).transform


def _split_route(db: Session, project_id: int, route: Route, cuts: list[tuple[float, int]]) -> list[Route]:
    """Divide la tratta nei punti indicati (metri dall'inizio, nodo che ci sta). I pezzi hanno gli stessi dati
    (posa, profondità, tubi, note) e gli estremi esattamente sui nodi; i cavi che la percorrono passano dai pezzi."""
    line = to_shape(route.geom)
    to_m, to_deg = _utm(line)
    line_m = shapely_transform(to_m, line)
    length = line_m.length
    cuts = sorted(cuts)
    bounds = [0.0, *(d for d, _n in cuts), length]
    pieces = [shapely_transform(to_deg, substring(line_m, a, b)) for a, b in zip(bounds, bounds[1:], strict=False)]
    ends = [route.start_node_id, *(n for _d, n in cuts), route.end_node_id]
    ducts = [{"kind": d.kind, "diameter_mm": d.diameter_mm, "color": d.color, "quantity": d.quantity} for d in route.ducts]
    chain = [route]
    for _piece in pieces[1:]:
        r = Route(project_id=project_id, laying=route.laying, depth_cm=route.depth_cm, notes=route.notes,
                  geom=route.geom, length_m=0, ducts=[Duct(**d) for d in ducts])
        db.add(r)
        chain.append(r)
    for r, piece, a, b in zip(chain, pieces, ends[:-1], ends[1:], strict=True):
        # Gli estremi dei pezzi coincidono esattamente con i nodi.
        coords = list(piece.coords)
        if a is not None:
            coords[0] = _node_xy(db, a)
        if b is not None:
            coords[-1] = _node_xy(db, b)
        r.geom = from_shape(LineString(coords), srid=SRID)
        r.start_node_id, r.end_node_id = a, b
    db.flush()
    for r in chain:
        _recompute_length(db, r.id)

    # Cavi: la tratta divisa diventa la sequenza dei pezzi, nel verso in cui il cavo la percorre.
    forward = [r.id for r in chain]
    for cable in db.scalars(select(Cable).join(CableRoute, CableRoute.cable_id == Cable.id).where(CableRoute.route_id == route.id).distinct()).all():
        segs = list(db.scalars(select(CableRoute).where(CableRoute.cable_id == cable.id).order_by(CableRoute.seq)))
        node = cable.start_node_id
        ordered: list[int] = []
        for seg in segs:
            r = route if seg.route_id == route.id else db.get(Route, seg.route_id)
            if seg.route_id == route.id:
                ordered += forward if node == ends[0] else forward[::-1]
                node = ends[-1] if node == ends[0] else ends[0]
            else:
                ordered.append(seg.route_id)
                node = r.end_node_id if r.start_node_id == node else r.start_node_id
        db.execute(delete(CableRoute).where(CableRoute.cable_id == cable.id))
        db.flush()
        for i, rid in enumerate(ordered):
            db.add(CableRoute(cable_id=cable.id, seq=i, route_id=rid))
    return chain


def _attach_node(db: Session, project_id: int, node_id: int) -> dict[str, int]:
    """Collega alla rete un nodo appena messo o spostato: gli estremi liberi di tratta vicini al nodo vi si
    agganciano, e una tratta che passa sul nodo viene divisa in due pezzi che finiscono sul nodo."""
    x, y = _node_xy(db, node_id)
    point = func.Geography(func.ST_SetSRID(func.ST_MakePoint(x, y), SRID))
    near = func.ST_DWithin(func.Geography(Route.geom), point, SNAP_TOLERANCE_M)
    routes = db.scalars(select(Route).where(Route.project_id == project_id, near).order_by(Route.id)).all()
    attached = split = 0
    to_split = []
    for route in routes:
        if node_id in (route.start_node_id, route.end_node_id):
            continue
        line = to_shape(route.geom)
        to_m, _to_deg = _utm(line)
        line_m = shapely_transform(to_m, line)
        p = shapely_transform(to_m, Point(x, y))
        coords = list(line.coords)
        changed = False
        for index, attr in ((0, "start_node_id"), (-1, "end_node_id")):
            if getattr(route, attr) is None and Point(line_m.coords[index]).distance(p) <= SNAP_TOLERANCE_M:
                other = route.end_node_id if attr == "start_node_id" else route.start_node_id
                if other == node_id:
                    continue  # la tratta finirebbe dove inizia
                coords[index] = (x, y)
                setattr(route, attr, node_id)
                changed = True
        if changed:
            route.geom = from_shape(LineString(coords), srid=SRID)
            db.flush()
            _recompute_length(db, route.id)
            attached += 1
            continue
        d = line_m.project(p)
        if line_m.distance(p) <= SNAP_TOLERANCE_M and 1.0 < d < line_m.length - 1.0:
            to_split.append((route, d))
    for route, d in to_split:
        _split_route(db, project_id, route, [(d, node_id)])
        split += 1
    return {"attached": attached, "split": split}


def _join_free_ends(db: Session, project_id: int, route_ids: list[int] | None = None) -> int:
    """Dove l'estremo libero di una tratta tocca un'altra tratta (il suo estremo o un punto in mezzo) senza un nodo,
    mette un pozzetto e ci aggancia le tratte: altrimenti lì i cavi non passano. Restituisce i pozzetti messi."""
    query = select(Route).where(Route.project_id == project_id, (Route.start_node_id.is_(None)) | (Route.end_node_id.is_(None)))
    if route_ids is not None:
        query = query.where(Route.id.in_(route_ids))
    added = 0
    for route_id in db.scalars(query.with_only_columns(Route.id).order_by(Route.id)).all():
        for attr, index in (("start_node_id", 0), ("end_node_id", -1)):
            route = db.get(Route, route_id)
            if getattr(route, attr) is not None:
                continue
            x, y = to_shape(route.geom).coords[index]
            if _nearest_node(db, project_id, x, y):
                continue  # ci pensa l'aggancio al nodo
            point = func.Geography(func.ST_SetSRID(func.ST_MakePoint(x, y), SRID))
            other = db.scalar(
                select(Route.id).where(
                    Route.project_id == project_id, Route.id != route_id,
                    func.ST_DWithin(func.Geography(Route.geom), point, SNAP_TOLERANCE_M),
                ).limit(1)
            )
            if other is None:
                continue
            node = Node(project_id=project_id, kind="pozzetto", code=_next_code(db, project_id, "pozzetto"),
                        location=from_shape(Point(x, y), srid=SRID))
            db.add(node)
            db.flush()
            _attach_node(db, project_id, node.id)
            added += 1
    return added


def _node_xy(db: Session, node_id: int) -> tuple[float, float]:
    return tuple(db.execute(select(func.ST_X(Node.location), func.ST_Y(Node.location)).where(Node.id == node_id)).one())


def _reshape_route(db: Session, project_id: int, route: Route, coordinates: list) -> None:
    """Nuovo tracciato della tratta. Un estremo agganciato a un nodo resta sul nodo (si sposta
    spostando il nodo); un estremo libero si aggancia al nodo vicino, come quando si disegna."""
    coords = [tuple(c) for c in coordinates]
    coords = [c for i, c in enumerate(coords) if i == 0 or c != coords[i - 1]]
    ends = []
    for index, node_id in ((0, route.start_node_id), (-1, route.end_node_id)):
        if node_id is not None:
            coords[index] = _node_xy(db, node_id)
            ends.append(node_id)
        else:
            near = _nearest_node(db, project_id, *coords[index])
            if near:
                coords[index] = (near[1], near[2])
            ends.append(near[0] if near else None)
    coords = [c for i, c in enumerate(coords) if i == 0 or c != coords[i - 1]]
    if len(coords) < 2:
        raise HTTPException(status_code=422, detail="Una tratta richiede almeno due punti distinti")
    if ends[0] is not None and ends[0] == ends[1] and len(coords) == 2:
        raise HTTPException(status_code=422, detail="La tratta inizia e finisce sullo stesso nodo")
    route.start_node_id, route.end_node_id = ends
    route.geom = from_shape(LineString(coords), srid=SRID)
    db.flush()
    _recompute_length(db, route.id)


@router.delete("/routes/{route_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_route(project_id: int, route_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> None:
    route, _geo = _load_route(db, project_id, route_id)
    cables = db.scalars(
        select(Cable.code).join(CableRoute, CableRoute.cable_id == Cable.id).where(CableRoute.route_id == route_id)
    ).all()
    if cables:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Nella tratta passano i cavi {', '.join(sorted(set(cables)))}: eliminali prima",
        )
    db.delete(route)
    db.commit()


@router.post("/network/reconnect")
def reconnect_network(project_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """Ripara la rete disegnata prima dei nodi: aggancia ai nodi gli estremi liberi delle tratte e divide le tratte
    che passano sopra un nodo. Dice quanti estremi restano liberi (tratte che finiscono nel vuoto)."""
    get_project_or_404(project_id, db)
    total = {"attached": 0, "split": 0}
    for node_id in db.scalars(select(Node.id).where(Node.project_id == project_id).order_by(Node.id)).all():
        for key, value in _attach_node(db, project_id, node_id).items():
            total[key] += value
    total["junctions"] = 0
    for _ in range(5):  # una tratta divisa può lasciare un estremo libero su un pezzo nuovo
        added = _join_free_ends(db, project_id)
        total["junctions"] += added
        if not added:
            break
    db.commit()
    free = db.scalar(
        select(func.count()).select_from(Route).where(Route.project_id == project_id, Route.start_node_id.is_(None))
    ) + db.scalar(select(func.count()).select_from(Route).where(Route.project_id == project_id, Route.end_node_id.is_(None)))
    return {**total, "free_ends": free}


@router.get("/network/summary", response_model=NetworkSummary)
def network_summary(project_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> NetworkSummary:
    get_project_or_404(project_id, db)
    node_counts = dict(
        db.execute(select(Node.kind, func.count(Node.id)).where(Node.project_id == project_id).group_by(Node.kind)).all()
    )
    route_rows = db.execute(
        select(Route.laying, func.count(Route.id), func.coalesce(func.sum(Route.length_m), 0))
        .where(Route.project_id == project_id)
        .group_by(Route.laying)
    ).all()
    duct_rows = db.execute(
        select(Duct.kind, Duct.diameter_mm, func.sum(Route.length_m * Duct.quantity))
        .join(Route, Duct.route_id == Route.id)
        .where(Route.project_id == project_id)
        .group_by(Duct.kind, Duct.diameter_mm)
        .order_by(Duct.kind, Duct.diameter_mm)
    ).all()
    routes_by_laying = {laying: (count, float(length)) for laying, count, length in route_rows}
    return NetworkSummary(
        nodes={kind: node_counts.get(kind, 0) for kind in get_args(NodeKind)},
        routes=[
            LayingSummary(laying=laying, routes=routes_by_laying.get(laying, (0, 0.0))[0],
                          length_m=round(routes_by_laying.get(laying, (0, 0.0))[1], 2))
            for laying in get_args(LayingType)
        ],
        ducts=[DuctSummary(kind=k, diameter_mm=d, length_m=round(float(m), 2)) for k, d, m in duct_rows],
        total_route_length_m=round(sum(length for _c, length in routes_by_laying.values()), 2),
    )
