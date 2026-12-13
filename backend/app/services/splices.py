"""Cassette di giunzione e giunzioni fibra-fibra nei nodi."""

from __future__ import annotations

from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Cable, LinkFiber, Node, Splice, SpliceTray

TRAY_CAPACITIES = (6, 12, 24)
FIBERS_PER_TUBE = 12

# Codice colori europeo (IEC 60304 / DIN VDE 0888), uguale per fibre e tubetti.
COLORS = [
    ("rosso", "#e03131"),
    ("verde", "#2f9e44"),
    ("blu", "#1c7ed6"),
    ("giallo", "#fcc419"),
    ("bianco", "#ffffff"),
    ("grigio", "#868e96"),
    ("marrone", "#8b5a2b"),
    ("viola", "#7048e8"),
    ("turchese", "#22b8cf"),
    ("nero", "#212529"),
    ("arancione", "#fd7e14"),
    ("rosa", "#f783ac"),
]

End = tuple[int, int]  # (cable_id, fiber)


class SpliceError(ValueError):
    pass


def fiber_info(n: int) -> dict:
    tube = (n - 1) // FIBERS_PER_TUBE + 1
    color, hex_ = COLORS[(n - 1) % len(COLORS)]
    tube_color, tube_hex = COLORS[(tube - 1) % len(COLORS)]
    return {"fiber": n, "tube": tube, "color": color, "hex": hex_, "tube_color": tube_color, "tube_hex": tube_hex}


def fiber_label(code: str, n: int) -> str:
    f = fiber_info(n)
    return f"{code} T{f['tube']} {f['tube_color']} · F{n} {f['color']}"


def node_cables(db: Session, node: Node) -> list[Cable]:
    return list(
        db.scalars(
            select(Cable)
            .where(Cable.project_id == node.project_id, (Cable.start_node_id == node.id) | (Cable.end_node_id == node.id))
            .order_by(Cable.code)
        )
    )


def _link_chains(db: Session, node_id: int) -> list[list[LinkFiber]]:
    """Catene di fibre dei collegamenti che toccano il nodo."""
    link_ids = select(LinkFiber.link_id).where((LinkFiber.to_node_id == node_id) | (LinkFiber.from_node_id == node_id))
    chains: dict[int, list[LinkFiber]] = defaultdict(list)
    for lf in db.scalars(select(LinkFiber).where(LinkFiber.link_id.in_(link_ids)).order_by(LinkFiber.link_id, LinkFiber.seq)):
        chains[lf.link_id].append(lf)
    return list(chains.values())


def derived_splices(db: Session, node_id: int) -> tuple[list[tuple[End, End]], set[End]]:
    """Giunzioni imposte dai percorsi ottici nel nodo e fibre che vi terminano su splitter o porte OLT."""
    pairs, terminated = [], set()
    for chain in _link_chains(db, node_id):
        if chain[0].from_node_id == node_id:
            terminated.add((chain[0].cable_id, chain[0].fiber))
        if chain[-1].to_node_id == node_id:
            terminated.add((chain[-1].cable_id, chain[-1].fiber))
        for a, b in zip(chain, chain[1:], strict=False):
            if a.to_node_id == node_id and b.from_node_id == node_id:
                pairs.append(((a.cable_id, a.fiber), (b.cable_id, b.fiber)))
    return pairs, terminated


def _ends(s: Splice) -> tuple[End, End]:
    return (s.cable_a_id, s.fiber_a), (s.cable_b_id, s.fiber_b)


def _same(s: Splice, pair: tuple[End, End]) -> bool:
    return set(_ends(s)) == set(pair)


def trays(db: Session, node_id: int) -> list[SpliceTray]:
    return list(db.scalars(select(SpliceTray).where(SpliceTray.node_id == node_id).order_by(SpliceTray.number)))


def node_splices(db: Session, node_id: int) -> list[Splice]:
    return list(db.scalars(select(Splice).where(Splice.node_id == node_id).order_by(Splice.id)))


