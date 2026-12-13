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
