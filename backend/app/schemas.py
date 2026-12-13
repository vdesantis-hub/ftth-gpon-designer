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
