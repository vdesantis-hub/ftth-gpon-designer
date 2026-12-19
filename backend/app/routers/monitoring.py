"""Monitoraggio della rete dall'ACS: stato degli ONT sulla mappa, OLT nei POP e guasto probabile.

Collegamenti tra mappa e ACS (negli attributi dei nodi):
- nodo ONT: ``acs_serial`` = numero di serie dell'ONT (es. HWTC1A2B3C00);
- nodo POP: ``acs_olt_id`` = identificativo dell'OLT nell'ACS.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from collections import defaultdict

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, aliased

from app.config import get_settings
from app.db import get_db
from app.models import Building, Cable, CableRoute, Link, Node, Route, Splitter, User
from app.routers.projects import get_project_or_404
from app.security import get_current_user
from app.services import acs
from app.services.design import project_rules
from app.services.fiber import node_codes, splitter_chain_path

router = APIRouter(prefix="/api/projects/{project_id}/monitoring", tags=["monitoring"])

# Livelli di stato di un ONT sulla mappa.
OK, LOW, OFFLINE, POWER_OFF, UNKNOWN, NOT_FOUND, NO_SERIAL = (
    "ok", "segnale_basso", "offline", "spento", "sconosciuto", "non_trovato", "senza_seriale",
)


def _is_power_off(cause: str | None) -> bool:
    """«dying-gasp»: l'ONT ha avvisato che stava perdendo l'alimentazione (cliente che spegne), non la fibra."""
    return "dying" in (cause or "").lower()


def _age_minutes(ts: str | None) -> float | None:
    """Minuti trascorsi da una data ISO dell'ACS (None se manca o vale la data zero di Go)."""
    if not ts or ts.startswith("0001"):
        return None
    try:
        t = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - t).total_seconds() / 60


def unknown_reason(o: dict, olt: dict | None, acs_age_s: float | None, refresh_s: int, stale_minutes: int) -> str | None:
    """Perché lo stato dell'ONT non è affidabile: in quel caso non va mostrato online né offline."""
    if acs_age_s is not None and acs_age_s > max(3 * refresh_s, 120):
        return f"ACS non raggiungibile da {round(acs_age_s / 60)} min: stato non aggiornato."
    if olt is not None and olt.get("reachable") is False:
        name = olt.get("name") or olt.get("id")
        return f"L'ACS non riesce a contattare l'OLT {name}: stato non aggiornato."
    age = _age_minutes(o.get("updatedAt"))
    if age is not None and age > stale_minutes:
        return f"Ultima lettura dell'ACS {round(age)} min fa: stato non aggiornato."
    return None


def ont_level(o: dict | None, rx_low: float) -> str:
    if o is None:
        return NOT_FOUND
    status = (o.get("status") or "").lower()
    if status == "online":
        rx = o.get("rxPower")
        return LOW if isinstance(rx, (int, float)) and rx < rx_low else OK
    if status == "offline":
        return POWER_OFF if _is_power_off(o.get("lastDownCause")) else OFFLINE
    return UNKNOWN


# --- percorso di ogni ONT ----------------------------------------------------------------------------------


