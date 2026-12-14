"""Import di civici ed edifici da file GIS (GeoJSON, GeoPackage, KML, shapefile zippato)."""

from __future__ import annotations

import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import geopandas as gpd
import shapely
import pyogrio
from shapely.geometry import MultiPolygon, Point, Polygon
from shapely.geometry.base import BaseGeometry

SUPPORTED_SUFFIXES = {".geojson", ".json", ".gpkg", ".kml", ".zip"}

# Nomi di campo comuni, confrontati in minuscolo.
ADDRESS_FIELDS = ("indirizzo", "via", "address", "toponimo", "odonimo", "addr:street", "street")
NUMBER_FIELDS = ("civico", "numero", "num_civ", "n_civico", "housenumber", "addr:housenumber", "number")
UNITS_FIELDS = ("ui", "uiu", "unita", "unità", "n_ui", "num_ui", "unita_immobiliari", "units", "abitazioni")
KIND_FIELDS = ("tipo", "tipologia", "kind", "tipo_edificio")


class ImportErrorMsg(ValueError):
    """Errore leggibile dall'utente."""


@dataclass
class ParsedBuilding:
    location: Point
    footprint: MultiPolygon | None
    address: str | None
    house_number: str | None
    units: int
    kind: str | None
    attributes: dict


@dataclass
class ParseResult:
    buildings: list[ParsedBuilding]
    skipped: int
    source_crs: str | None
    fields: list[str]
    warnings: list[str] = field(default_factory=list)


def _pick_field(columns: list[str], requested: str | None, candidates: tuple[str, ...]) -> str | None:
    if requested:
        if requested not in columns:
            raise ImportErrorMsg(f"Il campo '{requested}' non esiste nel file. Campi disponibili: {', '.join(columns)}")
        return requested
    lower = {c.lower(): c for c in columns}
    for name in candidates:
        if name in lower:
            return lower[name]
    return None


def _clean_str(value) -> str | None:
    if value is None:
        return None
    try:
        if value != value:  # NaN
            return None
    except TypeError:
        pass
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = str(value).strip()
    return text or None


def _cut(value: str | None, size: int) -> str | None:
    return value[:size] if value else value


def _to_units(value) -> int | None:
    text = _clean_str(value)
    if text is None:
        return None
    try:
        units = int(float(text.replace(",", ".")))
    except ValueError:
        return None
    return units if units >= 0 else None


def _json_safe(value):
    text_types = (str, int, float, bool)
    if value is None or isinstance(value, text_types):
        if isinstance(value, float) and value != value:
            return None
        return value
    return str(value)


def _split_geometry(geom: BaseGeometry) -> tuple[Point, MultiPolygon | None] | None:
    if not isinstance(geom, BaseGeometry) or geom.is_empty:
        return None
    # Le sagome con quota (3D, es. edifici con altezza) diventano piane.
    if geom.has_z:
        geom = shapely.force_2d(geom)
    if isinstance(geom, Point):
        return Point(geom.x, geom.y), None
    if isinstance(geom, Polygon):
        geom = MultiPolygon([geom])
    if isinstance(geom, MultiPolygon):
        if not geom.is_valid:
            geom = geom.buffer(0)
            if isinstance(geom, Polygon):
                geom = MultiPolygon([geom])
            if not isinstance(geom, MultiPolygon) or geom.is_empty:
                return None
        p = geom.representative_point()
        return Point(p.x, p.y), geom
    # Multipunti, linee e altro: usa un punto interno.
    p = geom.representative_point()
    return Point(p.x, p.y), None


def read_file(path: Path) -> gpd.GeoDataFrame:
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise ImportErrorMsg("Formato non supportato. Usa GeoJSON, GeoPackage, KML o uno shapefile in .zip")
    source = f"/vsizip/{path}" if suffix == ".zip" else str(path)
    try:
        return pyogrio.read_dataframe(source)
    except Exception as exc:  # pyogrio solleva errori diversi a seconda del driver
        raise ImportErrorMsg(f"Impossibile leggere il file: {exc}") from exc


def parse_buildings(
    gdf: gpd.GeoDataFrame,
    *,
    address_field: str | None = None,
    number_field: str | None = None,
    units_field: str | None = None,
    kind_field: str | None = None,
    default_units: int = 1,
) -> ParseResult:
    warnings: list[str] = []
    columns = [c for c in gdf.columns if c != gdf.geometry.name]

    source_crs = gdf.crs.to_string() if gdf.crs else None
    if gdf.crs is None:
        warnings.append("Il file non dichiara un sistema di riferimento: assumo WGS84 (EPSG:4326).")
        gdf = gdf.set_crs(4326)
    elif gdf.crs.to_epsg() != 4326:
        gdf = gdf.to_crs(4326)

    addr = _pick_field(columns, address_field, ADDRESS_FIELDS)
    num = _pick_field(columns, number_field, NUMBER_FIELDS)
    units_col = _pick_field(columns, units_field, UNITS_FIELDS)
    kind = _pick_field(columns, kind_field, KIND_FIELDS)
    if units_col is None:
        warnings.append(f"Nessun campo per le unità immobiliari: uso {default_units} per ogni edificio.")

    buildings: list[ParsedBuilding] = []
    skipped = 0
    bad_units = 0
    for _, row in gdf.iterrows():
        parts = _split_geometry(row.geometry)
        if parts is None:
            skipped += 1
            continue
        location, footprint = parts
        units = default_units
        if units_col is not None:
            parsed = _to_units(row[units_col])
            if parsed is None:
                bad_units += 1
            else:
                units = parsed
        buildings.append(
            ParsedBuilding(
                location=location,
                footprint=footprint,
                address=_cut(_clean_str(row[addr]), 255) if addr else None,
                house_number=_cut(_clean_str(row[num]), 32) if num else None,
                units=units,
                kind=_cut(_clean_str(row[kind]), 32) if kind else None,
                attributes={c: _json_safe(row[c]) for c in columns},
            )
        )
    if skipped:
        warnings.append(f"{skipped} elementi senza geometria valida sono stati scartati.")
    if bad_units:
        warnings.append(f"{bad_units} elementi con unità immobiliari non leggibili: usato {default_units}.")
    return ParseResult(buildings, skipped, source_crs, columns, warnings)


def parse_upload(filename: str, data: bytes, **options) -> ParseResult:
    suffix = Path(filename).suffix.lower()
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / f"upload{suffix}"
        path.write_bytes(data)
        gdf = read_file(path)
    if gdf.empty:
        raise ImportErrorMsg("Il file non contiene elementi.")
    return parse_buildings(gdf, **options)
