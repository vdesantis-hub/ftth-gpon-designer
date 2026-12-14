import json
import urllib.parse

import pytest

from app.services import wfs

CAPS_110 = b"""<?xml version="1.0" encoding="UTF-8"?>
<wfs:WFS_Capabilities version="1.0.0" xmlns="http://www.opengis.net/wfs" xmlns:wfs="http://www.opengis.net/wfs">
  <FeatureTypeList>
    <FeatureType><Name>DIPPC:100_Edifici_Volumi_2020</Name><Title>100_Edifici_Volumi_2020</Title><SRS>EPSG:7792</SRS></FeatureType>
    <FeatureType><Name>DIPMOB:Semafori</Name><Title>Semafori</Title><SRS>EPSG:4326</SRS></FeatureType>
  </FeatureTypeList>
</wfs:WFS_Capabilities>"""

CAPS_200 = b"""<wfs:WFS_Capabilities xmlns:wfs="http://www.opengis.net/wfs/2.0" version="2.0.0">
  <wfs:FeatureTypeList><wfs:FeatureType><wfs:Name>A:b</wfs:Name><wfs:Title>Strato B</wfs:Title>
  <wfs:DefaultCRS>urn:ogc:def:crs:EPSG::3004</wfs:DefaultCRS></wfs:FeatureType></wfs:FeatureTypeList></wfs:WFS_Capabilities>"""

EDIFICI = {
    "type": "FeatureCollection",
    "features": [
        {
            "type": "Feature",
            "id": "e.1",
            "geometry": {"type": "Polygon", "coordinates": [[[12.49, 41.89], [12.4902, 41.89], [12.4902, 41.8902], [12.49, 41.8902], [12.49, 41.89]]]},
            "properties": {"indirizzo": "Via del Corso", "civico": "1", "ui": 12, "data": "2020-01-01"},
        },
        {
            "type": "Feature",
            "id": "e.3",
            "geometry": {"type": "MultiPolygon", "coordinates": [[[[12.492, 41.89, 20.5], [12.4922, 41.89, 20.5], [12.4922, 41.8902, 20.5], [12.492, 41.8902, 20.5], [12.492, 41.89, 20.5]]]]},
            "properties": {"indirizzo": "Via " + "lunghissima " * 40, "civico": "1234567890" * 5, "ui": 3, "data": None},
        },
        {"type": "Feature", "id": "e.2", "geometry": {"type": "Point", "coordinates": [12.491, 41.891]}, "properties": {"indirizzo": "Via del Corso", "civico": "3", "ui": None, "data": None}},
    ],
    "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::4326"}},
}


@pytest.fixture
def fake_wfs(monkeypatch):
    calls = []

    def fake(url, params, timeout):
        calls.append((url, params))
        if params["request"] == "GetCapabilities":
            return CAPS_110
        if params["typeName"] == "VUOTO":
            return json.dumps({"type": "FeatureCollection", "features": []}).encode()
        if params["typeName"] == "ERRORE":
            return b"<ServiceExceptionReport>no</ServiceExceptionReport>"
        return json.dumps(EDIFICI).encode()

    monkeypatch.setattr(wfs, "_get", fake)
    wfs.clear_cache()
    yield calls
    wfs.clear_cache()


def test_parse_servers_and_capabilities():
    servers = wfs.parse_servers("Roma|https://a.it/ows; rotto ; Altro|ftp://x; Due|http://b.it/wfs?map=1")
    assert [(s.id, s.name, s.url) for s in servers] == [(1, "Roma", "https://a.it/ows"), (2, "Due", "http://b.it/wfs?map=1")]
    assert wfs.parse_capabilities(CAPS_110)[1] == {"name": "DIPMOB:Semafori", "title": "Semafori", "crs": "EPSG:4326"}
    assert wfs.parse_capabilities(CAPS_200) == [{"name": "A:b", "title": "Strato B", "crs": "urn:ogc:def:crs:EPSG::3004"}]
    with pytest.raises(wfs.WfsError):
        wfs.parse_capabilities(b"non xml")