def _ont_paths(db: Session, project_id: int, ont_nodes: list[Node], codes: dict[int, str]) -> dict[int, list[str]]:
    """Per ogni nodo ONT la sequenza di elementi dall'OLT all'ONT: "pon:<pop>:<porta>", "node:<id>", "cable:<id>".

    L'ONT è servito dal PTE all'altro capo del suo cavo drop; senza cavo, dal PTE dell'edificio più vicino."""
    if not ont_nodes:
        return {}
    ont_ids = [n.id for n in ont_nodes]
    splitter_nodes = set(db.scalars(select(Splitter.node_id).where(Splitter.node_id.in_(select(Node.id).where(Node.project_id == project_id)))))
    feeding: dict[int, tuple[int, int]] = {}  # ont -> (pte, cavo drop)
    for c in db.scalars(select(Cable).where(Cable.project_id == project_id, Cable.start_node_id.in_(ont_ids) | Cable.end_node_id.in_(ont_ids))):
        for ont, other in ((c.start_node_id, c.end_node_id), (c.end_node_id, c.start_node_id)):
            if ont in ont_ids and other in splitter_nodes and ont not in feeding:
                feeding[ont] = (other, c.id)
    missing = [i for i in ont_ids if i not in feeding]
    near_pte: dict[int, int] = {}
    if missing:
        radius = project_rules(get_project_or_404(project_id, db)).ont_radius_m
        ont = aliased(Node)
        rows = db.execute(
            select(ont.id, Building.pte_node_id)
            .join(Building, (Building.project_id == ont.project_id) & Building.pte_node_id.is_not(None))
            .where(ont.id.in_(missing), func.ST_DWithin(func.Geography(Building.location), func.Geography(ont.location), radius))
            .order_by(ont.id, func.ST_Distance(func.Geography(Building.location), func.Geography(ont.location)))
        ).all()
        for oid, pte in rows:
            near_pte.setdefault(oid, pte)

    chains: dict[int, list[str] | None] = {}

    def chain_of(pte: int) -> list[str] | None:
        if pte in chains:
            return chains[pte]
        splitters = db.scalars(select(Splitter).where(Splitter.node_id == pte).order_by(Splitter.level.desc(), Splitter.id)).all()
        fed = [s for s in splitters if db.scalar(select(Link.id).where(Link.target_splitter_id == s.id))]
        seq: list[str] | None = None
        if fed:
            path = splitter_chain_path(db, fed[0], codes)
            if path["complete"]:
                seq = []
                for st in path["steps"]:
                    if st["type"] == "olt":
                        # La porta PON rappresenta anche l'OLT: se cadono tutte le sue porte compaiono tutte.
                        seq.append(f"pon:{st['node_id']}:{st['port']}")
                    elif st["type"] == "fiber":
                        seq += [f"cable:{st['cable_id']}", f"node:{st['to_node_id']}"]
                    elif st["type"] in ("splice", "splitter"):
                        seq.append(f"node:{st['node_id']}")
                # Il nodo di arrivo di un cavo coincide con giunti e splitter che seguono: niente doppioni.
                seq = [k for i, k in enumerate(seq) if i == 0 or seq[i - 1] != k]
        chains[pte] = seq
        return seq

    result: dict[int, list[str]] = {}
    for n in ont_nodes:
        if n.id in feeding:
            pte, drop = feeding[n.id]
            base = chain_of(pte)
            if base is not None:
                tail = [f"node:{pte}"] if base[-1] != f"node:{pte}" else []
                result[n.id] = base + tail + [f"cable:{drop}", f"node:{n.id}"]
        elif n.id in near_pte:
            base = chain_of(near_pte[n.id])
            if base is not None:
                result[n.id] = base + [f"node:{n.id}"]
    return result


def find_faults(paths: dict[int, list[str]], levels: dict[int, str]) -> list[dict]:
    """Punto di guasto probabile: il primo elemento (dall'OLT) sotto cui TUTTI gli ONT monitorati sono offline.

    Contano solo gli ONT letti dall'ACS. Gli ONT spenti dal cliente (dying-gasp) non sono guasti di fibra:
    non vengono considerati né guasti né funzionanti."""
    monitored = {o: p for o, p in paths.items() if levels.get(o) in (OK, LOW, OFFLINE)}
    below: dict[str, set[int]] = defaultdict(set)
    for o, seq in monitored.items():
        for k in seq:
            below[k].add(o)
    down = {o for o in monitored if levels[o] == OFFLINE}
    faults: dict[str, dict] = {}
    for o in sorted(down):
        seq = monitored[o]
        for i, k in enumerate(seq):
            if below[k] <= down:
                faults.setdefault(k, {"element": k, "upstream": seq[i - 1] if i > 0 else None, "onts": sorted(below[k])})
                break
    out = list(faults.values())
    for f in out:
        f["count"] = len(f["onts"])
        f["kind"] = "singolo" if f["count"] == 1 else "comune"
    return sorted(out, key=lambda f: -f["count"])


# --- risposte ----------------------------------------------------------------------------------------------


def _element_label(db: Session, key: str, codes: dict[int, str]) -> tuple[str, dict | None]:
    kind, _, rest = key.partition(":")
    if kind == "node":
        nid = int(rest)
        geom = db.scalar(select(func.ST_AsGeoJSON(Node.location)).where(Node.id == nid))
        return codes.get(nid) or f"nodo {nid}", json.loads(geom) if geom else None
    if kind == "cable":
        cid = int(rest)
        cable = db.get(Cable, cid)
        geom = db.scalar(
            select(func.ST_AsGeoJSON(func.ST_LineMerge(func.ST_Collect(Route.geom))))
            .join(CableRoute, CableRoute.route_id == Route.id)
            .where(CableRoute.cable_id == cid)
        )
        return f"cavo {cable.code}" if cable else f"cavo {cid}", json.loads(geom) if geom else None
    pop, _, port = rest.partition(":")
    geom = db.scalar(select(func.ST_AsGeoJSON(Node.location)).where(Node.id == int(pop)))
    return f"porta PON {port} dell'OLT in {codes.get(int(pop), 'POP')}", json.loads(geom) if geom else None


