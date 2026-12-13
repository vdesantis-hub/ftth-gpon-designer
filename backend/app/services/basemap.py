"""Sfondo cartografico per le tavole: scarica le tessere XYZ e le unisce in un'immagine."""

from __future__ import annotations

import hashlib
import io
import math
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

TILE = 256
ORIGIN = 20037508.342789244  # metà del lato del mondo in EPSG:3857
MAX_TILES = 64
USER_AGENT = "FTTH-GPON-Designer/1.0 (applicazione interna)"


@dataclass
class Basemap:
    image: np.ndarray
    extent: tuple[float, float, float, float]  # xmin, xmax, ymin, ymax in EPSG:3857
    attribution: str


def _tile_bounds(x: int, y: int, z: int) -> tuple[float, float, float, float]:
    size = 2 * ORIGIN / 2**z
    return -ORIGIN + x * size, -ORIGIN + (x + 1) * size, ORIGIN - (y + 1) * size, ORIGIN - y * size


def _tile_index(mx: float, my: float, z: int) -> tuple[int, int]:
    n = 2**z
    x = int((mx + ORIGIN) / (2 * ORIGIN) * n)
    y = int((ORIGIN - my) / (2 * ORIGIN) * n)
    return min(max(x, 0), n - 1), min(max(y, 0), n - 1)


def choose_zoom(bounds: tuple[float, float, float, float], width_px: int) -> int:
    """Zoom con circa una tessera ogni 256 pixel di stampa, entro il limite di tessere."""
    xmin, ymin, xmax, ymax = bounds
    span = max(xmax - xmin, 1.0)
    z = int(math.log2(2 * ORIGIN * width_px / (TILE * span)))
    z = max(1, min(z, 19))
    while z > 1:
        x0, y0 = _tile_index(xmin, ymax, z)
        x1, y1 = _tile_index(xmax, ymin, z)
        if (x1 - x0 + 1) * (y1 - y0 + 1) <= MAX_TILES:
            break
        z -= 1
    return z


def fetch_tile(url: str, timeout: float, cache_dir: str | None) -> bytes:
    """Scarica una tessera, con cache su disco (anche per rispettare le regole di uso di OSM)."""
    cached = Path(cache_dir) / f"{hashlib.sha1(url.encode()).hexdigest()}.img" if cache_dir else None
    if cached and cached.exists():
        return cached.read_bytes()
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (URL da configurazione)
        data = resp.read()
    if cached:
        cached.parent.mkdir(parents=True, exist_ok=True)
        cached.write_bytes(data)
    return data


def build_basemap(
    bounds: tuple[float, float, float, float],
    template: str,
    attribution: str,
    width_px: int = 2400,
    timeout: float = 8,
    cache_dir: str | None = None,
    fetch=None,
) -> Basemap:
    """Mosaico delle tessere che coprono bounds (xmin, ymin, xmax, ymax in EPSG:3857). Solleva un'eccezione se fallisce."""
    fetch = fetch or fetch_tile
    z = choose_zoom(bounds, width_px)
    xmin, ymin, xmax, ymax = bounds
    x0, y0 = _tile_index(xmin, ymax, z)
    x1, y1 = _tile_index(xmax, ymin, z)
    tiles = [(x, y) for y in range(y0, y1 + 1) for x in range(x0, x1 + 1)]

    def load(xy: tuple[int, int]) -> Image.Image:
        x, y = xy
        url = template.replace("{z}", str(z)).replace("{x}", str(x)).replace("{y}", str(y))
        return Image.open(io.BytesIO(fetch(url, timeout, cache_dir))).convert("RGB")

    with ThreadPoolExecutor(max_workers=4) as pool:
        images = list(pool.map(load, tiles))
    mosaic = Image.new("RGB", ((x1 - x0 + 1) * TILE, (y1 - y0 + 1) * TILE), "white")
    for (x, y), img in zip(tiles, images, strict=True):
        mosaic.paste(img.resize((TILE, TILE)), ((x - x0) * TILE, (y - y0) * TILE))
    left, _, _, top = _tile_bounds(x0, y0, z)
    _, right, bottom, _ = _tile_bounds(x1, y1, z)
    return Basemap(np.asarray(mosaic), (left, right, bottom, top), attribution)
