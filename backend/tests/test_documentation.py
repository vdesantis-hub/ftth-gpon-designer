import base64
import io
import zipfile

import pyogrio
from openpyxl import load_workbook
from PIL import Image

from tests.test_design import designed  # noqa: F401  (fixture)
from tests.test_export import offline_tiles  # noqa: F401  (fixture: niente rete)
from tests.test_fiber import T1, net  # noqa: F401  (fixture)


def _box(center, d=0.0006):
    x, y = center
    return {"type": "Polygon", "coordinates": [[[x - d, y - d], [x + d, y - d], [x + d, y + d], [x - d, y + d], [x - d, y - d]]]}


def _logo():
    buf = io.BytesIO()
    Image.new("RGB", (120, 60), (217, 72, 15)).save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def _doc(client, data, body, expected=200):
    r = client.post(f"{data['base']}/documentazione", json=body, headers=data["h"])
    assert r.status_code == expected, r.text
    return r


def test_area_pdf_with_header(client, designed):  # noqa: F811
    r = _doc(client, designed, {
        "area": _box(T1),
        "header": {"azienda": "Rete Fibra Srl", "titolo": "Area nord", "sottotitolo": "Latina", "redatto_da": "V.", "revisione": "A",
                   "logo": _logo()},
        "sfondo": "nessuno",
    })
    assert r.content.startswith(b"%PDF")
    assert 'filename="area_nord.pdf"' in r.headers["content-disposition"]
    # Tavola + una pagina per distinta, edifici, giunzioni e controlli.
    assert r.content.count(b"/Type /Page\n") + r.content.count(b"/Type /Page ") >= 5


def test_area_zip_contains_only_area(client, designed, tmp_path):  # noqa: F811
    r = _doc(client, designed, {"area": _box(T1), "header": {"titolo": "Nord"}, "formato": "zip", "sfondo": "nessuno"})
    with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
        names = set(zf.namelist())
        assert names == {"nord.pdf", "nord_distinta.xlsx", "nord.dxf", "nord.gpkg"}
        zf.extractall(tmp_path)
    edifici = pyogrio.read_dataframe(tmp_path / "nord.gpkg", layer="edifici")
    assert list(edifici["indirizzo"]) == ["Via Uno"]
    nodi = set(pyogrio.read_dataframe(tmp_path / "nord.gpkg", layer="nodi")["codice"])
    assert nodi == {"PTE-001"}
    wb = load_workbook(tmp_path / "nord_distinta.xlsx")
    assert wb.sheetnames == ["Distinta materiali", "Edifici", "Giunzioni", "ODF", "Controlli"]
    bom = {row[1]: row[2] for row in wb["Distinta materiali"].iter_rows(min_row=2, values_only=True)}
    assert bom.get("PTE") == 1 and "POP / OLT" not in bom
    # Nel progetto intero ci sono anche POP e armadio.
    r = _doc(client, designed, {"formato": "zip", "sfondo": "nessuno"})
    with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
        assert "progetto_fibra.pdf" in zf.namelist() or any(n.endswith(".pdf") for n in zf.namelist())


def test_errors(client, designed):  # noqa: F811
    bad = {"type": "Polygon", "coordinates": [[[12.9, 41.46], [12.91, 41.46]]]}
    assert "tre vertici" in _doc(client, designed, {"area": bad}, 422).json()["detail"]
    assert _doc(client, designed, {"sections": []}, 422).status_code == 422
    assert _doc(client, designed, {"header": {"logo": "non-un-immagine!"}, "sfondo": "nessuno"}, 422).status_code == 422
    # Un logo che non è un'immagine leggibile ma è base64 valido non blocca la stampa.
    ok = _doc(client, designed, {"header": {"logo": base64.b64encode(b"ciao").decode()}, "sections": ["distinta"], "sfondo": "nessuno"})
    assert ok.content.startswith(b"%PDF")