def free_slot(db: Session, node_id: int, tray: SpliceTray | None = None) -> tuple[int, int] | None:
    """Prima posizione libera (tray_id, posizione) nella cassetta data o in tutte, in ordine."""
    taken = defaultdict(set)
    for tray_id, pos in db.execute(select(Splice.tray_id, Splice.position).where(Splice.node_id == node_id, Splice.tray_id.is_not(None))):
        taken[tray_id].add(pos)
    for t in [tray] if tray else trays(db, node_id):
        for pos in range(1, t.capacity + 1):
            if pos not in taken[t.id]:
                return t.id, pos
    return None


def fill_trays(db: Session, node_id: int) -> None:
    """Mette nelle posizioni libere delle cassette le giunzioni ancora senza cassetta."""
    for s in db.scalars(select(Splice).where(Splice.node_id == node_id, Splice.tray_id.is_(None)).order_by(Splice.id)):
        slot = free_slot(db, node_id)
        if slot is None:
            break
        s.tray_id, s.position = slot
        db.flush()


def sync_node(db: Session, node_id: int) -> list[dict]:
    """Allinea le giunzioni automatiche ai percorsi ottici. Restituisce i conflitti con giunzioni manuali."""
    pairs, _ = derived_splices(db, node_id)
    existing = node_splices(db, node_id)
    for s in existing:
        if s.kind == "auto" and not any(_same(s, p) for p in pairs):
            db.delete(s)
    db.flush()
    existing = node_splices(db, node_id)
    busy = {end: s for s in existing for end in _ends(s)}
    conflicts = []
    for pair in pairs:
        if any(_same(s, pair) for s in existing):
            continue
        clash = next((busy[e] for e in pair if e in busy), None)
        if clash is not None:
            conflicts.append({"pair": pair, "splice_id": clash.id})
            continue
        s = Splice(node_id=node_id, cable_a_id=pair[0][0], fiber_a=pair[0][1], cable_b_id=pair[1][0], fiber_b=pair[1][1], kind="auto")
        db.add(s)
        db.flush()
        busy.update({e: s for e in pair})
    fill_trays(db, node_id)
    return conflicts


def check_manual(db: Session, node: Node, a: End, b: End) -> None:
    if a == b:
        raise SpliceError("Una fibra non si può giuntare con se stessa")
    cables = {c.id: c for c in node_cables(db, node)}
    for cable_id, fiber in (a, b):
        cable = cables.get(cable_id)
        if cable is None:
            raise SpliceError("Il cavo non arriva in questo nodo")
        if not 1 <= fiber <= cable.fiber_count:
            raise SpliceError(f"Il cavo {cable.code} ha {cable.fiber_count} fibre: la fibra {fiber} non esiste")
    _, terminated = derived_splices(db, node.id)
    busy = {end for s in node_splices(db, node.id) for end in _ends(s)}
    for end in (a, b):
        label = fiber_label(cables[end[0]].code, end[1])
        if end in busy:
            raise SpliceError(f"{label} è già giuntata in questo nodo")
        if end in terminated:
            raise SpliceError(f"{label} è collegata a uno splitter in questo nodo")
    # Una fibra di un percorso ottico non va giuntata altrove a mano (l'altro capo è già impegnato).
    for end in (a, b):
        if db.scalar(select(LinkFiber.link_id).where(LinkFiber.cable_id == end[0], LinkFiber.fiber == end[1]).limit(1)):
            raise SpliceError(f"{fiber_label(cables[end[0]].code, end[1])} è usata da un percorso ottico")


def fiber_status(db: Session, node: Node) -> dict[int, dict[int, str]]:
    """Stato di ogni fibra dei cavi del nodo: libera, giuntata, splitter (termina su splitter/OLT), percorso (usata altrove)."""
    _, terminated = derived_splices(db, node.id)
    spliced = {end for s in node_splices(db, node.id) for end in _ends(s)}
    out = {}
    for c in node_cables(db, node):
        linked = set(db.scalars(select(LinkFiber.fiber).where(LinkFiber.cable_id == c.id)))
        status = {}
        for n in range(1, c.fiber_count + 1):
            end = (c.id, n)
            status[n] = (
                "giuntata" if end in spliced else "splitter" if end in terminated else "percorso" if n in linked else "libera"
            )
        out[c.id] = status
    return out

