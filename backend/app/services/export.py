"""Esportazione del progetto in formati GIS, CAD e PDF."""

from __future__ import annotations

import io
import math
import json
import tempfile
import zipfile
from collections import defaultdict
from datetime import date
from pathlib import Path

import ezdxf
import geopandas as gpd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pyogrio  # noqa: E402
from matplotlib.backends.backend_pdf import PdfPages  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from shapely.geometry import LineString, shape  # noqa: E402
from sqlalchemy import func, select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.models import Building, Cable, CableRoute, Duct, Node, Project, Route, Splitter  # noqa: E402
from app.services.fiber import cable_length, node_codes, pon_ports, used_fibers  # noqa: E402
from app.services.splices import cable_tubes  # noqa: E402

LAYER_ORDER = ("edifici", "nodi", "tratte", "cavi", "collegamenti")

# Colori condivisi con l'interfaccia web.
LAYING_COLORS = {"scavo": "#c92a2a", "minitrincea": "#e8590c", "aereo": "#2b8a3e", "esistente": "#5c7cfa"}
NODE_COLORS = {"pop": "#7048e8", "armadio": "#1c7ed6", "muffola": "#0ca678", "pte": "#f59f00", "pozzetto": "#495057", "palo": "#868e96", "ont": "#d6336c"}
STATUS_COLORS = {"ok": "#2f9e44", "fuori budget": "#e03131", "incompleto": "#f08c00", "non assegnato": "#adb5bd"}
NODE_NAMES = {"pop": "POP / OLT", "armadio": "Armadio", "muffola": "Muffola", "pte": "PTE", "pozzetto": "Pozzetto", "palo": "Palo", "ont": "ONT (cliente)"}
LAYING_NAMES = {"scavo": "Scavo", "minitrincea": "Minitrincea", "aereo": "Aereo", "esistente": "Esistente"}

# Colori ACI per i layer DXF.
DXF_LAYERS = {
    "FTTH_EDIFICI": 6,
    "FTTH_EDIFICI_TESTI": 8,
    "FTTH_NODI": 5,
    "FTTH_NODI_TESTI": 7,
    "FTTH_TRATTE_SCAVO": 1,
    "FTTH_TRATTE_MINITRINCEA": 30,
    "FTTH_TRATTE_AEREO": 3,
    "FTTH_TRATTE_ESISTENTE": 4,
    "FTTH_CAVI": 7,
    "FTTH_CAVI_TESTI": 7,
    "FTTH_COLLEGAMENTI": 8,
}


