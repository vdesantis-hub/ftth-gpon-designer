"""Sfondi cartografici serviti dall'app: satellite e ibrido di Google."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

from app.config import get_settings
from app.models import User
from app.security import get_current_user
from app.services import google_tiles

router = APIRouter(prefix="/api/maps", tags=["maps"])


def _key() -> str:
    key = get_settings().google_maps_api_key
    if not key:
        raise HTTPException(404, "Satellite Google non configurato: imposta GOOGLE_MAPS_API_KEY sul server")
    return key


@router.get("/options")
def map_options(_: User = Depends(get_current_user)) -> dict:
    return {"google": bool(get_settings().google_maps_api_key)}


@router.get("/google/{style}/{z}/{x}/{y}")
def google_tile(style: Literal["satellite", "ibrido"], z: int, x: int, y: int, _: User = Depends(get_current_user)) -> Response:
    if not (0 <= z <= 22 and 0 <= x < 2**z and 0 <= y < 2**z):
        raise HTTPException(404, "Tessera inesistente")
    try:
        content, headers = google_tiles.tile(_key(), z, x, y, style)
    except google_tiles.GoogleTilesError as exc:
        google_tiles.reset_session()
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
