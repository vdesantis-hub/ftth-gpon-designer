from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

NodeKind = Literal["pop", "armadio", "muffola", "pte", "pozzetto", "palo", "ont"]
LayingType = Literal["scavo", "minitrincea", "aereo", "esistente"]


Role = Literal["amministratore", "progettista", "tecnico", "consultazione"]


class LoginIn(BaseModel):
    email: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=1, max_length=256)


class LoginVerifyIn(BaseModel):
    pending: str = Field(min_length=1, max_length=2000)
    code: str = Field(min_length=6, max_length=20)


class PasswordChangeIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)


class RecoveryCodesIn(BaseModel):
    password: str = Field(min_length=1, max_length=256)


class UserCreate(BaseModel):
    email: EmailStr
    name: str = Field(min_length=1, max_length=255)
    role: Role = "consultazione"


class UserUpdate(BaseModel):
    email: EmailStr | None = None
    name: str | None = Field(default=None, min_length=1, max_length=255)
    role: Role | None = None
    active: bool | None = None


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    municipality: str | None = None


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    municipality: str | None = None
    status: str | None = None


class ProjectOut(BaseModel):
    id: int
    name: str
    municipality: str | None
    status: str
    created_at: datetime
    updated_at: datetime
    building_count: int = 0
    unit_count: int = 0
    bbox: list[float] | None = None  # [minx, miny, maxx, maxy] degli edifici


class ImportResult(BaseModel):
    imported: int
    skipped: int
    source_crs: str | None
    fields: list[str]
    warnings: list[str] = []


class FeatureCollection(BaseModel):
    type: str = "FeatureCollection"
    features: list[dict[str, Any]]


Coordinate = tuple[float, float]  # [lon, lat] in WGS84


def _check_coordinate(c: Coordinate) -> Coordinate:
    lon, lat = c
    if not (-180 <= lon <= 180 and -90 <= lat <= 90):
        raise ValueError("Coordinate fuori dai limiti (lon -180..180, lat -90..90)")
    return c


class DuctIn(BaseModel):
    kind: Literal["tubo", "minitubo"]
    diameter_mm: int = Field(gt=0, le=500)
    color: str | None = Field(default=None, max_length=32)
    quantity: int = Field(default=1, ge=1, le=100)


class DuctOut(DuctIn):
    model_config = ConfigDict(from_attributes=True)

    id: int


class NodeCreate(BaseModel):
    kind: NodeKind
    coordinates: Coordinate
    code: str | None = Field(default=None, max_length=64)
    notes: str | None = Field(default=None, max_length=1000)
    attributes: dict[str, Any] = {}

    _coords = field_validator("coordinates")(_check_coordinate)


ElementStatus = Literal["progetto", "in_costruzione", "in_esercizio", "guasto", "dismesso"]


class NodeUpdate(BaseModel):
    coordinates: Coordinate | None = None
    code: str | None = Field(default=None, max_length=64)
    notes: str | None = Field(default=None, max_length=1000)
    attributes: dict[str, Any] | None = None
    status: ElementStatus | None = None

    @field_validator("coordinates")
    @classmethod
    def _coords(cls, v: Coordinate | None) -> Coordinate | None:
        return None if v is None else _check_coordinate(v)


class RouteCreate(BaseModel):
    laying: LayingType
    coordinates: list[Coordinate] = Field(min_length=2)
    depth_cm: int | None = Field(default=None, ge=0, le=1000)
    notes: str | None = Field(default=None, max_length=1000)
    ducts: list[DuctIn] = []
    # Traccia la linea lungo le strade passando per i punti cliccati.
    follow_roads: bool = False
    # Distanza dall'asse della strada in metri: positiva a destra, negativa a sinistra del verso di disegno.
    road_offset_m: float = Field(default=0, ge=-30, le=30)

    @field_validator("coordinates")
    @classmethod
    def _coords(cls, v: list[Coordinate]) -> list[Coordinate]:
        for c in v:
            _check_coordinate(c)
        return v


class SplitEveryIn(BaseModel):
    """Nodi (di solito pozzetti) ogni interval_m metri lungo la tratta, che viene divisa su di essi."""

    interval_m: float = Field(default=30, ge=5, le=2000)
    kind: NodeKind = "pozzetto"


class FollowRoadsIn(BaseModel):
    road_offset_m: float = Field(default=3, ge=-30, le=30)


