import json
import math
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app.config import get_settings
from app.services import road_routing

REQUESTS = []
# Strada a "L": verso est lungo y=41.9, poi verso nord lungo x=12.502.
ROAD = [[12.5, 41.9], [12.501, 41.9], [12.502, 41.9], [12.502, 41.901]]


class Fake(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        REQUESTS.append(self.path)
        body = {"code": "Ok", "routes": [{"geometry": {"type": "LineString", "coordinates": ROAD}}]}
        data = json.dumps(body).encode()
        self.send_response(200)
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


@pytest.fixture
def fake_router(monkeypatch):
    server = HTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(get_settings(), "router_url", f"http://127.0.0.1:{server.server_port}/route/v1/foot")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    road_routing._cache.clear()
    REQUESTS.clear()
    yield
    server.shutdown()


def _meters(a, b):
    dx = (a[0] - b[0]) * 111320 * math.cos(math.radians(41.9))
    dy = (a[1] - b[1]) * 110540
    return math.hypot(dx, dy)


def test_route_follows_road_on_the_right(client, user_headers, fake_router):
    pid = client.post("/api/projects", json={"name": "Strade"}, headers=user_headers).json()["id"]
    clicks = [[12.50001, 41.90003], [12.50203, 41.90098]]
    r = client.post(f"/api/projects/{pid}/routes", json={"laying": "scavo", "coordinates": clicks, "follow_roads": True, "road_offset_m": 3},
                    headers=user_headers)
    assert r.status_code == 201, r.text
    coords = r.json()["geometry"]["coordinates"]
    assert "12.500010,41.900030;12.502030,41.900980" in REQUESTS[0]
    # Estremi sui punti cliccati, in mezzo la strada spostata di 3 m a destra (a sud del tratto verso est, a est di quello verso nord).
    assert coords[0] == pytest.approx(clicks[0]) and coords[-1] == pytest.approx(clicks[-1])
    middle = coords[1:-1]
    assert len(middle) >= 3
    first = middle[0]
    assert first[1] < 41.9 and _meters(first, (first[0], 41.9)) == pytest.approx(3, abs=0.2)
    last = middle[-1]
    assert last[0] > 12.502 and _meters(last, (12.502, last[1])) == pytest.approx(3, abs=0.2)
    assert r.json()["properties"]["length_m"] > 200

    # A sinistra: dall'altra parte.
    r = client.post(f"/api/projects/{pid}/routes", json={"laying": "aereo", "coordinates": clicks, "follow_roads": True, "road_offset_m": -3},
                    headers=user_headers)
    assert r.json()["geometry"]["coordinates"][1][1] > 41.9


def test_follow_roads_service_down(client, user_headers, monkeypatch):
    monkeypatch.setattr(get_settings(), "router_url", "http://127.0.0.1:9/route/v1/foot")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    road_routing._cache.clear()
    pid = client.post("/api/projects", json={"name": "Strade"}, headers=user_headers).json()["id"]
    r = client.post(f"/api/projects/{pid}/routes", json={"laying": "scavo", "coordinates": [[12.5, 41.9], [12.51, 41.9]], "follow_roads": True},
                    headers=user_headers)
    assert r.status_code == 502 and "non risponde" in r.json()["detail"]


def test_existing_route_snaps_to_road_side(client, user_headers, fake_router):
    pid = client.post("/api/projects", json={"name": "Strade"}, headers=user_headers).json()["id"]
    base = f"/api/projects/{pid}"
    a = client.post(f"{base}/nodes", json={"kind": "pozzetto", "coordinates": [12.50001, 41.90003]}, headers=user_headers).json()["id"]
    b = client.post(f"{base}/nodes", json={"kind": "pozzetto", "coordinates": [12.50203, 41.90098]}, headers=user_headers).json()["id"]
    route = client.post(f"{base}/routes", json={"laying": "minitrincea", "coordinates": [[12.50001, 41.90003], [12.50203, 41.90098]]},
                        headers=user_headers).json()
    assert len(route["geometry"]["coordinates"]) == 2
    r = client.post(f"{base}/routes/{route['properties']['id']}/follow-roads", json={"road_offset_m": -2}, headers=user_headers)
    assert r.status_code == 200, r.text
    coords = r.json()["geometry"]["coordinates"]
    p = r.json()["properties"]
    assert (p["start_node_id"], p["end_node_id"]) == (a, b)
    assert coords[0] == pytest.approx([12.50001, 41.90003]) and len(coords) >= 5
    assert coords[1][1] > 41.9 and _meters(coords[1], (coords[1][0], 41.9)) == pytest.approx(2, abs=0.2)


def test_switch_side_of_an_already_snapped_route(client, user_headers, fake_router):
    """Cambiare lato a una tratta già agganciata: si ripassa da pochi punti guida, non da tutti i vertici spostati."""
    pid = client.post("/api/projects", json={"name": "Strade"}, headers=user_headers).json()["id"]
    base = f"/api/projects/{pid}"
    clicks = [[12.50001, 41.90003], [12.50203, 41.90098]]
    # Tratta con molti vertici (più del limite del servizio) tutti a destra della strada.
    dense = [clicks[0]] + [[12.5 + i * 0.00004, 41.89997] for i in range(1, 51)] + [[12.50204, 41.9 + i * 0.00004] for i in range(1, 24)] + [clicks[1]]
    route = client.post(f"{base}/routes", json={"laying": "scavo", "coordinates": dense}, headers=user_headers).json()
    REQUESTS.clear()
    r = client.post(f"{base}/routes/{route['properties']['id']}/follow-roads", json={"road_offset_m": -3}, headers=user_headers)
    assert r.status_code == 200, r.text
    assert REQUESTS[0].count(";") + 1 <= 5
    coords = r.json()["geometry"]["coordinates"]
    assert coords[0] == pytest.approx(clicks[0]) and coords[-1] == pytest.approx(clicks[1])
    assert coords[1][1] > 41.9 and _meters(coords[1], (coords[1][0], 41.9)) == pytest.approx(3, abs=0.2)
