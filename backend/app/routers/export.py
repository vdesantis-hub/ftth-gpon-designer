"""Esportazione del progetto: GeoPackage, shapefile, GeoJSON, KML, DXF e tavola PDF."""

import base64
import binascii
import io
import re
import zipfile
from collections import Counter
from functools import partial
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from openpyxl import Workbook
from pyproj import Transformer
from shapely.geometry import Point, Polygon
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import User
from app.routers.design import _sheet, bill_of_materials, odf_rows, run_checks, splice_rows
from app.routers.fiber import all_building_paths
from app.routers.projects import get_project_or_404
from app.routers.splices import HEADERS as SPLICE_HEADERS
from app.routers.splices import ODF_HEADERS
from app.schemas import DocRequest
from app.security import get_current_user
from app.services import export
from app.services import esri_tiles, google_tiles
from app.services.basemap import build_basemap, choose_zoom
from app.services.design import project_rules

router = APIRouter(prefix="/api/projects/{project_id}", tags=["export"])

ExportFormat = Literal["gpkg", "shp", "geojson", "kml", "dxf", "pdf"]
Background = Literal["mappa", "google", "google_ibrido", "esri", "esri_ibrido", "ortofoto", "nessuno"]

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
    settings = get_settings()
    options = ["mappa"]
    if settings.google_maps_api_key:
        options += ["google", "google_ibrido"]
    if settings.esri_api_key:
        options += ["esri", "esri_ibrido"]
    if settings.ortho_tiles_url:
        options.append("ortofoto")
    return [*options, "nessuno"]


def _basemap(sfondo: str):
    settings = get_settings()
    if sfondo == "nessuno":
        return None
    if sfondo in ("google", "google_ibrido"):
        style = "ibrido" if sfondo == "google_ibrido" else "satellite"
        if not settings.google_maps_api_key:
            raise HTTPException(422, "Satellite Google non configurato sul server (GOOGLE_MAPS_API_KEY).")
        key = settings.google_maps_api_key

        def google_basemap(bounds):
            xmin, ymin, xmax, ymax = bounds
            (west, south), (east, north) = Transformer.from_crs(3857, 4326, always_xy=True).itransform([(xmin, ymin), (xmax, ymax)])
            zoom = choose_zoom(bounds, 2400)
            note = google_tiles.copyright_text(key, zoom, north, south, east, west, style)
            # Niente cache su disco per le tessere di Google.
            return build_basemap(bounds, template=google_tiles.tile_template(key, style), attribution=f"Google Maps · {note}",
                                 timeout=settings.tile_timeout_s, cache_dir=None, fetch=google_tiles.fetch_tile)

        return google_basemap
    if sfondo in ("esri", "esri_ibrido"):
        if not settings.esri_api_key:
            raise HTTPException(422, "Satellite Esri non configurato sul server (ESRI_API_KEY).")
        style = "ibrido" if sfondo == "esri_ibrido" else "satellite"
        # Niente cache su disco: le tessere si chiedono a Esri a ogni tavola.
        return partial(build_basemap, template="{z}/{x}/{y}", attribution=esri_tiles.ATTRIBUTION, timeout=settings.tile_timeout_s,
                       cache_dir=None, fetch=esri_tiles.fetch_for_basemap(settings.esri_api_key, style))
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


# --- documentazione di un'area ------------------------------------------------


def _area_polygon(data: DocRequest):
    if data.area is None:
        return None
    ring = [tuple(c) for c in data.area.coordinates[0]]
    if len(ring) < 3:
        raise HTTPException(422, "L'area deve avere almeno tre vertici")
    polygon = Polygon(ring)
    if not polygon.is_valid:
        polygon = polygon.buffer(0)
    if polygon.is_empty or polygon.area == 0:
        raise HTTPException(422, "L'area disegnata non è valida")
    return polygon


def _logo_bytes(logo: str | None) -> bytes | None:
    if not logo:
        return None
    payload = logo.split(",", 1)[1] if logo.startswith("data:") else logo
    try:
        return base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(422, "Il logo non è un'immagine valida") from exc


@router.post("/documentazione")
def area_documentation(project_id: int, data: DocRequest, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> Response:
    """Fascicolo PDF (o pacchetto zip con PDF, Excel, DXF e GeoPackage) del progetto o di un'area disegnata."""
    project = get_project_or_404(project_id, db)
    area = _area_polygon(data)
    basemap = _basemap(data.sfondo)
    paths = all_building_paths(db, project_id)
    layers = export.build_layers(db, project_id, paths, area=area)
    building_ids = set(layers["edifici"]["id"].astype(int)) if not layers["edifici"].empty else set()
    area_paths = [p for p in paths if p["building_id"] in building_ids] if area is not None else paths
    counts = Counter(p["budget"]["status"] for p in area_paths if p.get("budget"))
    summary = {"ok": counts["ok"], "fuori_budget": counts["fuori budget"], "incompleti": counts["incompleto"]}
    bom = bill_of_materials(db, project_id, area=area)
    node_ids = set(layers["nodi"]["id"].astype(int)) if not layers["nodi"].empty else set()
    splices = splice_rows(db, project_id, node_ids if area is not None else None)
    odfs = odf_rows(db, project_id, node_ids if area is not None else None)
    checks = run_checks(db, project_id)
    if area is not None:
        checks = [c for c in checks if c.get("coordinates") and area.intersects(Point(*c["coordinates"][:2]))]
    header = data.header.model_dump()
    header["logo"] = _logo_bytes(data.header.logo)
    sections = [s for s in ("tavola", "distinta", "edifici", "giunzioni", "controlli") if s in data.sections]
    if not sections:
        raise HTTPException(422, "Scegli almeno una parte da stampare")
    pdf = export.export_pdf(
        layers, project, bom, summary, project_rules(project).model_dump(), basemap=basemap,
        header=header, area=area, sections=sections, splice_rows=splices, odf_rows=odfs, checks=checks,
    )
    name = _filename(data.header.titolo or project.name)
    if data.formato == "pdf":
        return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}.pdf"'})

    wb = Workbook()
    _sheet(wb, "Distinta materiali", ["Categoria", "Voce", "Quantità", "Unità"],
           [[r["category"], r["item"], r["quantity"], r["unit"]] for r in bom], first=True)
    ed = layers["edifici"].drop(columns="geometry")
    _sheet(wb, "Edifici", list(ed.columns), ed.astype(object).where(ed.notna(), None).values.tolist())
    _sheet(wb, "Giunzioni", ["Nodo", *SPLICE_HEADERS], splices)
    _sheet(wb, "ODF", ["Nodo", *ODF_HEADERS], odfs)
    _sheet(wb, "Controlli", ["Gravità", "Controllo", "Descrizione"], [[c["severity"], c["code"], c["message"]] for c in checks])
    xlsx = io.BytesIO()
    wb.save(xlsx)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"{name}.pdf", pdf)
        zf.writestr(f"{name}_distinta.xlsx", xlsx.getvalue())
        zf.writestr(f"{name}.dxf", export.export_dxf(layers, project))
        zf.writestr(f"{name}.gpkg", export.export_gpkg(layers))
    return Response(buffer.getvalue(), media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{name}.zip"'})
