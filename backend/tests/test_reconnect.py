"""Tratte disegnate prima dei nodi: aggancio automatico, divisione sul nodo e riparazione."""

from tests.test_network import A, B, C, _node, _project, _route

MID = (12.9006, 41.4600)  # a metà della tratta A-B


def _routes(client, h, pid):
    return client.get(f"/api/projects/{pid}/network", headers=h).json()["routes"]["features"]


def _cable(client, h, pid, a, b):
    return client.post(f"/api/projects/{pid}/cables", json={"start_node_id": a, "end_node_id": b, "fiber_count": 24}, headers=h)


def test_node_placed_on_free_end_attaches_route(client, user_headers):
    h = user_headers
    pid = _project(client, h)
    r = _route(client, h, pid, [A, B]).json()
    assert r["properties"]["start_node_id"] is None
    a = _node(client, h, pid, "armadio", [A[0] + 0.00001, A[1]])  # a meno di un metro
    b = _node(client, h, pid, "pte", list(B))
    route = _routes(client, h, pid)[0]["properties"]
    assert (route["start_node_id"], route["end_node_id"]) == (a["properties"]["id"], b["properties"]["id"])
    assert _cable(client, h, pid, a["properties"]["id"], b["properties"]["id"]).status_code == 201


def test_node_placed_on_route_splits_it_and_cables_follow(client, user_headers):
    h = user_headers
    pid = _project(client, h)
    a = _node(client, h, pid, "armadio", list(A))["properties"]["id"]
    c = _node(client, h, pid, "pte", list(C))["properties"]["id"]
    _route(client, h, pid, [A, B, C])
    assert _cable(client, h, pid, a, c).status_code == 201
    length = _routes(client, h, pid)[0]["properties"]["length_m"]

    m = _node(client, h, pid, "pozzetto", [MID[0], MID[1] + 0.00001])["properties"]["id"]
    routes = _routes(client, h, pid)
    assert len(routes) == 2
    assert {(r["properties"]["start_node_id"], r["properties"]["end_node_id"]) for r in routes} == {(a, m), (m, c)}
    assert abs(sum(r["properties"]["length_m"] for r in routes) - length) < 2
    cable = client.get(f"/api/projects/{pid}/cables", headers=h).json()["features"][0]["properties"]
    assert cable["route_ids"] == [r["properties"]["id"] for r in sorted(routes, key=lambda r: r["properties"]["start_node_id"] != a)]
    # Ora si può posare un cavo fino al pozzetto.
    assert _cable(client, h, pid, a, m).status_code == 201


def test_moving_node_onto_free_end_attaches(client, user_headers):
    h = user_headers
    pid = _project(client, h)
    a = _node(client, h, pid, "armadio", list(A))["properties"]["id"]
    _route(client, h, pid, [A, B])
    b = _node(client, h, pid, "pte", [12.903, 41.47])["properties"]["id"]
    assert client.patch(f"/api/projects/{pid}/nodes/{b}", json={"coordinates": list(B)}, headers=h).status_code == 200
    route = _routes(client, h, pid)[0]["properties"]
    assert (route["start_node_id"], route["end_node_id"]) == (a, b)


def test_reconnect_repairs_and_counts_free_ends(client, user_headers, db_session=None):
    h = user_headers
    pid = _project(client, h)
    a = _node(client, h, pid, "armadio", list(A))["properties"]["id"]
    b = _node(client, h, pid, "pte", list(B))["properties"]["id"]
    _route(client, h, pid, [A, B])
    # Una tratta che finisce nel vuoto.
    _route(client, h, pid, [B, (12.9012, 41.4620)])
    r = client.post(f"/api/projects/{pid}/network/reconnect", headers=h)
    assert r.status_code == 200, r.text
    assert r.json() == {"attached": 0, "split": 0, "junctions": 0, "free_ends": 1}

    err = _cable(client, h, pid, a, _node(client, h, pid, "pte", [12.905, 41.47])["properties"]["id"])
    assert err.status_code in (409, 422)
    assert "Nessuna tratta è agganciata a PTE-002" in err.json()["detail"]
    assert _cable(client, h, pid, a, b).status_code == 201


def test_routes_meeting_without_node_get_a_pozzetto(client, user_headers):
    h = user_headers
    pid = _project(client, h)
    a = _node(client, h, pid, "armadio", list(A))["properties"]["id"]
    c = _node(client, h, pid, "pte", list(C))["properties"]["id"]
    _route(client, h, pid, [A, B])
    _route(client, h, pid, [B, C], laying="aereo")  # parte dall'estremo libero della prima
    nodes = client.get(f"/api/projects/{pid}/network", headers=h).json()["nodes"]["features"]
    pz = next(n for n in nodes if n["properties"]["kind"] == "pozzetto")
    assert pz["properties"]["code"] == "PZ-001"
    assert all(r["properties"]["start_node_id"] and r["properties"]["end_node_id"] for r in _routes(client, h, pid))
    assert _cable(client, h, pid, a, c).status_code == 201
    # Diramazione a T: la nuova tratta parte da metà di una esistente.
    _route(client, h, pid, [MID, (12.9006, 41.4590)])
    assert len(_routes(client, h, pid)) == 4