class RouteUpdate(BaseModel):
    laying: LayingType | None = None
    depth_cm: int | None = Field(default=None, ge=0, le=1000)
    notes: str | None = Field(default=None, max_length=1000)
    ducts: list[DuctIn] | None = None
    status: ElementStatus | None = None
    # Nuovo tracciato: gli estremi agganciati a un nodo restano sul nodo.
    coordinates: list[Coordinate] | None = Field(default=None, min_length=2)

    @field_validator("coordinates")
    @classmethod
    def _coords(cls, v: list[Coordinate] | None) -> list[Coordinate] | None:
        for c in v or []:
            _check_coordinate(c)
        return v


class NetworkOut(BaseModel):
    nodes: FeatureCollection
    routes: FeatureCollection


class LayingSummary(BaseModel):
    laying: str
    routes: int
    length_m: float


class DuctSummary(BaseModel):
    kind: str
    diameter_mm: int
    length_m: float  # metri di tubo, già moltiplicati per la quantità


class NetworkSummary(BaseModel):
    nodes: dict[str, int]
    routes: list[LayingSummary]
    ducts: list[DuctSummary]
    total_route_length_m: float


FibersPerTube = Literal[1, 2, 4, 6, 8, 12, 24]

FIBER_COUNTS = (2, 4, 6, 8, 12, 24, 36, 48, 72, 96, 144, 192, 288)


class CableCreate(BaseModel):
    start_node_id: int
    end_node_id: int
    fiber_count: int = Field(gt=0, le=1728)
    cable_type: str = Field(default="G.657A2", max_length=32)
    slack_m: float = Field(default=0, ge=0, le=10000)
    code: str | None = Field(default=None, max_length=64)
    fibers_per_tube: FibersPerTube = 12


class CableUpdate(BaseModel):
    code: str | None = Field(default=None, min_length=1, max_length=64)
    fiber_count: int | None = Field(default=None, gt=0, le=1728)
    cable_type: str | None = Field(default=None, max_length=32)
    slack_m: float | None = Field(default=None, ge=0, le=10000)
    notes: str | None = Field(default=None, max_length=1000)
    status: ElementStatus | None = None
    fibers_per_tube: FibersPerTube | None = None
    # Nome di colore TIA/EIA-598 per ogni tubetto, in ordine; lista vuota o null = colori standard.
    tube_colors: list[str] | None = Field(default=None, max_length=288)


SplitterRatio = Literal[2, 4, 8, 16, 32, 64]


class SplitterCreate(BaseModel):
    ratio: SplitterRatio | None = None  # se omesso: dalle regole del progetto per il livello
    level: Literal[1, 2] | None = None  # se omesso: 1 negli armadi e nei POP, 2 altrove
    loss_db: float | None = Field(default=None, ge=0, le=40)


class OltSource(BaseModel):
    node_id: int
    port: int = Field(ge=1)


class SplitterSource(BaseModel):
    splitter_id: int
    output: int = Field(ge=1)


class SplitterInput(BaseModel):
    olt: OltSource | None = None
    splitter: SplitterSource | None = None


class SplitterOut(BaseModel):
    id: int
    node_id: int
    node_code: str | None
    ratio: int
    level: int
    loss_db: float
    source: dict[str, Any] | None  # {"olt": {...}} | {"splitter": {...}}
    used_outputs: list[int]
    fibers: list[dict[str, Any]]


class AssignBuildingsIn(BaseModel):
    max_distance_m: float = Field(default=200, gt=0, le=5000)
    replace: bool = False


class AssignBuildingsOut(BaseModel):
    assigned: int
    unassigned: int
    warnings: list[str]


class DesignRules(BaseModel):
    """Regole di progettazione del progetto. I valori mancanti prendono il predefinito."""

    olt_class: str = Field(default="C++", max_length=16)
    budget_db: float = Field(default=35.0, gt=0, le=60)
    fiber_db_per_km: float = Field(default=0.35, ge=0, le=5)
    splice_db: float = Field(default=0.1, ge=0, le=2)
    connector_db: float = Field(default=0.5, ge=0, le=2)
    fixed_connectors: int = Field(default=2, ge=0, le=20)  # ODF in centrale + ONT
    connectors_per_splitter: int = Field(default=2, ge=0, le=4)  # ingresso + uscita
    margin_db: float = Field(default=3.0, ge=0, le=20)
    max_ratio_per_pon: int = Field(default=64, ge=2, le=256)
    max_drop_m: float = Field(default=200, gt=0, le=5000)
    # Un edificio usa il cavo drop verso un ONT entro questa distanza, al posto della distanza in linea d'aria.
    ont_radius_m: float = Field(default=50, ge=1, le=500)
    level1_ratio: SplitterRatio = 8
    level2_ratio: SplitterRatio = 8
    cable_fill_warning: float = Field(default=0.9, gt=0, le=1)


