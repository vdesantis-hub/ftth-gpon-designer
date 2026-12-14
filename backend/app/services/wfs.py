"""Lettura di strati da servizi WFS (OGC), per esempio il geoportale di Roma Capitale.

Il server scarica solo dagli indirizzi configurati in WFS_SERVERS: il browser sceglie un
server per numero, mai un indirizzo qualsiasi.
"""

from __future__ import annotations

import io
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass

import geopandas as gpd

USER_AGENT = "FTTH-GPON-Designer/1.0"
CAPABILITIES_TTL_S = 3600
DEFAULT_SERVERS = "Geoportale Roma Capitale|https://geoportale.comune.roma.it/geoserver/ows"


class WfsError(RuntimeError):
    pass


@dataclass(frozen=True)
class WfsServer:
    id: int
    name: str
    url: str


def parse_servers(config: str) -> list[WfsServer]:
    """`Nome|url; Nome|url` → elenco numerato dei server ammessi."""
    servers = []
    for item in config.split(";"):
        if "|" not in item:
            continue
        name, url = (part.strip() for part in item.split("|", 1))
        if name and url.startswith(("http://", "https://")):
            servers.append(WfsServer(len(servers) + 1, name, url))
    return servers


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child_text(el: ET.Element, *names: str) -> str | None:
    for child in el:
        if _local(child.tag) in names and child.text:
            return child.text.strip()
    return None


def _get(url: str, params: dict, timeout: float) -> bytes:
    sep = "&" if "?" in url else "?"
    full = f"{url}{sep}{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(full, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (solo server configurati)
            return resp.read()
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise WfsError(f"Il servizio WFS non risponde: {exc}") from exc


def parse_capabilities(data: bytes) -> list[dict]:
    """Strati (FeatureType) di un GetCapabilities WFS 1.0, 1.1 o 2.0."""
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise WfsError("Risposta del servizio WFS non valida") from exc
    if _local(root.tag) in ("ExceptionReport", "ServiceExceptionReport"):
        raise WfsError("Il servizio WFS ha risposto con un errore")
    layers = []
    for el in root.iter():
        if _local(el.tag) != "FeatureType":
            continue
        name = _child_text(el, "Name")
        if not name:
            continue
        layers.append(
            {
                "name": name,
                "title": _child_text(el, "Title") or name,
                "crs": _child_text(el, "DefaultCRS", "DefaultSRS", "SRS"),
            }
        )
    return sorted(layers, key=lambda layer: layer["title"].lower())


_cache: dict[str, tuple[float, list[dict]]] = {}
_lock = threading.Lock()


def layers(url: str, timeout: float = 20) -> list[dict]:
    with _lock:
        hit = _cache.get(url)
        if hit and hit[0] > time.time():
            return hit[1]
    result = parse_capabilities(_get(url, {"service": "WFS", "version": "1.0.0", "request": "GetCapabilities"}, timeout))
    with _lock:
        _cache[url] = (time.time() + CAPABILITIES_TTL_S, result)
    return result


def clear_cache() -> None:
    with _lock:
        _cache.clear()


def get_features(
    url: str, typename: str, bbox: tuple[float, float, float, float], max_features: int, timeout: float = 60
) -> gpd.GeoDataFrame:
    """Elementi dello strato nel riquadro (ovest, sud, est, nord) in WGS84, riproiettati in EPSG:4326.

    WFS 1.0.0 tiene l'ordine lon/lat anche in EPSG:4326, senza le ambiguità della 2.0.
    """
    west, south, east, north = bbox
    data = _get(
        url,
        {
            "service": "WFS",
            "version": "1.0.0",
            "request": "GetFeature",
            "typeName": typename,
            "outputFormat": "application/json",
            "srsName": "EPSG:4326",
            "bbox": f"{west},{south},{east},{north},EPSG:4326",
            "maxFeatures": max_features,
        },
        timeout,
    )
    if data.lstrip()[:1] == b"<":
        raise WfsError("Il servizio WFS non ha restituito GeoJSON per questo strato")
    try:
        json.loads(data)
        gdf = gpd.read_file(io.BytesIO(data))
    except Exception as exc:  # noqa: BLE001 (qualsiasi errore di lettura diventa un messaggio)
        raise WfsError("Risposta del servizio WFS non leggibile") from exc
    if gdf.crs is None:
        gdf = gdf.set_crs(4326)
    elif gdf.crs.to_epsg() != 4326:
        gdf = gdf.to_crs(4326)
    gdf = gdf[gdf.geometry.notna() & ~gdf.geometry.is_empty]
    return gdf
