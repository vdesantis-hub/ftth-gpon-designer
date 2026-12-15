import io

import pytest
from PIL import Image

from app.config import get_settings
from app.services import esri_tiles
from tests.test_design import designed  # noqa: F401  (fixture)
from tests.test_fiber import net  # noqa: F401  (fixture)


def _img(size, color, fmt):
    buf = io.BytesIO()
    Image.new("RGBA" if fmt == "PNG" else "RGB", (size, size), color).save(buf, fmt)
    return buf.getvalue()


@pytest.fixture
def esri(monkeypatch):
    """Servizi Esri finti: immagini verdi da 256, nomi da 512 metà bianchi opachi e metà trasparenti."""
    calls = []

    def fake(url, key, timeout=10):
        calls.append(url)
        if "World_Imagery" in url:
            return _img(256, (40, 90, 40), "JPEG"), {"Content-Type": "image/jpeg"}
        labels = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
        labels.paste((255, 255, 255, 255), (0, 0, 256, 256))  # solo il quarto in alto a sinistra
        buf = io.BytesIO()
        labels.save(buf, "PNG")
        return buf.getvalue(), {"Content-Type": "image/png"}

    monkeypatch.setattr(esri_tiles, "_request", fake)
    monkeypatch.setattr(get_settings(), "esri_api_key", "CHIAVE")
    esri_tiles._labels_cache.clear()
    esri_tiles._static_failed_at = 0.0
    yield calls
    esri_tiles._labels_cache.clear()
    esri_tiles._static_failed_at = 0.0


def test_disabled_without_key(client, user_headers):
    assert client.get("/api/maps/options", headers=user_headers).json()["esri"] is False
    assert client.get("/api/maps/esri/satellite/15/17600/12000", headers=user_headers).status_code == 404


def test_satellite_and_hybrid_tiles(client, user_headers, esri):
    assert client.get("/api/maps/options", headers=user_headers).json()["esri"] is True
    r = client.get("/api/maps/esri/satellite/15/17600/12000", headers=user_headers)
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    assert esri[-1].endswith("/World_Imagery/MapServer/tile/15/12000/17600")  # ordine z/y/x
    # Ibrido: la tessera 15/17600/12000 è il quarto in alto a sinistra della tessera da 512 al livello 14.
    r = client.get("/api/maps/esri/ibrido/15/17600/12000", headers=user_headers)
    assert r.status_code == 200
    assert any(u.endswith("/arcgis/imagery/labels/static/tile/14/6000/8800") for u in esri)
    assert Image.open(io.BytesIO(r.content)).getpixel((128, 128))[0] > 240  # nomi bianchi sopra
    r = client.get("/api/maps/esri/ibrido/15/17601/12000", headers=user_headers)
    assert Image.open(io.BytesIO(r.content)).getpixel((128, 128))[1] < 120  # qui solo immagini
    assert sum("labels" in u for u in esri) == 1  # la tessera dei nomi si riusa
    assert client.get("/api/maps/esri/stradale/15/17600/12000", headers=user_headers).status_code == 422
    assert client.get("/api/maps/esri/satellite/3/9/0", headers=user_headers).status_code == 404
    assert client.get("/api/maps/esri/satellite/15/17600/12000").status_code == 401


def test_error_is_reported(client, user_headers, monkeypatch):
    monkeypatch.setattr(get_settings(), "esri_api_key", "CHIAVE")

    def refuse(url, key, timeout=10):
        raise esri_tiles.EsriTilesError("Esri ha risposto 498: Invalid token")

    monkeypatch.setattr(esri_tiles, "_request", refuse)
    r = client.get("/api/maps/esri/satellite/15/17600/12000", headers=user_headers)
    assert r.status_code == 502 and "Invalid token" in r.json()["detail"]


def test_pdf_with_esri_background(client, designed, esri):  # noqa: F811
    opts = client.get(f"{designed['base']}/export-options", headers=designed["h"]).json()
    assert opts == {"backgrounds": ["mappa", "esri", "esri_ibrido", "nessuno"]}
    for sfondo in ("esri", "esri_ibrido"):
        r = client.get(f"{designed['base']}/export/pdf?sfondo={sfondo}", headers=designed["h"])
        assert r.status_code == 200 and r.content.startswith(b"%PDF")
    assert any("labels" in u for u in esri)


def test_esri_background_requires_key(client, designed):  # noqa: F811
    assert client.get(f"{designed['base']}/export/pdf?sfondo=esri", headers=designed["h"]).status_code == 422


def test_hybrid_uses_public_labels_when_static_refused(client, user_headers, esri, monkeypatch):
    real = esri_tiles._request
    seen = []

    def static_refused(url, key, timeout=10):
        seen.append((url, key))
        if "static-map-tiles" in url:
            raise esri_tiles.EsriTilesError("Esri ha risposto 401: Token Invalid")
        if "server.arcgisonline.com" in url:
            layer = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
            layer.paste((255, 255, 255, 255), (100, 100, 156, 156))
            buf = io.BytesIO()
            layer.save(buf, "PNG")
            return buf.getvalue(), {"Content-Type": "image/png"}
        return real(url, key, timeout)

    monkeypatch.setattr(esri_tiles, "_request", static_refused)
    for x in (17600, 17601):
        r = client.get(f"/api/maps/esri/ibrido/15/{x}/12000", headers=user_headers)
        assert r.status_code == 200
        assert Image.open(io.BytesIO(r.content)).getpixel((128, 128))[0] > 240  # nomi dagli strati pubblici
    legacy = [(u, k) for u, k in seen if "server.arcgisonline.com" in u]
    assert legacy and all(k is None for _, k in legacy)  # la chiave non va ai servizi pubblici
    assert legacy[0][0].endswith("/Reference/World_Transportation/MapServer/tile/15/12000/17600")
    assert sum("static-map-tiles" in u for u, _ in seen) == 1  # dopo il rifiuto non si riprova subito


def test_hybrid_falls_back_to_imagery_without_labels(client, user_headers, esri, monkeypatch):
    real = esri_tiles._request

    def no_labels(url, key, timeout=10):
        if "static-map-tiles" in url or "server.arcgisonline.com" in url:
            raise esri_tiles.EsriTilesError("Esri non raggiungibile")
        return real(url, key, timeout)

    monkeypatch.setattr(esri_tiles, "_request", no_labels)
    r = client.get("/api/maps/esri/ibrido/15/17600/12000", headers=user_headers)
    assert r.status_code == 200
    assert Image.open(io.BytesIO(r.content)).getpixel((128, 128))[1] < 120  # solo immagini


def test_labels_tile_for_browser(client, user_headers, esri):
    r = client.get("/api/maps/esri/labels/15/17600/12000", headers=user_headers)
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    img = Image.open(io.BytesIO(r.content))
    assert img.mode == "RGBA" and img.getpixel((128, 128))[3] == 255
    r = client.get("/api/maps/esri/labels/15/17601/12000", headers=user_headers)
    assert Image.open(io.BytesIO(r.content)).getpixel((128, 128))[3] == 0  # trasparente dove non ci sono nomi
    assert client.get("/api/maps/esri/labels/15/17600/12000").status_code == 401