# --- cartelle e giunzioni ---------------------------------------------------

TrayCapacity = Literal[6, 12, 24]


class TrayIn(BaseModel):
    capacity: TrayCapacity = 12
    # Muffola del nodo in cui mettere la cartella. Omessa: nell'ultima muffola con posto, se il nodo ne ha.
    closure_id: int | None = None


class TrayUpdate(BaseModel):
    capacity: TrayCapacity | None = None
    # Sposta la cartella in un'altra muffola del nodo (null = fuori dalle muffole).
    closure_id: int | None = None


class ClosureIn(BaseModel):
    """Muffola da mettere in un nodo, con le cartelle iniziali."""

    name: str | None = Field(default=None, max_length=64)
    model: str | None = Field(default=None, max_length=64)
    max_trays: int | None = Field(default=None, ge=1, le=100)
    notes: str | None = Field(default=None, max_length=500)
    trays: int = Field(default=0, ge=0, le=100)
    tray_capacity: TrayCapacity = 12


class ClosureUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=64)
    model: str | None = Field(default=None, max_length=64)
    max_trays: int | None = Field(default=None, ge=1, le=100)
    notes: str | None = Field(default=None, max_length=500)


class FiberEnd(BaseModel):
    cable_id: int
    fiber: int = Field(ge=1)


class SpliceCreate(BaseModel):
    a: FiberEnd
    b: FiberEnd
    tray_id: int | None = None
    position: int | None = Field(default=None, ge=1)
    notes: str | None = Field(default=None, max_length=500)


class SpliceUpdate(BaseModel):
    """Sposta la giunzione: tray_id nullo la toglie dalla cartella; posizione omessa = prima libera."""

    tray_id: int | None = None
    position: int | None = Field(default=None, ge=1)
    notes: str | None = Field(default=None, max_length=500)


# --- ODF ----------------------------------------------------------------------

OdfCapacity = Literal[12, 24, 48, 96, 144]


class OdfIn(BaseModel):
    capacity: OdfCapacity = 48
    name: str | None = Field(default=None, max_length=64)


class OdfUpdate(BaseModel):
    capacity: OdfCapacity | None = None
    name: str | None = Field(default=None, max_length=64)


class OdfPortIn(BaseModel):
    """Attesta una fibra su una porta. Porta omessa = prima libera."""

    cable_id: int
    fiber: int = Field(ge=1)
    port: int | None = Field(default=None, ge=1)
    notes: str | None = Field(default=None, max_length=500)


class OdfConnectIn(BaseModel):
    """Attesta in ordine le fibre libere di un cavo sulle porte libere dell'ODF."""

    cable_id: int
    from_fiber: int = Field(default=1, ge=1)
    count: int | None = Field(default=None, ge=1, le=144)
    start_port: int = Field(default=1, ge=1)


class OdfPortRef(BaseModel):
    odf_id: int
    port: int = Field(ge=1)


class OdfPatchIn(BaseModel):
    """Bretella tra due porte di ODF dello stesso nodo."""

    a: OdfPortRef
    b: OdfPortRef
    notes: str | None = Field(default=None, max_length=500)


class OdfFiberRef(BaseModel):
    cable_id: int
    fiber: int = Field(ge=1)


class OdfFrontIn(BaseModel):
    """Cosa è collegato al fronte della porta: niente, una porta PON dell'OLT del nodo, la porta di un altro ODF
    del nodo (bretella) o una porta di splitter del nodo (splitter_port 0 = ingresso, 1..n = uscite)."""

    kind: Literal["nessuno", "pon", "odf", "splitter"] = "nessuno"
    olt_port: int | None = Field(default=None, ge=1, le=1024)
    odf_id: int | None = None
    port: int | None = Field(default=None, ge=1)
    splitter_id: int | None = None
    splitter_port: int | None = Field(default=None, ge=0)


class OdfPortSave(BaseModel):
    """Salva in una volta una porta ODF: retro (fibra del cavo o niente), fronte e note."""

    back: OdfFiberRef | None = None
    front: OdfFrontIn = OdfFrontIn()
    notes: str | None = Field(default=None, max_length=500)


# --- documentazione di un'area ------------------------------------------------

DocSection = Literal["tavola", "distinta", "edifici", "giunzioni", "controlli"]


