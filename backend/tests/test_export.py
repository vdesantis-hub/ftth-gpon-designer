import io
import zipfile

import ezdxf
import pyogrio
import pytest
from PIL import Image

import app.services.basemap as basemap
from tests.test_design import designed  # noqa: F401  (fixture)
from tests.test_fiber import net  # noqa: F401  (fixture)


@pytest.fixture(autouse=True)
def offline_tiles(monkeypatch):
    """Nessuna richiesta di rete nei test: tessere finte."""
    calls = []
    monkeypatch.setattr(basemap, "fetch_tile", lambda u, t, c: calls.append(u) or _fake_tile(u, t, c))
    return calls


def _get(client, data, fmt):
    r = client.get(f"{data['base']}/export/{fmt}", headers=data["h"])
    assert r.status_code == 200, r.text
    assert "attachment" in r.headers["content-disposition"]
    return r


def test_geopackage_layers_and_fields(client, designed, tmp_path):  # noqa: F811
    path = tmp_path / "p.gpkg"
    path.write_bytes(_get(client, designed, "gpkg").content)
    names = [n for n, _ in pyogrio.list_layers(path)]
    assert names == ["edifici", "nodi", "tratte", "cavi", "collegamenti"]
    edifici = pyogrio.read_dataframe(path, layer="edifici")
    assert len(edifici) == 3 and edifici.crs.to_epsg() == 4326
    uno = edifici[edifici["indirizzo"] == "Via Uno"].iloc[0]
    assert uno["pte"] == "PTE-001" and uno["esito"] == "ok" and uno["perdita_db"] > 21
    lontana = edifici[edifici["indirizzo"] == "Via Lontana"].iloc[0]
    assert lontana["esito"] == "non assegnato"
    cavi = pyogrio.read_dataframe(path, layer="cavi")
    assert set(cavi["codice"]) == {"CV-001", "CV-002", "CV-003"}
    assert cavi.set_index("codice").loc["CV-001", "fibre_uso"] == 1
    tratte = pyogrio.read_dataframe(path, layer="tratte")
    assert len(tratte) == 4 and (tratte["posa"] == "scavo").all()
    assert len(pyogrio.read_dataframe(path, layer="collegamenti")) == 2


@pytest.mark.parametrize(("fmt", "suffix"), [("shp", ".shp"), ("geojson", ".geojson")])
def test_zip_formats(client, designed, tmp_path, fmt, suffix):  # noqa: F811
    with zipfile.ZipFile(io.BytesIO(_get(client, designed, fmt).content)) as zf:
        names = zf.namelist()
        assert {f"{n}{suffix}" for n in ("edifici", "nodi", "tratte", "cavi", "collegamenti")} <= set(names)
        if fmt == "shp":
            assert "edifici.prj" in names and "edifici.dbf" in names
        zf.extractall(tmp_path)
    nodi = pyogrio.read_dataframe(tmp_path / f"nodi{suffix}")
    assert "POP-001" in set(nodi["codice"])


def test_kml(client, designed, tmp_path):  # noqa: F811
    r = _get(client, designed, "kml")
    path = tmp_path / "p.kml"
    path.write_bytes(r.content)
    assert [n for n, _ in pyogrio.list_layers(path)] == ["edifici", "nodi", "tratte", "cavi", "collegamenti"]
    assert b"POP-001" in r.content


def test_dxf_in_utm(client, designed, tmp_path):  # noqa: F811
    path = tmp_path / "p.dxf"
    path.write_bytes(_get(client, designed, "dxf").content)
    doc = ezdxf.readfile(path)
    msp = doc.modelspace()
    assert "FTTH_TRATTE_SCAVO" in doc.layers and "FTTH_CAVI" in doc.layers
    texts = {t.dxf.text for t in msp.query("TEXT")}
    assert "POP-001" in texts and any(t.startswith("CV-001") for t in texts)
    polylines = msp.query('LWPOLYLINE[layer=="FTTH_TRATTE_SCAVO"]')
    assert len(polylines) == 4
    # Coordinate metriche UTM 33N (Lazio): est ~ 300-400 km, nord ~ 4,5 Mm.
    x, y = next(iter(polylines)).get_points("xy")[0]
    assert 200_000 < x < 800_000 and 4_000_000 < y < 5_000_000


def test_pdf(client, designed):  # noqa: F811
    r = _get(client, designed, "pdf")
    assert r.content.startswith(b"%PDF") and r.headers["content-type"] == "application/pdf"
    assert r.content.count(b"/Type /Page\n") + r.content.count(b"/Type /Page ") + r.content.count(b"/Type /Page>") >= 1


def test_empty_project_and_errors(client, user_headers):
    pid = client.post("/api/projects", json={"name": "Vuoto è"}, headers=user_headers).json()["id"]
    for fmt in ("gpkg", "shp", "geojson", "kml", "dxf", "pdf"):
        r = client.get(f"/api/projects/{pid}/export/{fmt}", headers=user_headers)
        assert r.status_code == 200, (fmt, r.text)
    assert 'filename="vuoto.pdf"' in r.headers["content-disposition"]
    assert client.get(f"/api/projects/{pid}/export/xls", headers=user_headers).status_code == 422
    assert client.get(f"/api/projects/{pid}/export/pdf").status_code == 401
    assert client.get("/api/projects/9999/export/pdf", headers=user_headers).status_code == 404


def _fake_tile(url, timeout, cache_dir):
    buf = io.BytesIO()
    Image.new("RGB", (256, 256), (200, 220, 240)).save(buf, "PNG")
    return buf.getvalue()


def test_basemap_mosaic():
    bounds = (1440000.0, 5080000.0, 1442000.0, 5082000.0)  # circa 2 km a Latina
    assert 13 <= basemap.choose_zoom(bounds, 2400) <= 17
    seen = []
    bg = basemap.build_basemap(bounds, "https://t/{z}/{x}/{y}.png", "© prova", fetch=lambda u, t, c: seen.append(u) or _fake_tile(u, t, c))
    assert bg.image.shape[2] == 3 and len(seen) <= 64
    xmin, xmax, ymin, ymax = bg.extent
    assert xmin <= bounds[0] and xmax >= bounds[2] and ymin <= bounds[1] and ymax >= bounds[3]
    assert all(u.startswith("https://t/") and "{" not in u for u in seen)


def test_pdf_backgrounds(client, designed, offline_tiles):  # noqa: F811
    calls = offline_tiles
    r = client.get(f"{designed['base']}/export/pdf?sfondo=mappa", headers=designed["h"])
    assert r.status_code == 200 and calls
    calls.clear()
    assert client.get(f"{designed['base']}/export/pdf?sfondo=nessuno", headers=designed["h"]).status_code == 200
    assert not calls
    # Senza ortofoto configurata.
    assert client.get(f"{designed['base']}/export/pdf?sfondo=ortofoto", headers=designed["h"]).status_code == 422
    assert client.get(f"{designed['base']}/export-options", headers=designed["h"]).json() == {"backgrounds": ["mappa", "nessuno"]}


def test_pdf_when_tiles_fail(client, designed, monkeypatch):  # noqa: F811
    def broken(*_):
        raise OSError("rete assente")

    monkeypatch.setattr(basemap, "fetch_tile", broken)
    r = client.get(f"{designed['base']}/export/pdf", headers=designed["h"])
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
