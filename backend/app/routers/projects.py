from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Building, Project, User
from app.schemas import ProjectCreate, ProjectOut, ProjectUpdate
from app.security import get_current_user

router = APIRouter(prefix="/api/projects", tags=["projects"])

PROJECT_STATUSES = {"bozza", "in progettazione", "completato", "archiviato"}


def _stats_query() -> Select:
    extent = func.ST_Extent(Building.location)
    return (
        select(
            Project,
            func.count(Building.id),
            func.coalesce(func.sum(Building.units), 0),
            func.ST_XMin(extent),
            func.ST_YMin(extent),
            func.ST_XMax(extent),
            func.ST_YMax(extent),
        )
        .outerjoin(Building, Building.project_id == Project.id)
        .group_by(Project.id)
    )


def _to_out(row) -> ProjectOut:
    project, count, units, minx, miny, maxx, maxy = row
    bbox = [minx, miny, maxx, maxy] if minx is not None else None
    return ProjectOut(
        id=project.id,
        name=project.name,
        municipality=project.municipality,
        status=project.status,
        created_at=project.created_at,
        updated_at=project.updated_at,
        building_count=count,
        unit_count=int(units),
        bbox=bbox,
    )


def get_project_or_404(project_id: int, db: Session) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Progetto non trovato")
    return project


def _load(project_id: int, db: Session) -> ProjectOut:
    row = db.execute(_stats_query().where(Project.id == project_id)).one_or_none()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Progetto non trovato")
    return _to_out(row)


@router.get("", response_model=list[ProjectOut])
def list_projects(_: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[ProjectOut]:
    rows = db.execute(_stats_query().order_by(Project.updated_at.desc())).all()
    return [_to_out(r) for r in rows]


@router.post("", response_model=ProjectOut, status_code=status.HTTP_201_CREATED)
def create_project(data: ProjectCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> ProjectOut:
    project = Project(name=data.name, municipality=data.municipality, created_by_id=user.id)
    db.add(project)
    db.commit()
    return _load(project.id, db)


@router.get("/{project_id}", response_model=ProjectOut)
def get_project(project_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> ProjectOut:
    return _load(project_id, db)


@router.patch("/{project_id}", response_model=ProjectOut)
def update_project(
    project_id: int, data: ProjectUpdate, _: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> ProjectOut:
    project = get_project_or_404(project_id, db)
    changes = data.model_dump(exclude_unset=True)
    if "status" in changes and changes["status"] not in PROJECT_STATUSES:
        raise HTTPException(status_code=422, detail=f"Stato non valido. Valori ammessi: {', '.join(sorted(PROJECT_STATUSES))}")
    for key, value in changes.items():
        setattr(project, key, value)
    db.commit()
    return _load(project_id, db)


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(project_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> None:
    db.delete(get_project_or_404(project_id, db))
    db.commit()
