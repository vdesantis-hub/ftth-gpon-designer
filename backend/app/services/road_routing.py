"""Tracciato lungo le strade tra i punti cliccati, con un servizio di instradamento compatibile OSRM.

Predefinito il servizio pubblico "a piedi" di FOSSGIS su dati OpenStreetMap: segue anche marciapiedi e strade a senso
unico nei due versi, come serve a scavi e posa. Rispetta la policy d'uso: una richiesta al secondo al massimo,
User-Agent che identifica l'app, risultati in memoria.
"""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from collections import OrderedDict

from pyproj import Transformer
from shapely.geometry import LineString
from shapely.ops import transform

USER_AGENT = "FTTH-GPON-Designer/1.0 (applicazione interna di progettazione reti)"
MAX_POINTS = 50
_lock = threading.Lock()
_last_call = 0.0
_cache: OrderedDict[tuple, list[tuple[float, float]]] = OrderedDict()


class RoutingError(RuntimeError):
    pass


def _utm_epsg(lon: float, lat: float) -> int:
    return (32600 if lat >= 0 else 32700) + int((lon + 180) // 6) + 1


def side_of_road(coords: list[tuple[float, float]], offset_m: float) -> list[tuple[float, float]]:
    """Sposta la linea di offset_m metri di lato: positivo a destra, negativo a sinistra rispetto al verso di disegno."""
    if not offset_m or len(coords) < 2:
        return coords
    lon, lat = coords[len(coords) // 2]
    epsg = _utm_epsg(lon, lat)
    to_m = Transformer.from_crs(4326, epsg, always_xy=True).transform
    to_deg = Transformer.from_crs(epsg, 4326, always_xy=True).transform
    line = transform(to_m, LineString(coords))
    # In shapely la distanza positiva va a sinistra: per la destra si usa il segno opposto.
    moved = line.offset_curve(-offset_m, join_style="mitre", mitre_limit=3.0)
    if moved.is_empty or moved.geom_type != "LineString":
        return coords
    return [(x, y) for x, y in transform(to_deg, moved).coords]


def follow_roads(base_url: str, points: list[tuple[float, float]], timeout: float = 15) -> list[tuple[float, float]]:
    """Linea lungo la rete stradale che passa per i punti dati, nell'ordine (coordinate lon, lat)."""
    global _last_call
    if len(points) < 2:
        return points
    if len(points) > MAX_POINTS:
        raise RoutingError(f"Troppi punti per seguire le strade (massimo {MAX_POINTS})")
    key = (base_url, tuple((round(x, 6), round(y, 6)) for x, y in points))
    if key in _cache:
        return _cache[key]
    path = ";".join(f"{x:.6f},{y:.6f}" for x, y in points)
    url = f"{base_url.rstrip('/')}/{path}?overview=full&geometries=geojson&continue_straight=false"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with _lock:
        wait = 1.0 - (time.monotonic() - _last_call)
        if wait > 0:
            time.sleep(wait)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (indirizzo configurato sul server)
                data = json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            raise RoutingError(f"Il servizio delle strade ha risposto con un errore ({exc.code})") from exc
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            raise RoutingError(f"Il servizio delle strade non risponde: {exc}") from exc
        finally:
            _last_call = time.monotonic()
    if data.get("code") != "Ok" or not data.get("routes"):
        raise RoutingError("Nessuna strada collega questi punti: disegna la tratta senza seguire le strade")
    coords = [(float(c[0]), float(c[1])) for c in data["routes"][0]["geometry"]["coordinates"]]
    if len(set(coords)) < 2:
        raise RoutingError("Il servizio delle strade non ha trovato un percorso tra questi punti")
    # Toglie i vertici superflui (meno di circa mezzo metro dalla linea).
    line = LineString(coords).simplify(0.000005, preserve_topology=False)
    result = [(x, y) for x, y in line.coords]
    _cache[key] = result
    if len(_cache) > 300:
        _cache.popitem(last=False)
    return result
