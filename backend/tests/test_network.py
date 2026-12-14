import pytest

# Due punti a Latina distanti circa 100 m in longitudine.
A = (12.9000, 41.4600)
B = (12.9012, 41.4600)
C = (12.9012, 41.4610)


def _project(client, headers) -> int:
    return client.post("/api/projects", json={"name": "Rete"}, headers=headers).json()["id"]


def _node(client, headers, pid, kind, coords, **extra):
    r = client.post(f"/api/projects/{pid}/nodes", json={"kind": kind, "coordinates": coords, **extra}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def _route(client, headers, pid, coords, laying="scavo", **extra):
    return client.post(
        f"/api/projects/{pid}/routes", json={"laying": laying, "coordinates": coords, **extra}, headers=headers
    )


def test_node_codes_are_sequential_per_kind(client, user_headers):
    pid = _project(client, user_headers)
    assert _node(client, user_headers, pid, "pozzetto", A)["properties"]["code"] == "PZ-001"
    assert _node(client, user_headers, pid, "pozzetto", B)["properties"]["code"] == "PZ-002"
    assert _node(client, user_headers, pid, "pte", C)["properties"]["code"] == "PTE-001"
    assert _node(client, user_headers, pid, "pte", A, code="PTE-SPECIALE")["properties"]["code"] == "PTE-SPECIALE"


def test_invalid_node_kind_and_coordinates(client, user_headers):
    pid = _project(client, user_headers)
    r = client.post(f"/api/projects/{pid}/nodes", json={"kind": "boh", "coordinates": A}, headers=user_headers)
    assert r.status_code == 422
    r = client.post(f"/api/projects/{pid}/nodes", json={"kind": "pte", "coordinates": [200, 41]}, headers=user_headers)
    assert r.status_code == 422


def test_route_snaps_to_nodes_and_measures_length(client, user_headers):
    pid = _project(client, user_headers)
    n1 = _node(client, user_headers, pid, "pozzetto", A)["id"]
    n2 = _node(client, user_headers, pid, "armadio", B)["id"]
    # Estremi a circa 1 m dai nodi: devono agganciarsi.
    r = _route(client, user_headers, pid, [(A[0] + 0.00001, A[1]), (B[0], B[1] + 0.00001)],
               ducts=[{"kind": "minitubo", "diameter_mm": 10, "quantity": 7, "color": "verde"}])
    assert r.status_code == 201, r.text
    props = r.json()["properties"]
    assert props["start_node_id"] == n1 and props["end_node_id"] == n2
    assert r.json()["geometry"]["coordinates"] == [list(A), list(B)]
    assert props["length_m"] == pytest.approx(100.3, abs=1)
    assert props["ducts"][0]["quantity"] == 7


def test_route_without_nearby_nodes_is_free(client, user_headers):
    pid = _project(client, user_headers)
    _node(client, user_headers, pid, "pozzetto", A)
    r = _route(client, user_headers, pid, [(12.95, 41.5), (12.951, 41.5)], laying="aereo")
    props = r.json()["properties"]
    assert props["start_node_id"] is None and props["end_node_id"] is None


def test_route_validation(client, user_headers):
    pid = _project(client, user_headers)
    assert _route(client, user_headers, pid, [A]).status_code == 422
    assert _route(client, user_headers, pid, [A, A]).status_code == 422
    assert _route(client, user_headers, pid, [A, B], laying="volante").status_code == 422
    _node(client, user_headers, pid, "pozzetto", A)
    assert _route(client, user_headers, pid, [A, (A[0] + 0.00001, A[1])]).status_code == 422


def test_moving_node_drags_attached_routes(client, user_headers):
    pid = _project(client, user_headers)
    n1 = _node(client, user_headers, pid, "pozzetto", A)["id"]
    n2 = _node(client, user_headers, pid, "pozzetto", B)["id"]
    route = _route(client, user_headers, pid, [A, B]).json()
    r = client.patch(f"/api/projects/{pid}/nodes/{n2}", json={"coordinates": C}, headers=user_headers)
    assert r.status_code == 200
    net = client.get(f"/api/projects/{pid}/network", headers=user_headers).json()
    moved = next(f for f in net["routes"]["features"] if f["id"] == route["id"])
    assert moved["geometry"]["coordinates"][-1] == list(C)
    assert moved["properties"]["length_m"] > route["properties"]["length_m"]
    # Eliminando un nodo la tratta resta, sganciata.
    assert client.delete(f"/api/projects/{pid}/nodes/{n1}", headers=user_headers).status_code == 204
    net = client.get(f"/api/projects/{pid}/network", headers=user_headers).json()
    assert net["routes"]["features"][0]["properties"]["start_node_id"] is None


def test_update_route_ducts_and_summary(client, user_headers):
    pid = _project(client, user_headers)
    r1 = _route(client, user_headers, pid, [A, B]).json()
    _route(client, user_headers, pid, [B, C], laying="aereo")
    _node(client, user_headers, pid, "pte", C)
    r = client.patch(
        f"/api/projects/{pid}/routes/{r1['id']}",
        json={"depth_cm": 40, "ducts": [{"kind": "tubo", "diameter_mm": 50, "quantity": 2}]},
        headers=user_headers,
    )
    assert r.status_code == 200, r.text
    assert r.json()["properties"]["depth_cm"] == 40
    assert len(r.json()["properties"]["ducts"]) == 1

    s = client.get(f"/api/projects/{pid}/network/summary", headers=user_headers).json()
    assert s["nodes"]["pte"] == 1 and s["nodes"]["armadio"] == 0
    by_laying = {x["laying"]: x for x in s["routes"]}
    assert by_laying["scavo"]["routes"] == 1 and by_laying["aereo"]["routes"] == 1
    assert by_laying["minitrincea"]["length_m"] == 0
    assert s["total_route_length_m"] == pytest.approx(by_laying["scavo"]["length_m"] + by_laying["aereo"]["length_m"])
    assert s["ducts"] == [{"kind": "tubo", "diameter_mm": 50, "length_m": pytest.approx(2 * by_laying["scavo"]["length_m"], abs=0.05)}]

    assert client.delete(f"/api/projects/{pid}/routes/{r1['id']}", headers=user_headers).status_code == 204
    assert client.get(f"/api/projects/{pid}/network/summary", headers=user_headers).json()["ducts"] == []


def test_network_is_scoped_to_project(client, user_headers):
    p1 = _project(client, user_headers)
    p2 = _project(client, user_headers)
    node = _node(client, user_headers, p1, "pte", A)
    assert client.patch(f"/api/projects/{p2}/nodes/{node['id']}", json={"notes": "x"}, headers=user_headers).status_code == 404
    # Non si aggancia ai nodi di un altro progetto.
    r = _route(client, user_headers, p2, [A, B]).json()
    assert r["properties"]["start_node_id"] is None
    # Eliminare il progetto elimina la sua rete.
    client.delete(f"/api/projects/{p1}", headers=user_headers)
    assert client.get(f"/api/projects/{p2}/network", headers=user_headers).json()["nodes"]["features"] == []


def test_reshape_route_keeps_attached_ends(client, user_headers):
    pid = _project(client, user_headers)
    n1 = _node(client, user_headers, pid, "pozzetto", A)["id"]
    n2 = _node(client, user_headers, pid, "pozzetto", B)["id"]
    route = _route(client, user_headers, pid, [A, B]).json()
    url = f"/api/projects/{pid}/routes/{route['id']}"
    mid = (12.9006, 41.4605)
    # Gli estremi inviati lontano dai nodi tornano sui nodi; il vertice intermedio resta.
    r = client.patch(url, json={"coordinates": [(12.89, 41.45), mid, (12.91, 41.47)]}, headers=user_headers)
    assert r.status_code == 200, r.text
    assert r.json()["geometry"]["coordinates"] == [list(A), list(mid), list(B)]
    props = r.json()["properties"]
    assert props["start_node_id"] == n1 and props["end_node_id"] == n2
    assert props["length_m"] > route["properties"]["length_m"] + 10

    # Tratta libera: l'estremo trascinato vicino a un nodo si aggancia.
    free = _route(client, user_headers, pid, [(12.95, 41.5), (12.951, 41.5)]).json()
    r = client.patch(f"/api/projects/{pid}/routes/{free['id']}", json={"coordinates": [(12.95, 41.5), (C[0], C[1] + 0.00001)]}, headers=user_headers)
    assert r.json()["properties"]["end_node_id"] is None  # C non è un nodo
    n3 = _node(client, user_headers, pid, "pte", C)["id"]
    r = client.patch(f"/api/projects/{pid}/routes/{free['id']}", json={"coordinates": [(12.95, 41.5), (C[0], C[1] + 0.00001)]}, headers=user_headers)
    assert r.json()["properties"]["end_node_id"] == n3 and r.json()["geometry"]["coordinates"][-1] == list(C)

    assert client.patch(url, json={"coordinates": [A]}, headers=user_headers).status_code == 422
