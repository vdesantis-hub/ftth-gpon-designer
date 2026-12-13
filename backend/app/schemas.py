from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

NodeKind = Literal["pop", "armadio", "muffola", "pte", "pozzetto", "palo"]
LayingType = Literal["scavo", "minitrincea", "aereo", "esistente"]


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserCreate(BaseModel):
    email: EmailStr
    name: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=8)
    is_admin: bool = False


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    name: str
    is_admin: bool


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


class NodeUpdate(BaseModel):
    coordinates: Coordinate | None = None
    code: str | None = Field(default=None, max_length=64)
    notes: str | None = Field(default=None, max_length=1000)
    attributes: dict[str, Any] | None = None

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

    @field_validator("coordinates")
    @classmethod
    def _coords(cls, v: list[Coordinate]) -> list[Coordinate]:
        for c in v:
            _check_coordinate(c)
        return v


class RouteUpdate(BaseModel):
    laying: LayingType | None = None
    depth_cm: int | None = Field(default=None, ge=0, le=1000)
    notes: str | None = Field(default=None, max_length=1000)
    ducts: list[DuctIn] | None = None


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


FIBER_COUNTS = (2, 4, 6, 8, 12, 24, 36, 48, 72, 96, 144, 192, 288)


class CableCreate(BaseModel):
    start_node_id: int
    end_node_id: int
    fiber_count: int = Field(gt=0, le=1728)
    cable_type: str = Field(default="G.657A2", max_length=32)
    slack_m: float = Field(default=0, ge=0, le=10000)
    code: str | None = Field(default=None, max_length=64)


class CableUpdate(BaseModel):
    code: str | None = Field(default=None, min_length=1, max_length=64)
    fiber_count: int | None = Field(default=None, gt=0, le=1728)
    cable_type: str | None = Field(default=None, max_length=32)
    slack_m: float | None = Field(default=None, ge=0, le=10000)
    notes: str | None = Field(default=None, max_length=1000)


SplitterRatio = Literal[2, 4, 8, 16, 32, 64]


class SplitterCreate(BaseModel):
    ratio: SplitterRatio = 8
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
