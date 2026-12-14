"""Satellite di Google tramite la Map Tiles API (tessere 2D).

La chiave resta sul server: il browser chiede le tessere all'app, che le inoltra a Google.
Le tessere non vengono salvate su disco, come chiedono le regole d'uso di Google.
"""

from __future__ import annotations

import json
import threading
import time
import urllib.parse
import urllib.request

API = "https://tile.googleapis.com"
USER_AGENT = "FTTH-GPON-Designer/1.0"
DEFAULT_COPYRIGHT = "Dati cartografici e immagini © Google"


class GoogleTilesError(RuntimeError):
    pass


_lock = threading.Lock()
_sessions: dict[tuple[str, str], dict] = {}

# "satellite": solo immagini; "ibrido": immagini con strade e nomi (layerRoadmap).
STYLES = {
    "satellite": {"mapType": "satellite"},
    "ibrido": {"mapType": "satellite", "layerTypes": ["layerRoadmap"]},
}


def _request(url: str, data: dict | None = None, timeout: float = 10) -> tuple[bytes, dict]:
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, headers={"User-Agent": USER_AGENT, **({"Content-Type": "application/json"} if body else {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (URL fisso di Google)
            return resp.read(), dict(resp.headers)
    except urllib.error.HTTPError as exc:
        detail = exc.read()[:300].decode(errors="replace")
        raise GoogleTilesError(f"Google ha risposto {exc.code}: {detail}") from exc
    except OSError as exc:
        raise GoogleTilesError(f"Google non raggiungibile: {exc}") from exc


def session(key: str, style: str = "satellite") -> str:
    """Token di sessione per lo stile richiesto, riusato fino a un'ora prima della scadenza."""
    with _lock:
        cached = _sessions.get((key, style))
        if cached and cached["expiry"] - 3600 > time.time():
            return cached["token"]
        raw, _ = _request(
            f"{API}/v1/createSession?key={urllib.parse.quote(key)}",
            {**STYLES[style], "language": "it-IT", "region": "IT"},
        )
        data = json.loads(raw)
        _sessions[(key, style)] = {"token": data["session"], "expiry": float(data.get("expiry", time.time() + 86400))}
        return data["session"]


def reset_session() -> None:
    with _lock:
        _sessions.clear()


def tile_template(key: str, style: str = "satellite") -> str:
    """Modello di URL {z}/{x}/{y} con sessione e chiave (solo per l'uso sul server)."""
    return f"{API}/v1/2dtiles/{{z}}/{{x}}/{{y}}?session={session(key, style)}&key={urllib.parse.quote(key)}"


def tile(key: str, z: int, x: int, y: int, style: str = "satellite") -> tuple[bytes, dict]:
    url = tile_template(key, style).replace("{z}", str(z)).replace("{x}", str(x)).replace("{y}", str(y))
    return _request(url)


def fetch_tile(url: str, timeout: float, cache_dir: str | None = None) -> bytes:
    """Per il mosaico delle tavole: scarica senza mai salvare su disco."""
    return _request(url, timeout=timeout)[0]


def copyright_text(
    key: str, zoom: int, north: float, south: float, east: float, west: float, style: str = "satellite"
) -> str:
    """Attribuzione da mostrare per l'area visibile."""
    params = urllib.parse.urlencode(
        {"session": session(key, style), "key": key, "zoom": zoom, "north": north, "south": south, "east": east, "west": west}
    )
    try:
        raw, _ = _request(f"{API}/tile/v1/viewport?{params}")
        return json.loads(raw).get("copyright") or DEFAULT_COPYRIGHT
    except (GoogleTilesError, ValueError):
        return DEFAULT_COPYRIGHT
