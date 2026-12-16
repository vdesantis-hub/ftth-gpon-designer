from datetime import datetime

from geoalchemy2 import Geometry
from sqlalchemy import BigInteger, ForeignKey, LargeBinary, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, deferred, mapped_column, relationship

from app.db import Base

SRID = 4326


# Ruoli, dal più al meno potente: i permessi di ciascuno sono in app/permissions.py.
ROLES = ("amministratore", "progettista", "tecnico", "consultazione")


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(16), default="consultazione", server_default="consultazione")
    active: Mapped[bool] = mapped_column(default=True, server_default="true")
    must_change_password: Mapped[bool] = mapped_column(default=False, server_default="false")
    password_changed_at: Mapped[datetime | None]
    failed_logins: Mapped[int] = mapped_column(default=0, server_default="0")
    locked_until: Mapped[datetime | None]
    last_login_at: Mapped[datetime | None]
    # Seconda verifica: segreto TOTP (app di autenticazione) e codici di recupero (hash SHA-256).
    totp_secret: Mapped[str | None] = mapped_column(String(64))
    totp_enabled: Mapped[bool] = mapped_column(default=False, server_default="false")
    totp_last_step: Mapped[int | None] = mapped_column(BigInteger)
    recovery_codes: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

    @property
    def is_admin(self) -> bool:
        return self.role == "amministratore"


class UserSession(Base):
    """Sessione di accesso: nel cookie c'è un token casuale, qui solo il suo hash."""

    __tablename__ = "user_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    last_seen_at: Mapped[datetime]
    expires_at: Mapped[datetime]
    ip: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(255))


class AuditEntry(Base):
    """Registro degli accessi e delle modifiche."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    user_email: Mapped[str | None] = mapped_column(String(255))
    ip: Mapped[str | None] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(64))
    detail: Mapped[str | None] = mapped_column(String(1000))


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    municipality: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(32), default="bozza")
    area = mapped_column(Geometry("MULTIPOLYGON", srid=SRID), nullable=True)
    rules: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())

    buildings: Mapped[list["Building"]] = relationship(
        back_populates="project", cascade="all, delete-orphan", passive_deletes=True
    )


class Building(Base):
    """Edificio o civico da servire. `location` è il punto usato per la rete,
    `footprint` l'eventuale sagoma importata."""

    __tablename__ = "buildings"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    address: Mapped[str | None] = mapped_column(String(255))
    house_number: Mapped[str | None] = mapped_column(String(32))
    units: Mapped[int] = mapped_column(default=1)
    kind: Mapped[str | None] = mapped_column(String(32))  # verticale / orizzontale
    location = mapped_column(Geometry("POINT", srid=SRID), nullable=False)
    footprint = mapped_column(Geometry("MULTIPOLYGON", srid=SRID), nullable=True)
    attributes: Mapped[dict] = mapped_column(JSONB, default=dict)
    pte_node_id: Mapped[int | None] = mapped_column(ForeignKey("nodes.id", ondelete="SET NULL"), index=True)
    drop_length_m: Mapped[float | None]

    project: Mapped[Project] = relationship(back_populates="buildings")


# Stato di nodi, tratte e cavi: progetto, in_costruzione, in_esercizio, guasto, dismesso (ElementStatus).
# Tipi di nodo (pop, armadio, muffola, pte, pozzetto, palo, ont) e di posa (scavo, minitrincea,
# aereo, esistente): i valori ammessi sono in app/schemas.py (NodeKind, LayingType).


