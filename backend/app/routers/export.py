"""Esportazione del progetto: GeoPackage, shapefile, GeoJSON, KML, DXF e tavola PDF."""

import re
from collections import Counter
from typing import Literal

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import User
from app.routers.design import bill_of_materials
from app.routers.fiber import all_building_paths
from app.routers.projects import get_project_or_404
from app.security import get_current_user
from app.services import export
from app.services.design import project_rules

router = APIRouter(prefix="/api/projects/{project_id}", tags=["export"])

ExportFormat = Literal["gpkg", "shp", "geojson", "kml", "dxf", "pdf"]

MEDIA = {
    "gpkg": ("application/geopackage+sqlite3", "gpkg"),
    "shp": ("application/zip", "shp.zip"),
    "geojson": ("application/zip", "geojson.zip"),
    "kml": ("application/vnd.google-earth.kml+xml", "kml"),
    "dxf": ("image/vnd.dxf", "dxf"),
    "pdf": ("application/pdf", "pdf"),
}


def _filename(name: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_").lower()
    return slug or "progetto"


@router.get("/export/{fmt}")
def export_project(project_id: int, fmt: ExportFormat, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> Response:
    project = get_project_or_404(project_id, db)
    paths = all_building_paths(db, project_id)
    layers = export.build_layers(db, project_id, paths)
    if fmt == "gpkg":
        content = export.export_gpkg(layers)
    elif fmt == "shp":
        content = export.export_zip(layers, "ESRI Shapefile", ".shp")
    elif fmt == "geojson":
        content = export.export_zip(layers, "GeoJSON", ".geojson")
    elif fmt == "kml":
        content = export.export_kml(layers)
    elif fmt == "dxf":
        content = export.export_dxf(layers, project)
    else:
        counts = Counter(p["budget"]["status"] for p in paths if p.get("budget"))
        summary = {"ok": counts["ok"], "fuori_budget": counts["fuori budget"], "incompleti": counts["incompleto"]}
        rules = project_rules(project).model_dump()
        content = export.export_pdf(layers, project, bill_of_materials(db, project_id), summary, rules)
    media, ext = MEDIA[fmt]
    filename = f"{_filename(project.name)}.{ext}"
    return Response(content, media_type=media, headers={"Content-Disposition": f'attachment; filename="{filename}"'})
