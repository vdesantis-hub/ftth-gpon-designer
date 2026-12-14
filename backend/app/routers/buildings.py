import json

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from geoalchemy2.shape import from_shape
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import SRID, Building, User
from app.routers.projects import get_project_or_404
from app.schemas import FeatureCollection, ImportResult
from app.security import get_current_user
from app.services.building_import import ImportErrorMsg, ParseResult, parse_upload

router = APIRouter(prefix="/api/projects/{project_id}/buildings", tags=["buildings"])


@router.get("", response_model=FeatureCollection)
def list_buildings(project_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> FeatureCollection:
    get_project_or_404(project_id, db)
    rows = db.execute(
        select(Building, func.ST_AsGeoJSON(Building.location))
        .where(Building.project_id == project_id)
        .order_by(Building.id)
    ).all()
    features = [
        {
            "type": "Feature",
            "id": b.id,
            "geometry": json.loads(geom),
            "properties": {
                "id": b.id,
                "address": b.address,
                "house_number": b.house_number,
                "units": b.units,
                "kind": b.kind,
                "pte_node_id": b.pte_node_id,
                "drop_length_m": round(b.drop_length_m, 1) if b.drop_length_m is not None else None,
            },
        }
        for b, geom in rows
    ]
    return FeatureCollection(features=features)


@router.get("/footprints", response_model=FeatureCollection)
def list_footprints(project_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> FeatureCollection:
    get_project_or_404(project_id, db)
    rows = db.execute(
        select(Building.id, Building.units, func.ST_AsGeoJSON(Building.footprint))
        .where(Building.project_id == project_id, Building.footprint.is_not(None))
    ).all()
    features = [
        {"type": "Feature", "id": bid, "geometry": json.loads(geom), "properties": {"id": bid, "units": units}}
        for bid, units, geom in rows
    ]
    return FeatureCollection(features=features)


@router.post("/import", response_model=ImportResult)
async def import_buildings(
    project_id: int,
    file: UploadFile = File(...),
    address_field: str | None = Form(None),
    number_field: str | None = Form(None),
    units_field: str | None = Form(None),
    kind_field: str | None = Form(None),
    default_units: int = Form(1, ge=0),
    replace: bool = Form(False),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ImportResult:
    get_project_or_404(project_id, db)
    max_bytes = get_settings().max_upload_mb * 1024 * 1024
    data = await file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise HTTPException(status_code=413, detail=f"File troppo grande (massimo {get_settings().max_upload_mb} MB)")
    try:
        result = parse_upload(
            file.filename or "upload",
            data,
            address_field=address_field or None,
            number_field=number_field or None,
            units_field=units_field or None,
            kind_field=kind_field or None,
            default_units=default_units,
        )
    except ImportErrorMsg as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc

    return save_buildings(db, project_id, result, replace)


def save_buildings(db: Session, project_id: int, result: ParseResult, replace: bool) -> ImportResult:
    """Salva gli edifici letti da un file o da un servizio WFS."""
    if replace:
        db.execute(delete(Building).where(Building.project_id == project_id))
    db.add_all(
        Building(
            project_id=project_id,
            address=b.address,
            house_number=b.house_number,
            units=b.units,
            kind=b.kind,
            location=from_shape(b.location, srid=SRID),
            footprint=from_shape(b.footprint, srid=SRID) if b.footprint is not None else None,
            attributes=b.attributes,
        )
        for b in result.buildings
    )
    db.commit()
    return ImportResult(
        imported=len(result.buildings),
        skipped=result.skipped,
        source_crs=result.source_crs,
        fields=result.fields,
        warnings=result.warnings,
    )


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def delete_buildings(project_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> None:
    get_project_or_404(project_id, db)
    db.execute(delete(Building).where(Building.project_id == project_id))
    db.commit()