@router.get("")
def monitoring(project_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    get_project_or_404(project_id, db)
    settings = get_settings()
    snap = acs.snapshot()
    if snap is None:
        return {"enabled": False}
    by_sn = {acs.normalize_sn(o.get("sn")): o for o in snap.onts if o.get("sn")}
    olts = {o.get("id"): o for o in snap.olts}
    nodes = db.scalars(select(Node).where(Node.project_id == project_id, Node.kind.in_(("ont", "pop")))).all()
    codes = node_codes(db, project_id)
    ont_nodes = [n for n in nodes if n.kind == "ont"]
    pop_olt = {n.id: str(n.attributes.get("acs_olt_id") or "") for n in nodes if n.kind == "pop"}

    acs_age = time.time() - snap.fetched_at if snap.fetched_at else None
    refresh = max(10, settings.acs_refresh_s)
    paths = _ont_paths(db, project_id, [n for n in ont_nodes if n.attributes.get("acs_serial")], codes)
    onts_out, levels = [], {}
    for n in ont_nodes:
        serial = acs.normalize_sn(n.attributes.get("acs_serial"))
        o = by_sn.get(serial) if serial else None
        level = ont_level(o, settings.acs_rx_low_dbm) if serial else NO_SERIAL
        reason = None
        if o is not None:
            reason = unknown_reason(o, olts.get(o.get("oltId")), acs_age, refresh, settings.acs_stale_minutes)
            if reason:
                level = UNKNOWN
        levels[n.id] = level
        entry = {"node_id": n.id, "code": n.code, "serial": serial or None, "level": level}
        if reason:
            entry["unknown_reason"] = reason
            entry["warning"] = reason
        if o is not None:
            olt = olts.get(o.get("oltId"), {})
            entry.update(
                acs_id=o.get("id"), status=o.get("status"), rx_power=o.get("rxPower"), tx_power=o.get("txPower"),
                olt_rx_power=o.get("oltRxPower"), distance=o.get("distance"), last_down_cause=o.get("lastDownCause"),
                description=o.get("description"), olt_name=olt.get("name") or o.get("oltName"), port=o.get("portPath"),
                onu_id=o.get("onuId"), updated_at=o.get("updatedAt"), link=acs.public_link("ont", o.get("id", "")),
            )
            # L'OLT del POP da cui parte il percorso in mappa deve essere quella che vede l'ONT nell'ACS.
            seq = paths.get(n.id)
            if seq and seq[0].startswith("pon:"):
                pop = int(seq[0].split(":")[1])
                expected = pop_olt.get(pop)
                if expected and o.get("oltId") and expected != o.get("oltId"):
                    mismatch = f"Nell'ACS l'ONT è sull'OLT {olt.get('name') or o.get('oltId')}, ma in mappa arriva da {codes.get(pop)}."
                    entry["warning"] = f"{entry['warning']} {mismatch}" if entry.get("warning") else mismatch
        onts_out.append(entry)

    active = [a for a in snap.alarms if not a.get("cleared") or str(a.get("cleared")).startswith("0001")]
    olts_out = []
    for nid, oid in pop_olt.items():
        if not oid:
            continue
        o = olts.get(oid)
        mine = [x for x in snap.onts if x.get("oltId") == oid]
        olts_out.append({
            "node_id": nid, "code": codes.get(nid), "acs_olt_id": oid, "found": o is not None,
            "name": (o or {}).get("name"), "reachable": (o or {}).get("reachable"), "last_error": (o or {}).get("lastError"),
            # OLT non raggiungibile: lo stato degli ONT è quello vecchio, non si conta come online o offline.
            "onts_online": 0 if (o or {}).get("reachable") is False else sum(1 for x in mine if x.get("status") == "online"),
            "onts_offline": 0 if (o or {}).get("reachable") is False else sum(1 for x in mine if x.get("status") == "offline"),
            "onts_unknown": len(mine) if (o or {}).get("reachable") is False else 0,
            "alarms": [{"severity": a.get("severity"), "kind": a.get("kind"), "text": a.get("text"), "time": a.get("time")}
                       for a in active if a.get("oltId") == oid and a.get("kind") in ("olt-down", "pon-down", "trap")][:20],
            "link": acs.public_link("olt", oid),
        })

    faults = []
    for f in find_faults(paths, levels):
        label, geom = _element_label(db, f["element"], codes)
        up_label = _element_label(db, f["upstream"], codes)[0] if f["upstream"] else None
        faults.append({**f, "label": label, "upstream_label": up_label, "geometry": geom,
                       "ont_codes": [codes.get(o) for o in f["onts"]]})

    linked = {acs.normalize_sn(n.attributes.get("acs_serial")) for n in ont_nodes if n.attributes.get("acs_serial")}
    return {
        "enabled": True,
        "error": snap.error,
        "updated_at": snap.fetched_at or None,
        "age_s": round(time.time() - snap.fetched_at) if snap.fetched_at else None,
        "rx_low_dbm": settings.acs_rx_low_dbm,
        "refresh_s": max(10, settings.acs_refresh_s),
        "onts": onts_out,
        "olts": olts_out,
        "faults": faults,
        "acs_onts_total": len(by_sn),
        "acs_onts_unlinked": len(set(by_sn) - linked),
    }


@router.get("/acs")
def acs_lists(project_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """Elenchi dell'ACS per scegliere il seriale di un ONT o l'OLT di un POP."""
    get_project_or_404(project_id, db)
    snap = acs.snapshot()
    if snap is None:
        return {"enabled": False, "onts": [], "olts": []}
    linked = {
        acs.normalize_sn(a): nid
        for nid, a in db.execute(select(Node.id, Node.attributes["acs_serial"].astext).where(Node.project_id == project_id, Node.kind == "ont"))
        if a
    }
    olt_names = {o.get("id"): o.get("name") for o in snap.olts}
    onts = sorted(
        (
            {
                "sn": acs.normalize_sn(o.get("sn")), "description": o.get("description"), "address": o.get("address"),
                "olt_name": olt_names.get(o.get("oltId")) or o.get("oltName"), "port": o.get("portPath"), "status": o.get("status"),
                "linked_node_id": linked.get(acs.normalize_sn(o.get("sn"))),
            }
            for o in snap.onts if o.get("sn")
        ),
        key=lambda x: (x["linked_node_id"] is not None, x["description"] or "", x["sn"]),
    )
    return {
        "enabled": True, "error": snap.error, "onts": onts,
        "olts": [{"id": o.get("id"), "name": o.get("name"), "reachable": o.get("reachable")} for o in snap.olts],
    }


class MatchIn(BaseModel):
    apply: bool = False
    max_distance_m: float | None = Field(default=None, gt=0, le=500)


@router.post("/match")
def match_by_position(project_id: int, body: MatchIn, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """Abbina gli ONT dell'ACS con una posizione ai nodi ONT senza seriale più vicini (uno a uno).

    Con apply=false mostra soltanto le coppie proposte."""
    get_project_or_404(project_id, db)
    snap = acs.snapshot()
    if snap is None:
        return {"enabled": False, "pairs": []}
    limit = body.max_distance_m or get_settings().acs_match_distance_m
    nodes = db.scalars(select(Node).where(Node.project_id == project_id, Node.kind == "ont")).all()
    linked = {acs.normalize_sn(n.attributes.get("acs_serial")) for n in nodes if n.attributes.get("acs_serial")}
    free = [n for n in nodes if not n.attributes.get("acs_serial")]
    candidates: list[tuple[float, int, dict]] = []
    if free:
        free_ids = [n.id for n in free]
        for o in snap.onts:
            sn = acs.normalize_sn(o.get("sn"))
            lat, lng = o.get("lat"), o.get("lng")
            if not sn or sn in linked or not isinstance(lat, (int, float)) or not isinstance(lng, (int, float)):
                continue
            point = func.Geography(func.ST_SetSRID(func.ST_MakePoint(lng, lat), 4326))
            rows = db.execute(
                select(Node.id, func.ST_Distance(func.Geography(Node.location), point))
                .where(Node.id.in_(free_ids), func.ST_DWithin(func.Geography(Node.location), point, limit))
            ).all()
            candidates += [(float(d), nid, o) for nid, d in rows]
    candidates.sort(key=lambda c: c[0])
    used_nodes: set[int] = set()
    used_sn: set[str] = set()
    pairs = []
    by_id = {n.id: n for n in free}
    for dist, nid, o in candidates:
        sn = acs.normalize_sn(o.get("sn"))
        if nid in used_nodes or sn in used_sn:
            continue
        used_nodes.add(nid)
        used_sn.add(sn)
        pairs.append({"node_id": nid, "node_code": by_id[nid].code, "sn": sn, "description": o.get("description"),
                      "address": o.get("address"), "distance_m": round(dist, 1)})
    if body.apply and pairs:
        for p in pairs:
            n = by_id[p["node_id"]]
            n.attributes = {**n.attributes, "acs_serial": p["sn"]}
        db.commit()
    return {"enabled": True, "max_distance_m": limit, "pairs": pairs, "applied": bool(body.apply and pairs)}
