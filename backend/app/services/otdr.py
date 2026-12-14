"""Ricerca del guasto da una misura OTDR: dalla distanza misurata al punto sulla mappa.

La distanza ottica si percorre lungo i cavi, tratta per tratta. La scorta di ogni cavo si considera arrotolata
metà in ciascun nodo di estremità; l'eccesso di fibra (la fibra è più lunga del cavo che la contiene) si toglie in
proporzione."""

from __future__ import annotations

from dataclasses import dataclass

from geoalchemy2.shape import to_shape
from pyproj import Transformer
from shapely.geometry import LineString
from shapely.ops import transform as shapely_transform
from sqlalchemy.orm import Session

from app.models import Cable, Node, Route
from app.services.export import utm_epsg


@dataclass
class Leg:
    """Un cavo percorso da un nodo all'altro."""

    cable: Cable
    from_node: int
    to_node: int


class OtdrError(Exception):
    pass


def _oriented_routes(db: Session, cable: Cable, from_node: int) -> list[tuple[Route, list[tuple[float, float]], int, int]]:
    """Tratte del cavo nell'ordine di percorrenza a partire da from_node, con le coordinate orientate."""
    routes = [db.get(Route, seg.route_id) for seg in cable.segments]
    if from_node == cable.end_node_id:
        routes = routes[::-1]
    elif from_node != cable.start_node_id:
        raise OtdrError(f"Il cavo {cable.code} non parte da quel nodo")
    out = []
    current = from_node
    for r in routes:
        coords = [(float(x), float(y)) for x, y in to_shape(r.geom).coords]
        if r.start_node_id == current:
            nxt = r.end_node_id
        elif r.end_node_id == current:
            coords, nxt = coords[::-1], r.start_node_id
        else:
            raise OtdrError(f"Le tratte del cavo {cable.code} non sono collegate tra loro: controlla il suo percorso")
        out.append((r, coords, current, nxt))
        current = nxt
    return out


def _point_on(coords: list[tuple[float, float]], fraction: float) -> tuple[float, float]:
    lon, lat = coords[0]
    epsg = utm_epsg(lon, lat)
    to_m = Transformer.from_crs(4326, epsg, always_xy=True).transform
    to_deg = Transformer.from_crs(epsg, 4326, always_xy=True).transform
    line = shapely_transform(to_m, LineString(coords))
    p = shapely_transform(to_deg, line.interpolate(max(0.0, min(1.0, fraction)), normalized=True))
    return (round(p.x, 7), round(p.y, 7))


def locate(db: Session, legs: list[Leg], distance_m: float, excess_pct: float, tail: list[tuple[float, float]] | None = None,
           tail_label: str | None = None) -> dict:
    """Punto a distance_m (distanza ottica) lungo i cavi, poi lungo l'eventuale tratto finale (tail, in linea d'aria)."""
    codes = {}

    def code(node_id: int | None) -> str | None:
        if node_id is None:
            return None
        if node_id not in codes:
            n = db.get(Node, node_id)
            codes[node_id] = n.code if n else None
        return codes[node_id]

    remaining = distance_m / (1 + excess_pct / 100)
    walked = 0.0  # distanza percorsa lungo il cavo (senza eccesso)
    last_node, last_at = (legs[0].from_node if legs else None), 0.0

    def result(coords, cable, route, prev_node, prev_at, next_node, next_at, where):
        factor = 1 + excess_pct / 100
        return {
            "coordinates": list(coords),
            "where": where,
            "cable_id": cable.id if cable else None,
            "cable_code": cable.code if cable else None,
            "route_id": route.id if route else None,
            "previous_node": {"code": code(prev_node), "distance_m": round((walked - prev_at) * factor, 1)} if prev_node else None,
            "next_node": {"code": code(next_node), "distance_m": round((next_at - walked) * factor, 1)} if next_node else None,
            "beyond_end": False,
        }

    for leg in legs:
        half = (leg.cable.slack_m or 0) / 2
        routes = _oriented_routes(db, leg.cable, leg.from_node)
        start_xy = routes[0][1][0] if routes else None
        if remaining <= half and start_xy:
            walked += remaining
            return result(start_xy, leg.cable, None, leg.from_node, walked - remaining, None, 0, "scorta")
        remaining -= half
        walked += half
        for route, coords, a, b in routes:
            length = route.length_m
            if remaining <= length:
                walked += remaining
                xy = _point_on(coords, remaining / length if length else 0)
                return result(xy, leg.cable, route, a, walked - remaining, b, walked - remaining + length, "tratta")
            remaining -= length
            walked += length
            last_node, last_at = b, walked
        end_xy = routes[-1][1][-1] if routes else None
        if remaining <= half and end_xy:
            walked += remaining
            return result(end_xy, leg.cable, None, leg.to_node, last_at, None, 0, "scorta")
        remaining -= half
        walked += half
        last_node, last_at = leg.to_node, walked

    if tail and len(tail) >= 2:
        line_len = _length_m(tail)
        if remaining <= line_len:
            walked += remaining
            xy = _point_on(tail, remaining / line_len if line_len else 0)
            out = result(xy, None, None, last_node, last_at, None, 0, "collegamento")
            out["tail_label"] = tail_label
            return out
        remaining -= line_len
        walked += line_len
        end = tail[-1]
    else:
        end = None
        if legs:
            routes = _oriented_routes(db, legs[-1].cable, legs[-1].from_node)
            end = routes[-1][1][-1] if routes else None
    if end is None:
        raise OtdrError("Il percorso non ha tratte")
    total = (walked) * (1 + excess_pct / 100)
    return {
        "coordinates": list(end),
        "where": "oltre",
        "cable_id": None,
        "cable_code": None,
        "route_id": None,
        "previous_node": {"code": code(last_node), "distance_m": 0.0} if last_node else None,
        "next_node": None,
        "beyond_end": True,
        "path_length_m": round(total, 1),
    }


def _length_m(coords: list[tuple[float, float]]) -> float:
    lon, lat = coords[0]
    to_m = Transformer.from_crs(4326, utm_epsg(lon, lat), always_xy=True).transform
    return shapely_transform(to_m, LineString(coords)).length


def path_length(db: Session, legs: list[Leg], excess_pct: float, tail: list[tuple[float, float]] | None = None) -> float:
    total = sum((leg.cable.slack_m or 0) + sum(r.length_m for r, *_ in _oriented_routes(db, leg.cable, leg.from_node)) for leg in legs)
    if tail and len(tail) >= 2:
        total += _length_m(tail)
    return round(total * (1 + excess_pct / 100), 1)
