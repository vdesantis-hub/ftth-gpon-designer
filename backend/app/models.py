from datetime import datetime

from geoalchemy2 import Geometry
from sqlalchemy import ForeignKey, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base

SRID = 4326


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255))
    password_hash: Mapped[str] = mapped_column(String(255))
    is_admin: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    municipality: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(32), default="bozza")
    area = mapped_column(Geometry("MULTIPOLYGON", srid=SRID), nullable=True)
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

    project: Mapped[Project] = relationship(back_populates="buildings")


# Tipi di nodo (pop, armadio, muffola, pte, pozzetto, palo) e di posa (scavo, minitrincea,
# aereo, esistente): i valori ammessi sono in app/schemas.py (NodeKind, LayingType).


class Node(Base):
    __tablename__ = "nodes"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    code: Mapped[str | None] = mapped_column(String(64))
    notes: Mapped[str | None] = mapped_column(String(1000))
    attributes: Mapped[dict] = mapped_column(JSONB, default=dict)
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