class DocHeader(BaseModel):
    azienda: str | None = Field(default=None, max_length=120)
    titolo: str | None = Field(default=None, max_length=200)
    sottotitolo: str | None = Field(default=None, max_length=200)
    redatto_da: str | None = Field(default=None, max_length=120)
    revisione: str | None = Field(default=None, max_length=40)
    note: str | None = Field(default=None, max_length=500)
    logo: str | None = Field(default=None, max_length=2_000_000, description="Immagine PNG o JPEG come data URL o base64")


class AreaPolygon(BaseModel):
    type: Literal["Polygon"] = "Polygon"
    coordinates: list[list[Coordinate]] = Field(min_length=1)


class DocRequest(BaseModel):
    area: AreaPolygon | None = None
    header: DocHeader = DocHeader()
    sections: list[DocSection] = ["tavola", "distinta", "edifici", "giunzioni", "controlli"]
    sfondo: Literal["mappa", "google", "google_ibrido", "esri", "esri_ibrido", "ortofoto", "nessuno"] = "mappa"
    formato: Literal["pdf", "zip"] = "pdf"


class WfsDownload(BaseModel):
    server_id: int
    typename: str = Field(min_length=1, max_length=255)
    title: str | None = Field(default=None, max_length=255)
    # Riquadro in WGS84: ovest, sud, est, nord.
    bbox: tuple[float, float, float, float]
    target: Literal["riferimento", "edifici"] = "riferimento"
    default_units: int = Field(default=1, ge=0)
    replace: bool = False

    @model_validator(mode="after")
    def _check_bbox(self):
        w, s, e, n = self.bbox
        if not (-180 <= w < e <= 180 and -90 <= s < n <= 90):
            raise ValueError("Riquadro non valido")
        if (e - w) * (n - s) > 0.05:
            raise ValueError("Area troppo grande: avvicina la mappa (al massimo circa 20 × 20 km).")
        return self


class ReferenceLayerUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    color: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    visible: bool | None = None


# --- cancellazione in un'area ---------------------------------------------------

AreaDeleteType = Literal["nodi", "tratte", "cavi", "edifici"]


class AreaDeleteIn(BaseModel):
    """Cancella ciò che sta tutto dentro l'area. confirm=false restituisce solo il riepilogo."""

    area: AreaPolygon
    types: list[AreaDeleteType] = Field(min_length=1)
    confirm: bool = False


AreaStatusType = Literal["nodi", "tratte", "cavi"]


class AreaStatusIn(BaseModel):
    """Stato da dare a nodi, tratte e cavi interamente dentro un'area."""

    area: AreaPolygon
    status: ElementStatus
    types: list[AreaStatusType] = Field(min_length=1)
    confirm: bool = False


# --- guasti e interventi -----------------------------------------------------

IncidentKind = Literal["guasto", "intervento"]
IncidentStatus = Literal["aperto", "in_corso", "chiuso"]


class IncidentTarget(BaseModel):
    """Elemento coinvolto: uno tra nodo, tratta e cavo (con la fibra, facoltativa)."""

    node_id: int | None = None
    route_id: int | None = None
    cable_id: int | None = None
    fiber: int | None = Field(default=None, ge=1, le=1728)

    @model_validator(mode="after")
    def _one(self):
        if sum(x is not None for x in (self.node_id, self.route_id, self.cable_id)) != 1:
            raise ValueError("Indica un solo elemento: nodo, tratta o cavo")
        if self.fiber is not None and self.cable_id is None:
            raise ValueError("La fibra si indica solo per un cavo")
        return self


class IncidentCreate(IncidentTarget):
    kind: IncidentKind = "guasto"
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    coordinates: Coordinate | None = None
    # Mette l'elemento nello stato "guasto".
    mark_faulty: bool = True


class IncidentUpdate(BaseModel):
    status: IncidentStatus | None = None
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    resolution: str | None = Field(default=None, max_length=4000)
    # Alla chiusura rimette l'elemento "in esercizio".
    restore_service: bool = True


class OtdrIn(BaseModel):
    """Misura OTDR: dal nodo dove è collegato lo strumento, lungo un cavo o verso un edificio."""

    distance_m: float = Field(gt=0, le=200000)
    excess_pct: float = Field(default=0, ge=0, le=10)
    cable_id: int | None = None
    from_node_id: int | None = None
    building_id: int | None = None

    @model_validator(mode="after")
    def _mode(self):
        if (self.cable_id is None) == (self.building_id is None):
            raise ValueError("Indica un cavo oppure un edificio")
        if self.cable_id is not None and self.from_node_id is None:
            raise ValueError("Indica da quale estremo del cavo misuri")
        return self
