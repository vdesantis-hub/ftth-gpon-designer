"""Logica della rete ottica: percorsi su tratte e cavi, fibre libere, percorsi ottici."""

from __future__ import annotations

import heapq
from collections import defaultdict
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Cable, CableRoute, Link, LinkFiber, Node, Route, Splice, Splitter

# Perdita di inserzione tipica (massima) degli splitter PLC, in dB.
SPLITTER_LOSS_DB = {2: 3.7, 4: 7.3, 8: 10.5, 16: 13.7, 32: 17.1, 64: 20.5}

DEFAULT_PON_PORTS = 16


class NetworkError(ValueError):
    """Errore di progettazione leggibile dall'utente."""


@dataclass
class Edge:
    id: int
    a: int
    b: int
    weight: float


def shortest_path(edges: list[Edge], start: int, goal: int) -> list[tuple[Edge, int, int]] | None:
    """Dijkstra su un grafo non orientato. Restituisce (arco, da, a) in ordine, o None."""
    adjacency: dict[int, list[tuple[Edge, int]]] = defaultdict(list)
    for e in edges:
        adjacency[e.a].append((e, e.b))
        adjacency[e.b].append((e, e.a))
    best = {start: 0.0}
    previous: dict[int, tuple[Edge, int]] = {}
    queue = [(0.0, start)]
    while queue:
        dist, node = heapq.heappop(queue)
        if node == goal:
            break
        if dist > best.get(node, float("inf")):
            continue
        for edge, other in adjacency[node]:
            nd = dist + edge.weight
            if nd < best.get(other, float("inf")):
                best[other] = nd
                previous[other] = (edge, node)
                heapq.heappush(queue, (nd, other))
    if goal not in previous and goal != start:
        return None
    path: list[tuple[Edge, int, int]] = []
    node = goal
    while node != start:
        edge, prev = previous[node]
        path.append((edge, prev, node))
        node = prev
    return list(reversed(path))


def _no_path_message(db: Session, routes: list[Route], start_node: int, end_node: int) -> str:
    """Spiega perché i due nodi non sono collegati e come rimediare."""
    codes = dict(db.execute(select(Node.id, Node.code).where(Node.id.in_([start_node, end_node]))).all())
    a, b = codes.get(start_node, "?"), codes.get(end_node, "?")
    touched = {r.start_node_id for r in routes} | {r.end_node_id for r in routes}
    isolated = [codes.get(n, "?") for n in (start_node, end_node) if n not in touched]
    msg = f"Nessuna sequenza di tratte collega {a} e {b}."
    if isolated:
        msg += f" Nessuna tratta è agganciata a {' né a '.join(isolated)}."
    else:
        msg += " Le tratte tra i due nodi hanno un'interruzione: un estremo non agganciato a un nodo."
    return msg + " Usa «Ricollega tratte ai nodi» nella barra degli strumenti, poi controlla le tratte con estremi liberi."


def route_path(db: Session, project_id: int, start_node: int, end_node: int) -> list[tuple[Route, int, int]]:
    routes = db.scalars(
        select(Route).where(
            Route.project_id == project_id, Route.start_node_id.is_not(None), Route.end_node_id.is_not(None)
        )
    ).all()
    by_id = {r.id: r for r in routes}
    path = shortest_path([Edge(r.id, r.start_node_id, r.end_node_id, r.length_m) for r in routes], start_node, end_node)
    if not path:
        raise NetworkError(_no_path_message(db, routes, start_node, end_node))
    return [(by_id[e.id], a, b) for e, a, b in path]


def cable_length(db: Session, cable: Cable) -> float:
    total = db.scalar(
        select(func.coalesce(func.sum(Route.length_m), 0))
        .join(CableRoute, CableRoute.route_id == Route.id)
        .where(CableRoute.cable_id == cable.id)
    )
    return float(total) + cable.slack_m


def link_fibers(db: Session, cable_id: int) -> set[int]:
    """Fibre del cavo usate dai percorsi ottici verso gli splitter."""
    return set(db.scalars(select(LinkFiber.fiber).where(LinkFiber.cable_id == cable_id)))


def used_fibers(db: Session, cable_id: int) -> set[int]:
    """Fibre occupate: percorsi ottici più giunzioni inserite a mano (non disponibili per nuovi percorsi)."""
    manual = db.execute(
        select(Splice.cable_a_id, Splice.fiber_a, Splice.cable_b_id, Splice.fiber_b).where(
            Splice.kind == "manuale", (Splice.cable_a_id == cable_id) | (Splice.cable_b_id == cable_id)
        )
    ).all()
    spliced = {fa for ca, fa, _, _ in manual if ca == cable_id} | {fb for _, _, cb, fb in manual if cb == cable_id}
    return link_fibers(db, cable_id) | spliced