def utm_epsg(lon: float, lat: float) -> int:
    zone = int((lon + 180) // 6) + 1
    return (32600 if lat >= 0 else 32700) + zone


COLUMNS = {
    "edifici": ["id", "indirizzo", "civico", "ui", "pte_id", "pte", "drop_m", "esito", "perdita_db", "riserva_db"],
    "nodi": ["id", "tipo", "codice", "stato", "splitter", "porte_pon", "note"],
    "tratte": ["id", "posa", "stato", "lungh_m", "prof_cm", "tubi", "da", "a"],
    "cavi": ["codice", "fibre", "fibre_uso", "tipo", "stato", "lungh_m", "da", "a"],
    "collegamenti": ["edificio", "pte", "ui", "lungh_m"],
}
GEOMETRY_TYPES = {"edifici": "Point", "nodi": "Point", "tratte": "LineString", "cavi": "LineString", "collegamenti": "LineString"}


def _gdf(name: str, rows: list[dict], geoms: list) -> gpd.GeoDataFrame:
    return gpd.GeoDataFrame(rows, columns=COLUMNS[name], geometry=gpd.GeoSeries(geoms, crs=4326), crs=4326)


def build_layers(db: Session, project_id: int, paths: list[dict], area=None) -> dict[str, gpd.GeoDataFrame]:
    """Livelli del progetto in WGS84, eventualmente solo gli elementi che toccano l'area (poligono shapely WGS84).
    Nomi dei campi brevi (max 10 caratteri) per lo shapefile."""
    codes = node_codes(db, project_id)
    by_building = {p["building_id"]: p for p in paths}

    rows, geoms = [], []
    for b, geo in db.execute(
        select(Building, func.ST_AsGeoJSON(Building.location)).where(Building.project_id == project_id).order_by(Building.id)
    ):
        p = by_building.get(b.id, {})
        budget = p.get("budget") or {}
        rows.append(
            {
                "id": b.id,
                "indirizzo": b.address,
                "civico": b.house_number,
                "ui": b.units,
                "pte_id": b.pte_node_id,
                "pte": codes.get(b.pte_node_id) if b.pte_node_id else None,
                "drop_m": round(b.drop_length_m, 1) if b.drop_length_m is not None else None,
                "esito": budget.get("status", "non assegnato") if b.pte_node_id else "non assegnato",
                "perdita_db": budget.get("total_db"),
                "riserva_db": budget.get("reserve_db"),
            }
        )
        geoms.append(shape(json.loads(geo)))
    layers = {"edifici": _gdf("edifici", rows, geoms)}

    splitters = defaultdict(list)
    for s in db.scalars(select(Splitter).join(Node, Node.id == Splitter.node_id).where(Node.project_id == project_id)):
        splitters[s.node_id].append(f"1:{s.ratio} L{s.level}")
    rows, geoms = [], []
    for n, geo in db.execute(select(Node, func.ST_AsGeoJSON(Node.location)).where(Node.project_id == project_id).order_by(Node.id)):
        rows.append(
            {
                "id": n.id,
                "tipo": n.kind,
                "codice": n.code,
                "stato": n.status,
                "splitter": ", ".join(splitters[n.id]) or None,
                "porte_pon": pon_ports(n) if n.kind == "pop" else None,
                "note": n.notes,
            }
        )
        geoms.append(shape(json.loads(geo)))
    layers["nodi"] = _gdf("nodi", rows, geoms)

    ducts = defaultdict(list)
    for d in db.scalars(select(Duct).join(Route, Route.id == Duct.route_id).where(Route.project_id == project_id)):
        ducts[d.route_id].append(f"{d.quantity}x{'T' if d.kind == 'tubo' else 'MT'}{d.diameter_mm}")
    rows, geoms = [], []
    for r, geo in db.execute(select(Route, func.ST_AsGeoJSON(Route.geom)).where(Route.project_id == project_id).order_by(Route.id)):
        rows.append(
            {
                "id": r.id,
                "posa": r.laying,
                "stato": r.status,
                "lungh_m": round(r.length_m, 1),
                "prof_cm": r.depth_cm,
                "tubi": " + ".join(ducts[r.id]) or None,
                "da": codes.get(r.start_node_id) if r.start_node_id else None,
                "a": codes.get(r.end_node_id) if r.end_node_id else None,
            }
        )
        geoms.append(shape(json.loads(geo)))
    layers["tratte"] = _gdf("tratte", rows, geoms)

    rows, geoms = [], []
    for c in db.scalars(select(Cable).where(Cable.project_id == project_id).order_by(Cable.id)):
        geo = db.scalar(
            select(func.ST_AsGeoJSON(func.ST_LineMerge(func.ST_Collect(Route.geom))))
            .join(CableRoute, CableRoute.route_id == Route.id)
            .where(CableRoute.cable_id == c.id)
        )
        if not geo:
            continue
        rows.append(
            {
                "codice": c.code,
                "fibre": c.fiber_count,
                "fibre_uso": len(used_fibers(db, c.id)),
                "tipo": c.cable_type,
                "fo_tubo": c.fibers_per_tube,
                "tubetti": ", ".join(t["color"] for t in cable_tubes(c)),
                "stato": c.status,
                "lungh_m": round(cable_length(db, c), 1),
                "da": codes.get(c.start_node_id),
                "a": codes.get(c.end_node_id),
            }
        )
        geoms.append(shape(json.loads(geo)))
    layers["cavi"] = _gdf("cavi", rows, geoms)

    node_geo = {n["id"]: g for n, g in zip(layers["nodi"].to_dict("records"), layers["nodi"].geometry, strict=True)}
    rows, geoms = [], []
    for b, geom in zip(layers["edifici"].to_dict("records"), layers["edifici"].geometry, strict=True):
        pte_id = b["pte_id"]
        if pte_id is not None and pte_id in node_geo:
            rows.append({"edificio": b["id"], "pte": b["pte"], "ui": b["ui"], "lungh_m": b["drop_m"]})
            geoms.append(LineString([geom, node_geo[pte_id]]))
    layers["collegamenti"] = _gdf("collegamenti", rows, geoms)
    if area is not None:
        layers = {name: gdf[gdf.intersects(area)].reset_index(drop=True) if not gdf.empty else gdf for name, gdf in layers.items()}
    return layers


def _project_bounds(layers: dict[str, gpd.GeoDataFrame]) -> tuple[float, float] | None:
    frames = [g for g in layers.values() if not g.empty]
    if not frames:
        return None
    minx = min(g.total_bounds[0] for g in frames)
    miny = min(g.total_bounds[1] for g in frames)
    maxx = max(g.total_bounds[2] for g in frames)
    maxy = max(g.total_bounds[3] for g in frames)
    return (minx + maxx) / 2, (miny + maxy) / 2


def project_epsg(layers: dict[str, gpd.GeoDataFrame]) -> int:
    center = _project_bounds(layers)
    return utm_epsg(*center) if center else 32633


# --- formati GIS -----------------------------------------------------------


def _non_empty(layers: dict[str, gpd.GeoDataFrame]) -> list[tuple[str, gpd.GeoDataFrame]]:
    return [(name, layers[name]) for name in LAYER_ORDER]


def _write(gdf: gpd.GeoDataFrame, path: Path, name: str, **kwargs) -> None:
    """Scrive un livello; quelli vuoti mantengono tipo di geometria e campi."""
    if gdf.empty:
        kwargs["geometry_type"] = GEOMETRY_TYPES[name]
    elif name == "cavi" and kwargs.get("driver") != "KML":
        kwargs["promote_to_multi"] = True
    pyogrio.write_dataframe(gdf, path, layer=name, **kwargs)


def export_gpkg(layers) -> bytes:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "progetto.gpkg"
        for name, gdf in _non_empty(layers):
            _write(gdf, path, name, driver="GPKG")
        return path.read_bytes()


def export_kml(layers) -> bytes:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "progetto.kml"
        first = True
        for name, gdf in _non_empty(layers):
            label = gdf["codice"] if "codice" in gdf else gdf.get("indirizzo")
            out = gdf.assign(Name=label) if label is not None else gdf
            _write(out, path, name, driver="KML", append=not first)
            first = False
        return path.read_bytes()


def export_zip(layers, driver: str, suffix: str) -> bytes:
    """Un file per livello in un archivio zip (shapefile o GeoJSON)."""
    buffer = io.BytesIO()
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, gdf in _non_empty(layers):
            path = Path(tmp) / f"{name}{suffix}"
            _write(gdf, path, name, driver=driver, **({"encoding": "UTF-8"} if driver == "ESRI Shapefile" else {}))
            for f in Path(tmp).glob(f"{name}.*"):
                zf.write(f, f.name)
    return buffer.getvalue()


# --- DXF -------------------------------------------------------------------


def export_dxf(layers, project: Project) -> bytes:
    epsg = project_epsg(layers)
    doc = ezdxf.new("R2013", setup=True)
    doc.units = ezdxf.units.M
    for name, color in DXF_LAYERS.items():
        doc.layers.add(name, color=color)
    msp = doc.modelspace()
    utm = {name: gdf.to_crs(epsg) for name, gdf in layers.items()}

    for row, geom in zip(utm["tratte"].to_dict("records"), utm["tratte"].geometry, strict=True):
        msp.add_lwpolyline(list(geom.coords), dxfattribs={"layer": f"FTTH_TRATTE_{row['posa'].upper()}"})
    for row, geom in zip(utm["cavi"].to_dict("records"), utm["cavi"].geometry, strict=True):
        parts = list(geom.geoms) if geom.geom_type == "MultiLineString" else [geom]
        for part in parts:
            msp.add_lwpolyline(list(part.coords), dxfattribs={"layer": "FTTH_CAVI"})
        mid = geom.interpolate(0.5, normalized=True)
        msp.add_text(f"{row['codice']} {row['fibre']}fo", height=1.5, dxfattribs={"layer": "FTTH_CAVI_TESTI"}).set_placement((mid.x + 1.5, mid.y + 1.5))
    for geom in utm["collegamenti"].geometry:
        msp.add_line(geom.coords[0], geom.coords[-1], dxfattribs={"layer": "FTTH_COLLEGAMENTI"})
    for row, geom in zip(utm["nodi"].to_dict("records"), utm["nodi"].geometry, strict=True):
        radius = 2.5 if row["tipo"] in ("pop", "armadio") else 1.5
        msp.add_circle((geom.x, geom.y), radius, dxfattribs={"layer": "FTTH_NODI"})
        msp.add_text(row["codice"] or "", height=2, dxfattribs={"layer": "FTTH_NODI_TESTI"}).set_placement((geom.x + radius + 0.5, geom.y + radius))
    for row, geom in zip(utm["edifici"].to_dict("records"), utm["edifici"].geometry, strict=True):
        msp.add_point((geom.x, geom.y), dxfattribs={"layer": "FTTH_EDIFICI"})
        msp.add_circle((geom.x, geom.y), 0.8, dxfattribs={"layer": "FTTH_EDIFICI"})
        label = " ".join(x for x in (row["indirizzo"], row["civico"]) if x)
        msp.add_text(f"{label} ({row['ui']} UI)".strip(), height=1, dxfattribs={"layer": "FTTH_EDIFICI_TESTI"}).set_placement((geom.x + 1.2, geom.y - 0.4))

    doc.header["$PROJECTNAME"] = project.name[:255]
    stream = io.StringIO()
    doc.write(stream)
    return stream.getvalue().encode("utf-8")


# --- PDF -------------------------------------------------------------------


def _num(value: float, decimals: int = 1) -> str:
    """Numero in formato italiano: 1.234,5."""
    text = f"{value:,.{decimals}f}"
    return text.replace(",", "X").replace(".", ",").replace("X", ".")


def _scale_bar(ax, extent_m: float, factor: float = 1.0) -> None:
    """Barra di scala e nord. factor converte metri reali in unità della mappa (Web Mercator: 1/cos(lat))."""
    nice = [10, 20, 50, 100, 200, 500, 1000, 2000, 5000]
    length = next((n for n in nice if n >= extent_m / 6), nice[-1])
    x0, x1 = ax.get_xlim()
    y0, y1 = ax.get_ylim()
    bx, by = x0 + (x1 - x0) * 0.04, y0 + (y1 - y0) * 0.04
    ax.add_patch(plt.Rectangle((bx - (x1 - x0) * 0.01, by - (y1 - y0) * 0.012), length * factor + (x1 - x0) * 0.02, (y1 - y0) * 0.05,
                               facecolor="white", edgecolor="none", alpha=0.85, zorder=7))
    ax.plot([bx, bx + length * factor], [by, by], color="black", linewidth=3, solid_capstyle="butt", zorder=8)
    ax.text(bx + length * factor / 2, by + (y1 - y0) * 0.012, f"{length} m" if length < 1000 else f"{length // 1000} km", ha="center", fontsize=8, zorder=8)
    nx, ny = x1 - (x1 - x0) * 0.04, y1 - (y1 - y0) * 0.1
    ax.annotate("N", xy=(nx, ny + (y1 - y0) * 0.05), xytext=(nx, ny), ha="center", fontsize=10, fontweight="bold",
                arrowprops={"arrowstyle": "-|>", "color": "black"}, zorder=8,
                bbox={"boxstyle": "round,pad=0.2", "fc": "white", "ec": "none", "alpha": 0.85})


def _logo_image(logo: bytes | None):
    if not logo:
        return None
    try:
        from PIL import Image

        img = Image.open(io.BytesIO(logo)).convert("RGBA")
        img.thumbnail((600, 600))
        return img
    except Exception:  # noqa: BLE001  (un logo illeggibile non blocca la stampa)
        return None


def default_header(project: Project) -> dict:
    return {"azienda": "", "titolo": project.name, "sottotitolo": project.municipality or "", "redatto_da": "", "revisione": "", "note": ""}


def _page_frame(fig, header: dict, logo, page: int, total: int, section: str) -> None:
    """Intestazione e piè di pagina delle pagine A4 del fascicolo."""
    top = 0.955
    x = 0.04
    if logo is not None:
        ax = fig.add_axes([0.035, 0.915, 0.08, 0.07])
        ax.imshow(logo)
        ax.axis("off")
        x = 0.125
    fig.text(x, top, header.get("azienda") or header.get("titolo") or "", fontsize=12, fontweight="bold", va="top")
    if header.get("azienda"):
        fig.text(x, top - 0.03, header.get("titolo") or "", fontsize=9.5, va="top")
    fig.text(0.96, top, section, fontsize=12, ha="right", va="top", fontweight="bold", color="#1f2933")
    if header.get("sottotitolo"):
        fig.text(0.96, top - 0.03, header["sottotitolo"], fontsize=9, ha="right", va="top", color="#616e7c")
    fig.add_artist(Line2D([0.04, 0.96], [0.905, 0.905], color="#1f2933", linewidth=0.8))
    fig.add_artist(Line2D([0.04, 0.96], [0.05, 0.05], color="#d5dbe1", linewidth=0.6))
    left = " · ".join(
        x for x in (
            f"Redatto da {header['redatto_da']}" if header.get("redatto_da") else "",
            f"Rev. {header['revisione']}" if header.get("revisione") else "",
            date.today().strftime("%d/%m/%Y"),
        ) if x
    )
    fig.text(0.04, 0.03, left, fontsize=7.5, color="#616e7c")
    fig.text(0.96, 0.03, f"Pagina {page} di {total}", fontsize=7.5, color="#616e7c", ha="right")


def _table(ax, columns: list[str], rows: list[list], widths: list[float]) -> None:
    ax.axis("off")
    table = ax.table(cellText=rows, colLabels=columns, loc="upper left", colWidths=widths, cellLoc="left")
    table.auto_set_font_size(False)
    table.set_fontsize(7.5)
    table.scale(1, 1.25)
    for (row, _col), cell in table.get_celld().items():
        cell.set_edgecolor("#d5dbe1")
        cell.PAD = 0.03
        if row == 0:
            cell.set_facecolor("#1f2933")
            cell.get_text().set_color("white")
            cell.get_text().set_fontweight("bold")


def _chunks(rows: list, size: int) -> list[list]:
    return [rows[i : i + size] for i in range(0, len(rows), size)] or [[]]


def _plan_page(fig, layers, project: Project, header: dict, logo, rules: dict, budget_summary: dict, bom: list[dict],
               basemap, area, page: int, total: int) -> None:
    """Tavola A3: planimetria a sinistra, legenda e cartiglio a destra."""
    # La planimetria è in Web Mercator, come le tessere di sfondo; la scala tiene conto della latitudine.
    merc = {name: gdf.to_crs(3857) for name, gdf in layers.items()}
    area_merc = gpd.GeoSeries([area], crs=4326).to_crs(3857) if area is not None else None
    center = (area.centroid.x, area.centroid.y) if area is not None else _project_bounds(layers)
    factor = 1 / math.cos(math.radians(center[1])) if center else 1.0
    background_note = None
    ax = fig.add_axes([0.03, 0.04, 0.72, 0.92])
    ax.set_aspect("equal")
    ax.set_xticks([])
    ax.set_yticks([])
    if not merc["collegamenti"].empty:
        merc["collegamenti"].plot(ax=ax, color="#868e96", linewidth=0.5, linestyle="--", zorder=1)
    for laying, color in LAYING_COLORS.items():
        sub = merc["tratte"][merc["tratte"]["posa"] == laying] if not merc["tratte"].empty else merc["tratte"]
        if not sub.empty:
            sub.plot(ax=ax, color=color, linewidth=3, linestyle="--" if laying == "aereo" else "-", zorder=2)
    if not merc["cavi"].empty:
        merc["cavi"].plot(ax=ax, color="#212529", linewidth=0.9, zorder=3)
    if not merc["edifici"].empty:
        colors = merc["edifici"]["esito"].map(STATUS_COLORS).fillna(STATUS_COLORS["non assegnato"])
        merc["edifici"].plot(ax=ax, color=colors, markersize=14, edgecolor="white", linewidth=0.4, zorder=4)
    for kind, color in NODE_COLORS.items():
        sub = merc["nodi"][merc["nodi"]["tipo"] == kind] if not merc["nodi"].empty else merc["nodi"]
        if not sub.empty:
            sub.plot(ax=ax, color=color, markersize=70 if kind in ("pop", "armadio") else 40, edgecolor="white", linewidth=1, zorder=5)
            for row, geom in zip(sub.to_dict("records"), sub.geometry, strict=True):
                ax.annotate(row["codice"], (geom.x, geom.y), xytext=(5, 5), textcoords="offset points", fontsize=7, zorder=6,
                            bbox={"boxstyle": "round,pad=0.15", "fc": "white", "ec": "none", "alpha": 0.8})
    if area_merc is not None:
        area_merc.boundary.plot(ax=ax, color="#d9480f", linewidth=1.6, linestyle=(0, (6, 3)), zorder=7)
        bounds = [tuple(area_merc.total_bounds)]
    else:
        bounds = [tuple(g.total_bounds) for g in merc.values() if not g.empty]
    if bounds:
        minx = min(b[0] for b in bounds)
        miny = min(b[1] for b in bounds)
        maxx = max(b[2] for b in bounds)
        maxy = max(b[3] for b in bounds)
        pad = max(maxx - minx, maxy - miny, 50 * factor) * 0.06
        limits = (minx - pad, miny - pad, maxx + pad, maxy + pad)
        if basemap is not None:
            try:
                bg = basemap(limits)
                ax.imshow(bg.image, extent=bg.extent, interpolation="bilinear", zorder=0, alpha=0.75)
                background_note = bg.attribution
            except Exception:  # noqa: BLE001  (lo sfondo è facoltativo: la tavola esce comunque)
                background_note = "Sfondo cartografico non disponibile"
        ax.set_xlim(limits[0], limits[2])
        ax.set_ylim(limits[1], limits[3])
        _scale_bar(ax, max(maxx - minx, maxy - miny) / factor, factor)
        if background_note:
            ax.text(0.995, 0.005, background_note, transform=ax.transAxes, ha="right", va="bottom", fontsize=6.5, zorder=8,
                    bbox={"boxstyle": "square,pad=0.2", "fc": "white", "ec": "none", "alpha": 0.8})
    else:
        ax.text(0.5, 0.5, "Progetto vuoto", transform=ax.transAxes, ha="center")
    ax.set_xlabel("")
    ax.set_ylabel("")

    legend = [Line2D([], [], color=c, linewidth=3, linestyle="--" if k == "aereo" else "-", label=f"Tratta {LAYING_NAMES[k].lower()}") for k, c in LAYING_COLORS.items()]
    legend.append(Line2D([], [], color="#212529", linewidth=1, label="Cavo ottico"))
    legend += [Line2D([], [], marker="o", linestyle="", color=c, markersize=8, label=NODE_NAMES[k]) for k, c in NODE_COLORS.items()]
    legend += [Line2D([], [], marker="o", linestyle="", color=STATUS_COLORS[k], markersize=6, label=f"Edificio: {k}") for k in STATUS_COLORS]
    legend.append(Line2D([], [], color="#868e96", linestyle="--", linewidth=0.8, label="Collegamento edificio-PTE"))
    if area is not None:
        legend.append(Line2D([], [], color="#d9480f", linestyle="--", linewidth=1.6, label="Area documentata"))
    fig.legend(handles=legend, loc="upper left", bbox_to_anchor=(0.77, 0.96), fontsize=8, frameon=False, title="Legenda", title_fontsize=10, alignment="left")

    totals = {r["item"]: r for r in bom if r["category"] in ("Infrastruttura", "Cavi ottici")}
    lines = [
        ("Titolo", header.get("titolo") or project.name),
        ("Area / località", header.get("sottotitolo") or "—"),
        ("Redatto da", header.get("redatto_da") or "—"),
        ("Revisione", header.get("revisione") or "—"),
        ("Data", date.today().strftime("%d/%m/%Y")),
        ("Progetto", project.name),
        ("Riferimento", "WGS84 / Web Mercator (EPSG:3857)"),
        ("Classe OLT", f"{rules['olt_class']} · {_num(rules['budget_db'])} dB"),
        ("Edifici entro budget", str(budget_summary.get("ok", 0))),
        ("Fuori budget", str(budget_summary.get("fuori_budget", 0))),
        ("Incompleti / senza PTE", str(budget_summary.get("incompleti", 0))),
    ] + [(k, f"{_num(v['quantity'], 0)} m") for k, v in list(totals.items())[:5]]
    tb = fig.add_axes([0.77, 0.04, 0.21, 0.42])
    tb.axis("off")
    tb.add_patch(plt.Rectangle((0, 0), 1, 1, fill=False, linewidth=1.2, transform=tb.transAxes))
    title_x = 0.04
    if logo is not None:
        lax = fig.add_axes([0.775, 0.395, 0.07, 0.058])
        lax.imshow(logo)
        lax.axis("off")
        title_x = 0.3
    tb.text(title_x, 0.965, (header.get("azienda") or "FTTH GPON Designer")[:34], fontsize=11, fontweight="bold", va="top", transform=tb.transAxes)
    step = 0.82 / max(len(lines), 1)
    for i, (k, v) in enumerate(lines):
        y = 0.86 - i * step
        tb.text(0.04, y, k, fontsize=7.5, color="#616e7c", va="top", transform=tb.transAxes)
        tb.text(0.96, y, str(v)[:42], fontsize=7.5, ha="right", va="top", transform=tb.transAxes)
    tb.text(0.96, 0.02, f"Tavola · pagina {page} di {total}", fontsize=7, ha="right", va="bottom", color="#616e7c", transform=tb.transAxes)
    if header.get("note"):
        fig.text(0.77, 0.02, str(header["note"])[:120], fontsize=7, color="#616e7c")


SECTIONS = ("tavola", "distinta", "edifici", "giunzioni", "controlli")


def export_pdf(layers, project: Project, bom: list[dict], budget_summary: dict, rules: dict, basemap=None, *,
               header: dict | None = None, area=None, sections=("tavola", "distinta"),
               splice_rows: list[list] | None = None, odf_rows: list[list] | None = None,
               checks: list[dict] | None = None) -> bytes:
    """Tavola PDF o fascicolo completo.

    basemap: funzione (xmin, ymin, xmax, ymax in EPSG:3857) -> Basemap, oppure None senza sfondo.
    header: azienda, titolo, sottotitolo, redatto_da, revisione, note, logo (bytes).
    area: poligono shapely in WGS84 da evidenziare e inquadrare.
    sections: sottoinsieme ordinato di SECTIONS.
    """
    header = {**default_header(project), **{k: v for k, v in (header or {}).items() if v}}
    logo = _logo_image(header.get("logo"))
    a4 = (11.69, 8.27)
    pages: list[tuple[tuple[float, float], callable]] = []

    if "tavola" in sections:
        pages.append(((16.54, 11.69), lambda fig, n, t: _plan_page(fig, layers, project, header, logo, rules, budget_summary, bom, basemap, area, n, t)))

    def table_pages(section: str, columns, widths, rows, size=30):
        for chunk in _chunks(rows, size):
            def draw(fig, n, t, chunk=chunk):
                _page_frame(fig, header, logo, n, t, section)
                ax = fig.add_axes([0.04, 0.07, 0.92, 0.82])
                _table(ax, columns, chunk or [["—"] + [""] * (len(columns) - 1)], widths)
            pages.append((a4, draw))

    if "distinta" in sections:
        rows = [[r["category"], r["item"], _num(r["quantity"], 1 if r["unit"] == "m" else 0), r["unit"]] for r in bom]
        table_pages("Distinta materiali", ["Categoria", "Voce", "Quantità", "Unità"], [0.22, 0.5, 0.16, 0.08], rows)
    if "edifici" in sections:
        def val(v, fmt=None):
            if v is None or (isinstance(v, float) and math.isnan(v)):
                return "—"
            return fmt(v) if fmt else str(v)

        rows = []
        for r in layers["edifici"].to_dict("records"):
            assigned = r["esito"] != "non assegnato"
            rows.append([
                val(r["indirizzo"]) if val(r["indirizzo"]) != "—" else f"Edificio {r['id']}", val(r["civico"]), val(r["ui"], lambda v: str(int(v))),
                val(r["pte"]), val(r["drop_m"], lambda v: _num(v, 0)), r["esito"],
                val(r["perdita_db"], lambda v: _num(v, 2)) if assigned else "—",
                val(r["riserva_db"], lambda v: _num(v, 2)) if assigned else "—",
            ])
        table_pages("Edifici e budget ottico", ["Indirizzo", "Civico", "UI", "PTE", "Drop (m)", "Esito", "Perdita (dB)", "Riserva (dB)"],
                    [0.3, 0.07, 0.05, 0.1, 0.09, 0.14, 0.1, 0.1], rows)
    if "giunzioni" in sections:
        table_pages("Piani di giunzione",
                    ["Nodo", "Cart.", "Pos.", "Cavo A", "Verso", "Tubetto A", "Fibra A", "Cavo B", "Verso", "Tubetto B", "Fibra B", "Tipo", "Note"],
                    [0.07, 0.04, 0.04, 0.07, 0.07, 0.08, 0.09, 0.07, 0.07, 0.08, 0.09, 0.07, 0.15],
                    [[str(c)[:30] if c is not None else "" for c in r] for r in (splice_rows or [])])
        if odf_rows:
            table_pages("ODF", ["Nodo", "ODF", "Porta", "Cavo", "Verso", "Tubetto", "Fibra", "Bretella verso", "Note"],
                        [0.08, 0.14, 0.05, 0.08, 0.08, 0.1, 0.11, 0.2, 0.12],
                        [[str(c)[:40] if c is not None else "" for c in r] for r in odf_rows])
    if "controlli" in sections:
        severity = {"error": "Errore", "warning": "Avviso"}
        table_pages("Controlli", ["Gravità", "Descrizione"], [0.12, 0.84],
                    [[severity.get(c["severity"], c["severity"]), c["message"]] for c in (checks or [])])

    buffer = io.BytesIO()
    with PdfPages(buffer) as pdf:
        total = len(pages)
        for n, (size, draw) in enumerate(pages, start=1):
            fig = plt.figure(figsize=size)
            draw(fig, n, total)
            pdf.savefig(fig)
            plt.close(fig)
    return buffer.getvalue()
