import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

import pytest

from app.config import get_settings
from app.services import geocode

CALLS = []


class Fake(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        q = parse_qs(urlparse(self.path).query)
        CALLS.append((q, self.headers.get("User-Agent")))
        body = [
            {"lat": "41.9", "lon": "12.5", "display_name": "Via Appia Nuova, Roma, Lazio, Italia", "category": "highway",
             "addresstype": "road", "boundingbox": ["41.85", "41.91", "12.49", "12.6"],
             "address": {"road": "Via Appia Nuova", "city": "Roma"}},
            {"lat": "41.88", "lon": "12.52", "display_name": "10, Via Appia Nuova, Roma", "category": "place",
             "address": {"road": "Via Appia Nuova", "house_number": "10", "city": "Roma"}},
        ]
        data = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


@pytest.fixture
def fake_geocoder(monkeypatch):
    server = HTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(get_settings(), "geocoder_url", f"http://127.0.0.1:{server.server_port}/search")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    geocode._cache.clear()
    CALLS.clear()
    yield
    server.shutdown()


def test_search_project_addresses_then_osm(client, user_headers, fake_geocoder):
    pid = client.post("/api/projects", json={"name": "Ricerca"}, headers=user_headers).json()["id"]
    geojson = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [12.51, 41.89]},
         "properties": {"indirizzo": "Via Appia Nuova", "civico": "12"}},
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [12.52, 41.88]},
         "properties": {"indirizzo": "Via Tuscolana", "civico": "3"}},
    ]}
    files = {"file": ("civici.geojson", json.dumps(geojson), "application/geo+json")}
    r = client.post(f"/api/projects/{pid}/buildings/import", files=files, headers=user_headers)
    assert r.status_code in (200, 201), r.text

    r = client.get("/api/maps/search", params={"q": "appia 12", "project_id": pid, "bbox": "12.4,41.8,12.6,42"}, headers=user_headers)
    assert r.status_code == 200, r.text
    results = r.json()["results"]
    assert results[0]["kind"] == "progetto" and results[0]["label"] == "Via Appia Nuova 12"
    assert results[0]["coordinates"] == pytest.approx([12.51, 41.89])
    assert results[1]["label"] == "Via Appia Nuova, Roma" and results[1]["kind"] == "via"
    assert results[1]["bbox"] == [12.49, 41.85, 12.6, 41.91]
    assert results[2]["label"] == "Via Appia Nuova 10, Roma" and results[2]["kind"] == "civico"
    params, agent = CALLS[0]
    assert params["countrycodes"] == ["it"] and params["viewbox"] == ["12.4,42.0,12.6,41.8"] and "FTTH-GPON-Designer" in agent

    # La stessa ricerca non torna al servizio.
    client.get("/api/maps/search", params={"q": "appia 12", "project_id": pid, "bbox": "12.4,41.8,12.6,42"}, headers=user_headers)
    assert len(CALLS) == 1
    assert client.get("/api/maps/search", params={"q": "a"}, headers=user_headers).status_code == 422


def test_search_service_down(client, user_headers, monkeypatch):
    monkeypatch.setattr(get_settings(), "geocoder_url", "http://127.0.0.1:9/search")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    geocode._cache.clear()
    r = client.get("/api/maps/search", params={"q": "via roma"}, headers=user_headers)
    assert r.status_code == 200 and r.json()["results"] == [] and "non risponde" in r.json()["warning"]
