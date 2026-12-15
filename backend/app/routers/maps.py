"""Sfondi cartografici serviti dall'app (satellite e ibrido di Google) e ricerca di vie e civici."""

import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from fastapi.responses import Response

from app.config import get_settings
from app.db import get_db
from app.models import Building, User
from app.routers.projects import get_project_or_404
from app.security import get_current_user
from app.services import esri_tiles, geocode, google_tiles

router = APIRouter(prefix="/api/maps", tags=["maps"])
# Figlio di "uvicorn.error": così i messaggi compaiono in "docker compose logs backend".
log = logging.getLogger("uvicorn.error.ftth.maps")
_last_error = ""


def _log_once(message: str) -> None:
    """Motivo dell'errore nel log del server, una volta per messaggio diverso e non per ogni tessera."""
    global _last_error
    if message != _last_error:
        _last_error = message
        log.warning(message)


def _key() -> str:
    key = get_settings().google_maps_api_key
    if not key:
        raise HTTPException(404, "Satellite Google non configurato: imposta GOOGLE_MAPS_API_KEY sul server")
    return key


@router.get("/options")
def map_options(_: User = Depends(get_current_user)) -> dict:
    settings = get_settings()
    return {"google": bool(settings.google_maps_api_key), "esri": bool(settings.esri_api_key), "roads": bool(settings.router_url)}


@router.get("/esri/labels/{z}/{x}/{y}")
def esri_labels(z: int, x: int, y: int, _: User = Depends(get_current_user)) -> Response:
    """Strade e nomi trasparenti: il browser li sovrappone alle stesse tessere del satellite (ibrido più veloce)."""
    key = get_settings().esri_api_key
    if not key:
        raise HTTPException(404, "Satellite Esri non configurato: imposta ESRI_API_KEY sul server")
    if not (0 <= z <= 22 and 0 <= x < 2**z and 0 <= y < 2**z):
        raise HTTPException(404, "Tessera inesistente")
    try:
        content = esri_tiles.labels_png(key, z, x, y, timeout=get_settings().tile_timeout_s)
    except esri_tiles.EsriTilesError as exc:
        _log_once(f"Strade e nomi Esri non disponibili: {exc}")
        raise HTTPException(502, str(exc)) from exc
    return Response(content, media_type="image/png", headers={"Cache-Control": "private, max-age=86400"})


@router.get("/esri/{style}/{z}/{x}/{y}")
def esri_tile(style: Literal["satellite", "ibrido"], z: int, x: int, y: int, _: User = Depends(get_current_user)) -> Response:
    key = get_settings().esri_api_key
    if not key:
        raise HTTPException(404, "Satellite Esri non configurato: imposta ESRI_API_KEY sul server")
    if not (0 <= z <= 22 and 0 <= x < 2**z and 0 <= y < 2**z):
        raise HTTPException(404, "Tessera inesistente")
    try:
        content, media = esri_tiles.tile(key, z, x, y, style, timeout=get_settings().tile_timeout_s)
    except esri_tiles.EsriTilesError as exc:
        _log_once(f"Satellite Esri non disponibile: {exc}")
        raise HTTPException(502, str(exc)) from exc
    # Il browser le tiene un giorno; il server non le salva.
    return Response(content, media_type=media, headers={"Cache-Control": "private, max-age=86400"})


@router.get("/google/{style}/{z}/{x}/{y}")
def google_tile(style: Literal["satellite", "ibrido"], z: int, x: int, y: int, _: User = Depends(get_current_user)) -> Response:
    if not (0 <= z <= 22 and 0 <= x < 2**z and 0 <= y < 2**z):
        raise HTTPException(404, "Tessera inesistente")
    try:
        content, headers = google_tiles.tile(_key(), z, x, y, style)
    except google_tiles.GoogleTilesError as exc:
        google_tiles.reset_session()
        _log_once(f"Satellite Google non disponibile: {exc}")
        raise HTTPException(502, str(exc)) from exc
    # Si inoltrano le indicazioni di cache di Google, senza conservare le tessere sul server.
    keep = {k: v for k, v in headers.items() if k.lower() in ("cache-control", "etag", "expires", "last-modified")}
    return Response(content, media_type=headers.get("Content-Type", "image/jpeg"), headers=keep)


@router.get("/google/attribution")
def google_attribution(
    zoom: int = Query(ge=0, le=22),
    north: float = Query(ge=-90, le=90),
    south: float = Query(ge=-90, le=90),
    east: float = Query(ge=-180, le=180),
    west: float = Query(ge=-180, le=180),
    style: Literal["satellite", "ibrido"] = "satellite",
    _: User = Depends(get_current_user),
) -> dict:
    return {"copyright": google_tiles.copyright_text(_key(), zoom, north, south, east, west, style)}


def _project_addresses(db: Session, project_id: int, query: str, limit: int = 6) -> list[dict]:
    """Civici ed edifici del progetto il cui indirizzo contiene le parole cercate (numero civico compreso)."""
    words = [w for w in query.replace(",", " ").split() if w]
    if not words:
        return []
    text = func.concat_ws(" ", Building.address, Building.house_number)
    conditions = [text.ilike(f"%{w}%") for w in words]
    rows = db.execute(
        select(Building.address, Building.house_number, func.ST_X(Building.location), func.ST_Y(Building.location))
        .where(Building.project_id == project_id, Building.address.is_not(None), *conditions)
        .order_by(Building.address, Building.house_number)
        .limit(limit)
    ).all()
    return [
        {"label": f"{a} {n}" if n else a, "description": "Civico del progetto", "coordinates": [x, y], "bbox": None, "kind": "progetto"}
        for a, n, x, y in rows
    ]


@router.get("/search")
def search_places(
    q: str = Query(min_length=2, max_length=200),
    project_id: int | None = None,
    bbox: str | None = Query(default=None, description="w,s,e,n della mappa in vista"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Prima i civici del progetto, poi vie e luoghi dal servizio di ricerca (OpenStreetMap)."""
    local = []
    if project_id is not None:
        get_project_or_404(project_id, db)
        local = _project_addresses(db, project_id, q)
    settings = get_settings()
    viewbox = None
    if bbox:
        try:
            w, s, e, n = (float(v) for v in bbox.split(","))
            viewbox = (w, s, e, n)
        except ValueError:
            viewbox = None
    remote, warning = [], None
    if settings.geocoder_url:
        try:
            remote = geocode.search(settings.geocoder_url, q, settings.geocoder_countries, viewbox)
        except geocode.GeocodeError as exc:
            warning = str(exc)
    return {"results": local + remote, "warning": warning}
