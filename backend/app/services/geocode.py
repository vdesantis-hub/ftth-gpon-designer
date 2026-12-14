"""Ricerca di vie e luoghi con un servizio Nominatim (OpenStreetMap).

Rispetta la policy d'uso del servizio pubblico: una richiesta al secondo al massimo, User-Agent che identifica
l'app, risultati in memoria per non ripetere le stesse ricerche, nessuna ricerca a ogni tasto (solo all'invio).
"""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import OrderedDict

USER_AGENT = "FTTH-GPON-Designer/1.0 (applicazione interna di progettazione reti)"
_lock = threading.Lock()
_last_call = 0.0
_cache: OrderedDict[tuple, list[dict]] = OrderedDict()
_CACHE_SIZE = 500


class GeocodeError(RuntimeError):
    pass


def _label(item: dict) -> str:
    a = item.get("address") or {}
    road = a.get("road") or a.get("pedestrian") or a.get("square") or a.get("footway")
    place = a.get("city") or a.get("town") or a.get("village") or a.get("suburb") or a.get("municipality")
    if road:
        head = f"{road} {a['house_number']}" if a.get("house_number") else road
        return ", ".join(x for x in (head, a.get("suburb") if a.get("suburb") != place else None, place) if x)
    return item.get("display_name", "")


def search(base_url: str, query: str, countries: str = "", viewbox: tuple[float, float, float, float] | None = None,
           limit: int = 8, timeout: float = 10) -> list[dict]:
    """Risultati: label, descrizione, coordinate [lon, lat], bbox [w, s, e, n], tipo."""
    global _last_call
    key = (base_url, query.lower(), countries, tuple(round(v, 2) for v in viewbox) if viewbox else None, limit)
    if key in _cache:
        _cache.move_to_end(key)
        return _cache[key]
    params = {"q": query, "format": "jsonv2", "addressdetails": 1, "limit": limit, "accept-language": "it"}
    if countries:
        params["countrycodes"] = countries
    if viewbox:
        w, s, e, n = viewbox
        params["viewbox"] = f"{w},{n},{e},{s}"  # preferisce la zona in vista, senza escludere il resto
    req = urllib.request.Request(f"{base_url}?{urllib.parse.urlencode(params)}", headers={"User-Agent": USER_AGENT})
    with _lock:
        wait = 1.0 - (time.monotonic() - _last_call)
        if wait > 0:
            time.sleep(wait)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (indirizzo configurato sul server)
                data = json.loads(resp.read())
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            raise GeocodeError(f"Il servizio di ricerca non risponde: {exc}") from exc
        finally:
            _last_call = time.monotonic()
    results = []
    for item in data if isinstance(data, list) else []:
        try:
            lon, lat = float(item["lon"]), float(item["lat"])
        except (KeyError, TypeError, ValueError):
            continue
        bb = item.get("boundingbox")
        bbox = [float(bb[2]), float(bb[0]), float(bb[3]), float(bb[1])] if bb and len(bb) == 4 else None
        results.append({
            "label": _label(item),
            "description": item.get("display_name"),
            "coordinates": [lon, lat],
            "bbox": bbox,
            "kind": "via" if item.get("category") == "highway" or item.get("addresstype") == "road" else
                    "civico" if (item.get("address") or {}).get("house_number") else "luogo",
        })
    _cache[key] = results
    if len(_cache) > _CACHE_SIZE:
        _cache.popitem(last=False)
    return results
