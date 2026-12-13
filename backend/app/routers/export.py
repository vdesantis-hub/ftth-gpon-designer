"""Esportazione del progetto: GeoPackage, shapefile, GeoJSON, KML, DXF e tavola PDF."""

import re
from collections import Counter
from functools import partial
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import User
from app.routers.design import bill_of_materials
from app.routers.fiber import all_building_paths
from app.routers.projects import get_project_or_404
from app.security import get_current_user
from app.services import export
from app.services.basemap import build_basemap
from app.services.design import project_rules

router = APIRouter(prefix="/api/projects/{project_id}", tags=["export"])

ExportFormat = Literal["gpkg", "shp", "geojson", "kml", "dxf", "pdf"]
Background = Literal["mappa", "ortofoto", "nessuno"]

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
def export_project(
    project_id: int,
    fmt: ExportFormat,
    sfondo: Background = Query("mappa", description="Sfondo della tavola PDF"),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    project = get_project_or_404(project_id, db)
    basemap = _basemap(sfondo) if fmt == "pdf" else None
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
        content = export.export_pdf(layers, project, bill_of_materials(db, project_id), summary, rules, basemap=basemap)
    media, ext = MEDIA[fmt]
    filename = f"{_filename(project.name)}.{ext}"
    return Response(content, media_type=media, headers={"Content-Disposition": f'attachment; filename="{filename}"'})


def background_options() -> list[str]:
    return ["mappa", "ortofoto", "nessuno"] if get_settings().ortho_tiles_url else ["mappa", "nessuno"]


def _basemap(sfondo: str):
    settings = get_settings()
    if sfondo == "nessuno":
        return None
    if sfondo == "ortofoto":
        if not settings.ortho_tiles_url:
            raise HTTPException(422, "Nessuna ortofoto configurata sul server (ORTHO_TILES_URL).")
        template, attribution = settings.ortho_tiles_url, settings.ortho_attribution
    else:
        template = settings.basemap_tiles or "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
        attribution = settings.basemap_attribution
    return partial(build_basemap, template=template, attribution=attribution, timeout=settings.tile_timeout_s, cache_dir=settings.tile_cache_dir)


@router.get("/export-options")
def export_options(project_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    get_project_or_404(project_id, db)
    return {"backgrounds": background_options()}