def cable_path(db: Session, project_id: int, start_node: int, end_node: int) -> list[tuple[Cable, int, int]]:
    cables = db.scalars(select(Cable).where(Cable.project_id == project_id)).all()
    by_id = {c.id: c for c in cables}
    # Peso: lunghezza del cavo; i cavi senza fibre libere non sono utilizzabili.
    edges = []
    for c in cables:
        if len(used_fibers(db, c.id)) < c.fiber_count:
            edges.append(Edge(c.id, c.start_node_id, c.end_node_id, cable_length(db, c) + 1))
    path = shortest_path(edges, start_node, end_node)
    if path is None:
        a, b = db.get(Node, start_node), db.get(Node, end_node)
        raise NetworkError(f"Nessun cavo con fibre libere collega {a.code} a {b.code}.")
    return [(by_id[e.id], a, b) for e, a, b in path]


def allocate_link_fibers(db: Session, link: Link, project_id: int, from_node: int, to_node: int) -> None:
    """Assegna al collegamento la prima fibra libera di ogni cavo sul percorso più corto."""
    link.fibers = []
    db.flush()
    if from_node == to_node:
        return  # sorgente e splitter nello stesso nodo: bretella interna
    for seq, (cable, a, b) in enumerate(cable_path(db, project_id, from_node, to_node)):
        taken = used_fibers(db, cable.id)
        fiber = next(n for n in range(1, cable.fiber_count + 1) if n not in taken)
        link.fibers.append(LinkFiber(seq=seq, cable_id=cable.id, fiber=fiber, from_node_id=a, to_node_id=b))
        db.flush()


def pon_ports(node: Node) -> int:
    try:
        return max(0, int(node.attributes.get("pon_ports", DEFAULT_PON_PORTS)))
    except (TypeError, ValueError):
        return DEFAULT_PON_PORTS


# --- percorso ottico -------------------------------------------------------


def _fiber_steps(db: Session, link: Link, codes: dict[int, str]) -> tuple[list[dict], float, int]:
    steps: list[dict] = []
    length = 0.0
    splices = 0
    for i, lf in enumerate(link.fibers):
        if i > 0:
            steps.append({"type": "splice", "node_id": lf.from_node_id, "node_code": codes.get(lf.from_node_id)})
            splices += 1
        cable = db.get(Cable, lf.cable_id)
        seg_len = cable_length(db, cable)
        length += seg_len
        steps.append(
            {
                "type": "fiber",
                "cable_id": cable.id,
                "cable_code": cable.code,
                "fiber": lf.fiber,
                "from_node_id": lf.from_node_id,
                "to_node_id": lf.to_node_id,
                "from_code": codes.get(lf.from_node_id),
                "to_code": codes.get(lf.to_node_id),
                "length_m": round(seg_len, 1),
            }
        )
    return steps, length, splices


def splitter_chain_path(db: Session, splitter: Splitter, codes: dict[int, str]) -> dict:
    """Risale dallo splitter fino alla porta OLT. Restituisce i passi dall'OLT verso lo splitter."""
    chain: list[dict] = []
    problems: list[str] = []
    fiber_length = 0.0
    splices = 0
    splitter_loss = 0.0
    current: Splitter | None = splitter
    output_into_child: int | None = None
    olt: dict | None = None
    visited: set[int] = set()
    while current is not None and current.id not in visited:
        visited.add(current.id)
        chain.insert(
            0,
            {
                "type": "splitter",
                "splitter_id": current.id,
                "node_id": current.node_id,
                "node_code": codes.get(current.node_id),
                "ratio": current.ratio,
                "level": current.level,
                "loss_db": current.loss_db,
                "output": output_into_child,
            },
        )
        splitter_loss += current.loss_db
        link = db.scalar(select(Link).where(Link.target_splitter_id == current.id))
        if link is None:
            problems.append(f"Lo splitter 1:{current.ratio} in {codes.get(current.node_id)} non è alimentato.")
            break
        steps, length, n_splices = _fiber_steps(db, link, codes)
        chain[0:0] = steps
        fiber_length += length
        splices += n_splices
        if link.source_splitter_id is not None:
            output_into_child = link.source_output
            current = db.get(Splitter, link.source_splitter_id)
        else:
            olt = {"type": "olt", "node_id": link.source_node_id, "node_code": codes.get(link.source_node_id), "port": link.olt_port}
            chain.insert(0, olt)
            current = None
    return {
        "steps": chain,
        "fiber_length_m": fiber_length,
        "splices": splices,
        "splitter_loss_db": round(splitter_loss, 2),
        "problems": problems,
        "complete": olt is not None and not problems,
    }


def node_codes(db: Session, project_id: int) -> dict[int, str]:
    return dict(db.execute(select(Node.id, Node.code).where(Node.project_id == project_id)).all())
