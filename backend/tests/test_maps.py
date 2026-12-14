import io
import json

import pytest
from PIL import Image

from app.config import get_settings
from app.services import google_tiles
from tests.test_design import designed  # noqa: F401  (fixture)
from tests.test_fiber import net  # noqa: F401  (fixture)


def _png():
    buf = io.BytesIO()
    Image.new("RGB", (256, 256), (40, 90, 40)).save(buf, "PNG")
    return buf.getvalue()


@pytest.fixture
def google(monkeypatch):
    """Map Tiles API finta: registra le chiamate."""
    calls = []

    def fake(url, data=None, timeout=10):
        calls.append((url, data))
        if "createSession" in url:
            return json.dumps({"session": "SESS", "expiry": "9999999999", "tileWidth": 256, "imageFormat": "jpeg"}).encode(), {}
        if "viewport" in url:
            return json.dumps({"copyright": "Imagery ©2026 Airbus, Maxar"}).encode(), {}
        return _png(), {"Content-Type": "image/png", "Cache-Control": "private, max-age=3600"}

    monkeypatch.setattr(google_tiles, "_request", fake)
    monkeypatch.setattr(get_settings(), "google_maps_api_key", "CHIAVE")
    google_tiles.reset_session()
    yield calls
    google_tiles.reset_session()


def test_disabled_without_key(client, user_headers):
    assert client.get("/api/maps/options", headers=user_headers).json() == {"google": False}
    assert client.get("/api/maps/google/satellite/15/17600/12000", headers=user_headers).status_code == 404


def test_tiles_and_attribution(client, user_headers, google):
    assert client.get("/api/maps/options", headers=user_headers).json() == {"google": True}
    r = client.get("/api/maps/google/satellite/15/17600/12000", headers=user_headers)
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert r.headers["cache-control"] == "private, max-age=3600"
    r = client.get("/api/maps/google/satellite/15/17601/12000", headers=user_headers)
    sessions = [c for c in google if "createSession" in c[0]]
    assert len(sessions) == 1 and sessions[0][1]["mapType"] == "satellite" and "layerTypes" not in sessions[0][1]
    tiles = [c[0] for c in google if "2dtiles" in c[0]]
    assert tiles[0].endswith("/v1/2dtiles/15/17600/12000?session=SESS&key=CHIAVE")
    # Ibrido: sessione distinta con strade e nomi.
    assert client.get("/api/maps/google/ibrido/15/17600/12000", headers=user_headers).status_code == 200
    sessions = [c for c in google if "createSession" in c[0]]
    assert len(sessions) == 2 and sessions[1][1]["layerTypes"] == ["layerRoadmap"]
    assert client.get("/api/maps/google/stradale/15/17600/12000", headers=user_headers).status_code == 422
    a = client.get("/api/maps/google/attribution?zoom=15&north=41.5&south=41.4&east=12.95&west=12.85", headers=user_headers).json()
    assert a == {"copyright": "Imagery ©2026 Airbus, Maxar"}
    assert client.get("/api/maps/google/satellite/3/9/0", headers=user_headers).status_code == 404
    assert client.get("/api/maps/google/satellite/15/17600/12000").status_code == 401


def test_pdf_with_google_background(client, designed, google):  # noqa: F811
    opts = client.get(f"{designed['base']}/export-options", headers=designed["h"]).json()
    assert opts == {"backgrounds": ["mappa", "google", "google_ibrido", "nessuno"]}
    for sfondo in ("google", "google_ibrido"):
        r = client.get(f"{designed['base']}/export/pdf?sfondo={sfondo}", headers=designed["h"])
        assert r.status_code == 200 and r.content.startswith(b"%PDF")
    assert any(c[1] and c[1].get("layerTypes") == ["layerRoadmap"] for c in google)
    assert any("2dtiles" in c[0] for c in google) and any("viewport" in c[0] for c in google)


def test_google_background_requires_key(client, designed):  # noqa: F811
    assert client.get(f"{designed['base']}/export/pdf?sfondo=google", headers=designed["h"]).status_code == 422