class Node(Base):
    __tablename__ = "nodes"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    code: Mapped[str | None] = mapped_column(String(64))
    notes: Mapped[str | None] = mapped_column(String(1000))
    attributes: Mapped[dict] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(16), default="progetto", server_default="progetto")
    location = mapped_column(Geometry("POINT", srid=SRID), nullable=False)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Route(Base):
    """Tratta di infrastruttura (scavo, minitrincea, aereo, esistente) tra due punti."""

    __tablename__ = "routes"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    laying: Mapped[str] = mapped_column(String(16))
    depth_cm: Mapped[int | None]
    notes: Mapped[str | None] = mapped_column(String(1000))
    status: Mapped[str] = mapped_column(String(16), default="progetto", server_default="progetto")
    geom = mapped_column(Geometry("LINESTRING", srid=SRID), nullable=False)
    length_m: Mapped[float]
    start_node_id: Mapped[int | None] = mapped_column(ForeignKey("nodes.id", ondelete="SET NULL"), index=True)
    end_node_id: Mapped[int | None] = mapped_column(ForeignKey("nodes.id", ondelete="SET NULL"), index=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

    ducts: Mapped[list["Duct"]] = relationship(
        back_populates="route", cascade="all, delete-orphan", passive_deletes=True, order_by="Duct.id"
    )


class Duct(Base):
    """Tubo o minitubo posato in una tratta."""

    __tablename__ = "ducts"

    id: Mapped[int] = mapped_column(primary_key=True)
    route_id: Mapped[int] = mapped_column(ForeignKey("routes.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # tubo / minitubo
    diameter_mm: Mapped[int]
    color: Mapped[str | None] = mapped_column(String(32))
    quantity: Mapped[int] = mapped_column(default=1)

    route: Mapped[Route] = relationship(back_populates="ducts")


class Cable(Base):
    """Cavo ottico tra due nodi, posato lungo una sequenza di tratte."""

    __tablename__ = "cables"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    code: Mapped[str] = mapped_column(String(64))
    fiber_count: Mapped[int]
    cable_type: Mapped[str] = mapped_column(String(32), default="G.657A2")
    start_node_id: Mapped[int] = mapped_column(ForeignKey("nodes.id", ondelete="CASCADE"), index=True)
    end_node_id: Mapped[int] = mapped_column(ForeignKey("nodes.id", ondelete="CASCADE"), index=True)
    slack_m: Mapped[float] = mapped_column(default=0)  # scorta totale
    notes: Mapped[str | None] = mapped_column(String(1000))
    status: Mapped[str] = mapped_column(String(16), default="progetto", server_default="progetto")
    # Struttura a tubetti (loose tube): fibre in ogni tubetto e colore di ciascun tubetto.
    # tube_colors vuoto = colori TIA/EIA-598 in ordine; altrimenti un nome di colore per tubetto.
    fibers_per_tube: Mapped[int] = mapped_column(default=12, server_default="12")
    tube_colors: Mapped[list | None] = mapped_column(JSONB)

    segments: Mapped[list["CableRoute"]] = relationship(
        back_populates="cable", cascade="all, delete-orphan", passive_deletes=True, order_by="CableRoute.seq"
    )


class CableRoute(Base):
    """Tratta attraversata da un cavo, in ordine dal nodo di partenza."""

    __tablename__ = "cable_routes"

    cable_id: Mapped[int] = mapped_column(ForeignKey("cables.id", ondelete="CASCADE"), primary_key=True)
    seq: Mapped[int] = mapped_column(primary_key=True)
    route_id: Mapped[int] = mapped_column(ForeignKey("routes.id", ondelete="CASCADE"), index=True)

    cable: Mapped[Cable] = relationship(back_populates="segments")


class Splitter(Base):
    __tablename__ = "splitters"

    id: Mapped[int] = mapped_column(primary_key=True)
    node_id: Mapped[int] = mapped_column(ForeignKey("nodes.id", ondelete="CASCADE"), index=True)
    ratio: Mapped[int]  # numero di uscite: 2, 4, 8, 16, 32, 64
    level: Mapped[int]  # 1 = primo livello (alimentato dall'OLT), 2 = secondo livello
    loss_db: Mapped[float]


class Link(Base):
    """Collegamento ottico che alimenta l'ingresso di uno splitter.

    La sorgente è una porta PON dell'OLT in un POP (source_node_id + olt_port)
    oppure l'uscita di uno splitter (source_splitter_id + source_output)."""

    __tablename__ = "links"
    __table_args__ = (
        UniqueConstraint("source_node_id", "olt_port", name="uq_links_olt_port"),
        UniqueConstraint("source_splitter_id", "source_output", name="uq_links_splitter_output"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    target_splitter_id: Mapped[int] = mapped_column(
        ForeignKey("splitters.id", ondelete="CASCADE"), unique=True, index=True
    )
    source_node_id: Mapped[int | None] = mapped_column(ForeignKey("nodes.id", ondelete="CASCADE"))
    olt_port: Mapped[int | None]
    source_splitter_id: Mapped[int | None] = mapped_column(ForeignKey("splitters.id", ondelete="CASCADE"), index=True)
    source_output: Mapped[int | None]

    fibers: Mapped[list["LinkFiber"]] = relationship(
        back_populates="link", cascade="all, delete-orphan", passive_deletes=True, order_by="LinkFiber.seq"
    )


class LinkFiber(Base):
    """Fibra di un cavo usata da un collegamento; i cambi di cavo sono giunzioni."""

    __tablename__ = "link_fibers"
    __table_args__ = (UniqueConstraint("cable_id", "fiber", name="uq_link_fibers_cable_fiber"),)

    link_id: Mapped[int] = mapped_column(ForeignKey("links.id", ondelete="CASCADE"), primary_key=True)
    seq: Mapped[int] = mapped_column(primary_key=True)
    cable_id: Mapped[int] = mapped_column(ForeignKey("cables.id", ondelete="CASCADE"), index=True)
    fiber: Mapped[int]
    from_node_id: Mapped[int] = mapped_column(ForeignKey("nodes.id", ondelete="CASCADE"))
    to_node_id: Mapped[int] = mapped_column(ForeignKey("nodes.id", ondelete="CASCADE"))

    link: Mapped[Link] = relationship(back_populates="fibers")


class Closure(Base):
    """Muffola messa dentro un nodo che non lo è già (pozzetto, palo, armadio...): contiene cartelle di giunzione."""

    __tablename__ = "closures"

    id: Mapped[int] = mapped_column(primary_key=True)
    node_id: Mapped[int] = mapped_column(ForeignKey("nodes.id", ondelete="CASCADE"), index=True)
    number: Mapped[int]  # numerazione nel nodo: 1, 2, 3...
    name: Mapped[str | None] = mapped_column(String(64))
    model: Mapped[str | None] = mapped_column(String(64))  # marca/modello, facoltativo
    max_trays: Mapped[int | None]  # cartelle che può contenere, facoltativo
    notes: Mapped[str | None] = mapped_column(String(500))


class SpliceTray(Base):
    """Cartella di giunzione in un nodo (muffola, armadio, PTE, POP), eventualmente dentro una muffola del nodo."""

    __tablename__ = "splice_trays"

    id: Mapped[int] = mapped_column(primary_key=True)
    node_id: Mapped[int] = mapped_column(ForeignKey("nodes.id", ondelete="CASCADE"), index=True)
    closure_id: Mapped[int | None] = mapped_column(ForeignKey("closures.id", ondelete="CASCADE"), index=True)
    number: Mapped[int]  # numerazione nella muffola (o nel nodo, se senza muffola): 1, 2, 3...
    capacity: Mapped[int]  # 6, 12 o 24 giunti


class Splice(Base):
    """Giunzione tra due fibre in un nodo. kind: "auto" (dai percorsi ottici) o "manuale"."""

    __tablename__ = "splices"
    __table_args__ = (UniqueConstraint("tray_id", "position", name="uq_splices_tray_position"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    node_id: Mapped[int] = mapped_column(ForeignKey("nodes.id", ondelete="CASCADE"), index=True)
    tray_id: Mapped[int | None] = mapped_column(ForeignKey("splice_trays.id", ondelete="SET NULL"), index=True)
    position: Mapped[int | None]
    cable_a_id: Mapped[int] = mapped_column(ForeignKey("cables.id", ondelete="CASCADE"), index=True)
    fiber_a: Mapped[int]
    cable_b_id: Mapped[int] = mapped_column(ForeignKey("cables.id", ondelete="CASCADE"), index=True)
    fiber_b: Mapped[int]
    kind: Mapped[str] = mapped_column(String(16), default="manuale")
    notes: Mapped[str | None] = mapped_column(String(500))


class Odf(Base):
    """ODF (permutatore ottico) in un nodo: pannello di porte su cui si attestano le fibre dei cavi in arrivo."""

    __tablename__ = "odfs"

    id: Mapped[int] = mapped_column(primary_key=True)
    node_id: Mapped[int] = mapped_column(ForeignKey("nodes.id", ondelete="CASCADE"), index=True)
    number: Mapped[int]  # numerazione nel nodo: 1, 2, 3...
    capacity: Mapped[int]  # 12, 24, 48, 96 o 144 porte
    name: Mapped[str | None] = mapped_column(String(64))


class OdfPort(Base):
    """Porta occupata di un ODF: la fibra del cavo che vi è attestata."""

    __tablename__ = "odf_ports"
    __table_args__ = (UniqueConstraint("odf_id", "port", name="uq_odf_ports_odf_port"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    odf_id: Mapped[int] = mapped_column(ForeignKey("odfs.id", ondelete="CASCADE"), index=True)
    port: Mapped[int]
    cable_id: Mapped[int] = mapped_column(ForeignKey("cables.id", ondelete="CASCADE"), index=True)
    fiber: Mapped[int]
    notes: Mapped[str | None] = mapped_column(String(500))


class OdfFront(Base):
    """Lato fronte di una porta ODF quando non è una bretella verso un'altra porta ODF (quella è in odf_patches):
    kind "pon" = porta PON dell'OLT del nodo (olt_port), "splitter" = porta di uno splitter del nodo
    (splitter_port 0 = ingresso, 1..n = uscite). Le note della porta stanno qui (kind None = solo note)."""

    __tablename__ = "odf_fronts"
    __table_args__ = (
        UniqueConstraint("odf_id", "port", name="uq_odf_fronts_odf_port"),
        UniqueConstraint("splitter_id", "splitter_port", name="uq_odf_fronts_splitter_port"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    odf_id: Mapped[int] = mapped_column(ForeignKey("odfs.id", ondelete="CASCADE"), index=True)
    port: Mapped[int]
    kind: Mapped[str | None] = mapped_column(String(16))
    olt_port: Mapped[int | None]
    splitter_id: Mapped[int | None] = mapped_column(ForeignKey("splitters.id", ondelete="CASCADE"), index=True)
    splitter_port: Mapped[int | None]
    notes: Mapped[str | None] = mapped_column(String(500))


class OdfPatch(Base):
    """Bretella ottica tra due porte di ODF dello stesso nodo (anche dello stesso ODF)."""

    __tablename__ = "odf_patches"
    __table_args__ = (
        UniqueConstraint("odf_a_id", "port_a", name="uq_odf_patches_a"),
        UniqueConstraint("odf_b_id", "port_b", name="uq_odf_patches_b"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    node_id: Mapped[int] = mapped_column(ForeignKey("nodes.id", ondelete="CASCADE"), index=True)
    odf_a_id: Mapped[int] = mapped_column(ForeignKey("odfs.id", ondelete="CASCADE"), index=True)
    port_a: Mapped[int]
    odf_b_id: Mapped[int] = mapped_column(ForeignKey("odfs.id", ondelete="CASCADE"), index=True)
    port_b: Mapped[int]
    notes: Mapped[str | None] = mapped_column(String(500))


class ReferenceLayer(Base):
    """Strato di sola consultazione scaricato da un servizio WFS (GeoJSON in EPSG:4326)."""

    __tablename__ = "reference_layers"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    source: Mapped[str] = mapped_column(String(255))
    typename: Mapped[str] = mapped_column(String(255))
    color: Mapped[str] = mapped_column(String(16), default="#e8590c")
    visible: Mapped[bool] = mapped_column(default=True)
    feature_count: Mapped[int] = mapped_column(default=0)
    data: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


# --- storico delle modifiche ----------------------------------------------

# Tabelle della rete registrate nello storico (con le colonne della chiave primaria). Un trigger del database scrive
# in change_log ogni riga inserita, modificata o cancellata, anche dalle cancellazioni a cascata.
TRACKED_TABLES: dict[str, tuple[str, ...]] = {
    "nodes": ("id",),
    "routes": ("id",),
    "ducts": ("id",),
    "cables": ("id",),
    "cable_routes": ("cable_id", "seq"),
    "splitters": ("id",),
    "links": ("id",),
    "link_fibers": ("link_id", "seq"),
    "buildings": ("id",),
    "closures": ("id",),
    "splice_trays": ("id",),
    "splices": ("id",),
    "odfs": ("id",),
    "odf_ports": ("id",),
    "odf_patches": ("id",),
    "odf_fronts": ("id",),
}


class ChangeLog(Base):
    """Una riga cambiata da una richiesta (valori prima e dopo)."""

    __tablename__ = "change_log"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    request_id: Mapped[str] = mapped_column(String(64), index=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    table_name: Mapped[str] = mapped_column(String(32))
    pk: Mapped[dict] = mapped_column(JSONB)
    op: Mapped[str] = mapped_column(String(8))  # INSERT / UPDATE / DELETE
    old_row: Mapped[dict | None] = mapped_column(JSONB)
    new_row: Mapped[dict | None] = mapped_column(JSONB)


class ChangeSet(Base):
    """Una modifica dell'utente (una richiesta), con il riepilogo delle righe cambiate."""

    __tablename__ = "change_sets"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    request_id: Mapped[str] = mapped_column(String(64), unique=True)
    at: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    user_email: Mapped[str | None] = mapped_column(String(255))
    method: Mapped[str] = mapped_column(String(8))
    path: Mapped[str] = mapped_column(String(255))
    kind: Mapped[str] = mapped_column(String(16), default="modifica")  # modifica / annulla / ripristina
    target_id: Mapped[int | None] = mapped_column(ForeignKey("change_sets.id", ondelete="SET NULL"))
    undone: Mapped[bool] = mapped_column(default=False)
    summary: Mapped[dict] = mapped_column(JSONB, default=dict)


class Incident(Base):
    """Guasto o intervento su un elemento della rete (nodo, tratta o cavo), con i clienti coinvolti."""

    __tablename__ = "incidents"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16), default="guasto")  # guasto / intervento
    status: Mapped[str] = mapped_column(String(16), default="aperto")  # aperto / in_corso / chiuso
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(String(4000))
    resolution: Mapped[str | None] = mapped_column(String(4000))
    node_id: Mapped[int | None] = mapped_column(ForeignKey("nodes.id", ondelete="SET NULL"), index=True)
    route_id: Mapped[int | None] = mapped_column(ForeignKey("routes.id", ondelete="SET NULL"), index=True)
    cable_id: Mapped[int | None] = mapped_column(ForeignKey("cables.id", ondelete="SET NULL"), index=True)
    fiber: Mapped[int | None]
    # Punto del guasto, se noto (per esempio dalla misura OTDR).
    location = mapped_column(Geometry("POINT", srid=SRID), nullable=True)
    # Clienti coinvolti all'apertura: edifici e unità immobiliari.
    affected_buildings: Mapped[int] = mapped_column(default=0)
    affected_units: Mapped[int] = mapped_column(default=0)
    opened_at: Mapped[datetime] = mapped_column(server_default=func.now())
    opened_by: Mapped[str | None] = mapped_column(String(255))
    closed_at: Mapped[datetime | None]
    closed_by: Mapped[str | None] = mapped_column(String(255))


class Attachment(Base):
    """Foto o documento allegato a un nodo, una cartella di giunzione, una tratta, un cavo o un guasto.

    Il file è nel database, così entra nel backup. L'elemento è indicato da tipo e id senza chiave esterna: se
    l'elemento viene cancellato e poi ripristinato con Annulla (stesso id), l'allegato ricompare."""

    __tablename__ = "attachments"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    target_type: Mapped[str] = mapped_column(String(16))  # node / tray / route / cable / incident
    target_id: Mapped[int]
    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(100))
    size: Mapped[int]
    caption: Mapped[str | None] = mapped_column(String(500))
    data: Mapped[bytes] = deferred(mapped_column(LargeBinary))
    thumbnail: Mapped[bytes | None] = deferred(mapped_column(LargeBinary))
    uploaded_at: Mapped[datetime] = mapped_column(server_default=func.now())
    uploaded_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    uploaded_by: Mapped[str | None] = mapped_column(String(255))