def test_servers_and_layers(client, user_headers, fake_wfs):
    servers = client.get("/api/wfs/servers", headers=user_headers).json()
    assert servers[0]["name"] == "Geoportale Roma Capitale"
    assert "geoportale.comune.roma.it" in servers[0]["url"]
    layers = client.get("/api/wfs/servers/1/layers", headers=user_headers).json()
    assert [layer["title"] for layer in layers] == ["100_Edifici_Volumi_2020", "Semafori"]
    client.get("/api/wfs/servers/1/layers", headers=user_headers)
    assert len(fake_wfs) == 1  # capabilities in cache
    assert client.get("/api/wfs/servers/9/layers", headers=user_headers).status_code == 404


def _download(client, headers, pid, **extra):
    body = {"server_id": 1, "typename": "DIPPC:100_Edifici_Volumi_2020", "title": "Edifici 2020", "bbox": [12.48, 41.88, 12.50, 41.90], **extra}
    return client.post(f"/api/projects/{pid}/wfs-download", json=body, headers=headers)


def test_download_reference_layer(client, user_headers, fake_wfs):
    pid = client.post("/api/projects", json={"name": "Roma"}, headers=user_headers).json()["id"]
    r = _download(client, user_headers, pid)
    assert r.status_code == 201, r.text
    layer = r.json()["layer"]
    assert layer["name"] == "Edifici 2020" and layer["feature_count"] == 3 and layer["source"] == "Geoportale Roma Capitale"
    params = fake_wfs[-1][1]
    assert params["srsName"] == "EPSG:4326" and params["bbox"] == "12.48,41.88,12.5,41.9,EPSG:4326"
    assert params["outputFormat"] == "application/json" and params["maxFeatures"] == 5000

    layers = client.get(f"/api/projects/{pid}/reference-layers", headers=user_headers).json()
    assert len(layers) == 1 and len(layers[0]["data"]["features"]) == 3
    assert layers[0]["data"]["features"][0]["geometry"]["type"] == "Polygon"

    lid = layer["id"]
    r = client.patch(f"/api/projects/{pid}/reference-layers/{lid}", json={"visible": False, "color": "#123456"}, headers=user_headers)
    assert r.json()["visible"] is False and r.json()["color"] == "#123456"
    assert client.patch(f"/api/projects/{pid}/reference-layers/{lid}", json={"color": "rosso"}, headers=user_headers).status_code == 422
    assert client.delete(f"/api/projects/{pid}/reference-layers/{lid}", headers=user_headers).status_code == 204
    assert client.get(f"/api/projects/{pid}/reference-layers", headers=user_headers).json() == []


def test_download_as_buildings(client, user_headers, fake_wfs):
    pid = client.post("/api/projects", json={"name": "Roma"}, headers=user_headers).json()["id"]
    r = _download(client, user_headers, pid, target="edifici", default_units=2)
    assert r.status_code == 201, r.text
    assert r.json()["result"]["imported"] == 3
    buildings = client.get(f"/api/projects/{pid}/buildings", headers=user_headers).json()["features"]
    assert sorted(b["properties"]["units"] for b in buildings) == [2, 3, 12]
    # La sagoma 3D è stata salvata piana.
    footprints = client.get(f"/api/projects/{pid}/buildings/footprints", headers=user_headers).json()["features"]
    assert len(footprints) == 2
    assert client.get(f"/api/projects/{pid}/reference-layers", headers=user_headers).json() == []


def test_download_errors(client, user_headers, fake_wfs):
    pid = client.post("/api/projects", json={"name": "Roma"}, headers=user_headers).json()["id"]
    assert _download(client, user_headers, pid, typename="VUOTO").status_code == 422
    assert _download(client, user_headers, pid, typename="ERRORE").status_code == 502
    assert _download(client, user_headers, pid, bbox=[12.0, 41.0, 13.0, 42.0]).status_code == 422  # troppo grande
    assert _download(client, user_headers, pid, bbox=[12.5, 41.88, 12.4, 41.9]).status_code == 422
    assert _download(client, user_headers, pid, server_id=5).status_code == 404


def test_url_built_for_configured_server(monkeypatch):
    seen = []

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return CAPS_110

    def fake_urlopen(req, timeout):
        seen.append(req.full_url)
        return Resp()

    monkeypatch.setattr(wfs.urllib.request, "urlopen", fake_urlopen)
    wfs.clear_cache()
    wfs.layers("https://geoportale.comune.roma.it/geoserver/ows")
    q = urllib.parse.parse_qs(urllib.parse.urlparse(seen[0]).query)
    assert q == {"service": ["WFS"], "version": ["1.0.0"], "request": ["GetCapabilities"]}
    wfs.clear_cache()
