"""Satellite di Esri (ArcGIS Location Platform): World Imagery e, per l'ibrido, strade e nomi sopra.

La chiave resta sul server: il browser chiede le tessere all'app, che le chiede a Esri.
Tutte le tessere date al browser e alle tavole sono da 256 pixel nello schema XYZ:
- immagini: servizio "World_Imagery" (tessere da 256, ordine z/y/x);
- strade e nomi: servizio "static basemap tiles", stile arcgis/imagery/labels (tessere da 512, quindi un livello
  in meno): si ritaglia il quarto che serve e lo si sovrappone alle immagini.
"""

from __future__ import annotations

import io
import json
import logging
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

from PIL import Image

IMAGERY = "https://ibasemaps-api.arcgis.com/arcgis/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
LABELS = (
    "https://static-map-tiles-api.arcgis.com/arcgis/rest/services/static-basemap-tiles-service/v1/"
    "arcgis/imagery/labels/static/tile/{z}/{y}/{x}"
)
# Ripiego per strade e nomi se la chiave non può usare le tessere statiche: strati di riferimento pubblici di Esri
# (tessere da 256, z/y/x, senza chiave).
LEGACY_LABELS = (
    "https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Transportation/MapServer/tile/{z}/{y}/{x}",
    "https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}",
)
STATIC_RETRY_S = 600
USER_AGENT = "FTTH-GPON-Designer/1.0"
ATTRIBUTION = "Powered by Esri · Esri, Maxar, Earthstar Geographics, TomTom, Garmin, © OpenStreetMap contributors, GIS User Community"
STYLES = ("satellite", "ibrido")


class EsriTilesError(RuntimeError):
    pass


log = logging.getLogger("uvicorn.error.ftth.esri")
_labels_error = ""


def _request(url: str, key: str | None, timeout: float = 10) -> tuple[bytes, dict]:
    params = {**({"token": key} if key else {}), **({"language": "it"} if "static-map-tiles" in url else {})}
    full = f"{url}?{urllib.parse.urlencode(params)}" if params else url
    req = urllib.request.Request(full, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (URL fissi di Esri)
            data, headers = resp.read(), dict(resp.headers)
    except urllib.error.HTTPError as exc:
        detail = exc.read()[:300].decode(errors="replace")
        raise EsriTilesError(f"Esri ha risposto {exc.code}: {detail}") from exc
    except OSError as exc:
        raise EsriTilesError(f"Esri non raggiungibile: {exc}") from exc
    # Esri risponde con un JSON d'errore anche con stato 200 (per esempio chiave senza il permesso giusto).
    if headers.get("Content-Type", "").startswith(("application/json", "text/")):
        try:
            error = json.loads(data).get("error", {})
        except (ValueError, AttributeError):
            error = {}
        raise EsriTilesError(f"Esri ha risposto: {error.get('message') or data[:300].decode(errors='replace')}")
    return data, headers


# Le tessere dei nomi (512 px) servono a quattro tessere da 256: si tengono in memoria per poco, non su disco.
_labels_cache: OrderedDict[tuple[str, int, int, int], bytes] = OrderedDict()
_labels_lock = threading.Lock()
_LABELS_MAX = 256


def _labels_512(key: str, z: int, x: int, y: int, timeout: float) -> bytes:
    k = (key, z, x, y)
    with _labels_lock:
        if k in _labels_cache:
            _labels_cache.move_to_end(k)
            return _labels_cache[k]
    data, _ = _request(LABELS.format(z=z, x=x, y=y), key, timeout)
    with _labels_lock:
        _labels_cache[k] = data
        while len(_labels_cache) > _LABELS_MAX:
            _labels_cache.popitem(last=False)
    return data


_static_failed_at = 0.0


def labels(key: str, z: int, x: int, y: int, timeout: float = 10) -> Image.Image:
    """Strade e nomi per la tessera XYZ da 256 px (z, x, y), con trasparenza.

    Prima le tessere statiche (permesso "Static basemap tiles" della chiave); se Esri le rifiuta, per qualche minuto
    si usano gli strati di riferimento pubblici, poi si riprova (la chiave può essere stata sistemata nel frattempo).
    """
    global _static_failed_at, _labels_error
    if time.time() - _static_failed_at > STATIC_RETRY_S:
        try:
            return _static_labels(key, z, x, y, timeout)
        except EsriTilesError as exc:
            _static_failed_at = time.time()
            if str(exc) != _labels_error:
                _labels_error = str(exc)
                log.warning("Strade e nomi Esri dalle tessere statiche non disponibili, uso gli strati pubblici: %s", exc)
    return _legacy_labels(z, x, y, timeout)


def _legacy_labels(z: int, x: int, y: int, timeout: float) -> Image.Image:
    # I due strati si scaricano insieme.
    with ThreadPoolExecutor(max_workers=len(LEGACY_LABELS)) as pool:
        parts = list(pool.map(lambda t: _request(t.format(z=z, x=x, y=y), None, timeout)[0], LEGACY_LABELS))
    out = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    for data in parts:
        layer = Image.open(io.BytesIO(data)).convert("RGBA")
        out.alpha_composite(layer if layer.size == (256, 256) else layer.resize((256, 256)))
    return out


def labels_png(key: str, z: int, x: int, y: int, timeout: float = 10) -> bytes:
    """Strade e nomi da sovrapporre nel browser al satellite (PNG trasparente da 256 px)."""
    out = io.BytesIO()
    labels(key, z, x, y, timeout).save(out, "PNG")
    return out.getvalue()


def _static_labels(key: str, z: int, x: int, y: int, timeout: float) -> Image.Image:
    if z == 0:
        return Image.open(io.BytesIO(_labels_512(key, 0, 0, 0, timeout))).convert("RGBA").resize((256, 256))
    big = Image.open(io.BytesIO(_labels_512(key, z - 1, x // 2, y // 2, timeout))).convert("RGBA")
    size = big.width // 2
    left, top = (x % 2) * size, (y % 2) * size
    part = big.crop((left, top, left + size, top + size))
    return part if part.size == (256, 256) else part.resize((256, 256))


def tile(key: str, z: int, x: int, y: int, style: str = "satellite", timeout: float = 10) -> tuple[bytes, str]:
    """Tessera XYZ da 256 px: contenuto e tipo. "ibrido" = immagini con strade e nomi sopra."""
    data, headers = _request(IMAGERY.format(z=z, x=x, y=y), key, timeout)
    if style != "ibrido":
        return data, headers.get("Content-Type", "image/jpeg")
    image = Image.open(io.BytesIO(data)).convert("RGBA")
    if image.size != (256, 256):
        image = image.resize((256, 256))
    try:
        image.alpha_composite(labels(key, z, x, y, timeout))
    except EsriTilesError as exc:
        # Senza strade e nomi si mostra almeno il satellite.
        global _labels_error
        if str(exc) != _labels_error:
            _labels_error = str(exc)
            log.warning("Ibrido Esri senza strade e nomi: %s", exc)
    out = io.BytesIO()
    image.convert("RGB").save(out, "JPEG", quality=88)
    return out.getvalue(), "image/jpeg"


def fetch_for_basemap(key: str, style: str):
    """Funzione di download per il mosaico delle tavole: il modello di URL è "{z}/{x}/{y}"."""

    def fetch(url: str, timeout: float, cache_dir: str | None = None) -> bytes:
        z, x, y = (int(v) for v in url.split("/"))
        return tile(key, z, x, y, style, timeout)[0]

    return fetch
