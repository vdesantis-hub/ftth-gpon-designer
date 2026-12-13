from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field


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
