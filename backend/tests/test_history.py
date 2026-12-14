from tests.test_area_delete import AREA
from tests.test_fiber import _cable, _feed, _splitter, net  # noqa: F401  (fixture)


def _snapshot(client, net):
    h, base = net["h"], net["base"]
    network = client.get(f"{base}/network", headers=h).json()
    cables = client.get(f"{base}/cables", headers=h).json()["features"]
    splitters = client.get(f"{base}/splitters", headers=h).json()
    return {
        "nodes": sorted((f["properties"]["code"], tuple(f["geometry"]["coordinates"]), f["properties"]["notes"]) for f in network["nodes"]["features"]),
        "routes": sorted((f["id"], round(f["properties"]["length_m"], 1), f["properties"]["start_node_id"], f["properties"]["end_node_id"]) for f in network["routes"]["features"]),
        "cables": sorted((c["properties"]["code"], c["properties"]["used_fibers"], tuple(c["properties"]["route_ids"])) for c in cables),
        "splitters": sorted((s["id"], s["node_id"], tuple(s["used_outputs"])) for s in splitters),
    }


def test_history_lists_changes(client, net):  # noqa: F811
    h, base, ids = net["h"], net["base"], net["ids"]
    client.patch(f"{base}/nodes/{ids['A']}", json={"notes": "Armadio stradale"}, headers=h)
    items = client.get(f"{base}/history", headers=h).json()
    assert items[0]["summary"]["updated"] == {"nodes": 1}
    assert items[0]["summary"]["codes"] == {"nodes": ["ARM-001"]}
    assert items[0]["user_email"] and items[0]["kind"] == "modifica"
    # 5 nodi + 4 tratte dalla fixture, più la nota.
    assert len(items) == 10
    only_a = client.get(f"{base}/history", params={"table": "nodes", "pk": ids["A"]}, headers=h).json()
    assert len(only_a) == 2  # creazione e nota (le tratte agganciate non cambiano il nodo)


def test_undo_redo_area_delete_restores_everything(client, net):  # noqa: F811
    h, base, ids = net["h"], net["base"], net["ids"]
    _cable(client, net, "P", "A", fibers=24)
    _cable(client, net, "A", "T1", fibers=12)
    s1 = _splitter(client, net, "A")
    s2 = _splitter(client, net, "T1")
    _feed(client, net, s1["id"], {"olt": {"node_id": ids["P"], "port": 1}})
    _feed(client, net, s2["id"], {"splitter": {"splitter_id": s1["id"], "output": 1}})
    tray = client.post(f"{base}/nodes/{ids['A']}/trays", json={"capacity": 12}, headers=h)
    assert tray.status_code == 201, tray.text
    before = _snapshot(client, net)

    r = client.post(f"{base}/area-delete", json={"area": AREA, "types": ["nodi", "tratte", "cavi", "edifici"], "confirm": True}, headers=h)
    assert r.json()["confirmed"]
    assert _snapshot(client, net) != before
    state = client.get(f"{base}/history/state", headers=h).json()
    assert state["undo"]["summary"]["deleted"]["nodes"] == 3 and state["redo"] is None

    r = client.post(f"{base}/history/undo", json={}, headers=h)
    assert r.status_code == 200, r.text
    assert _snapshot(client, net) == before
    assert client.get(f"{base}/nodes/{ids['A']}/splices", headers=h).status_code in (200, 404)
    state = client.get(f"{base}/history/state", headers=h).json()
    assert state["redo"]["id"] == r.json()["id"]
    assert client.get(f"{base}/history", headers=h).json()[0]["kind"] == "annulla"

    r = client.post(f"{base}/history/redo", json={}, headers=h)
    assert r.status_code == 200, r.text
    assert {n[0] for n in _snapshot(client, net)["nodes"]} == {"POP-001", "PZ-001"}
    # Annulla di nuovo la stessa modifica dopo il ripristino.
    assert client.post(f"{base}/history/undo", json={}, headers=h).status_code == 200
    assert _snapshot(client, net) == before


def test_undo_steps_back_one_change_at_a_time(client, net):  # noqa: F811
    h, base, ids = net["h"], net["base"], net["ids"]
    client.patch(f"{base}/nodes/{ids['A']}", json={"notes": "uno"}, headers=h)
    client.patch(f"{base}/nodes/{ids['A']}", json={"notes": "due", "coordinates": [12.9041, 41.4601]}, headers=h)
    node = lambda: next(f for f in client.get(f"{base}/network", headers=h).json()["nodes"]["features"] if f["id"] == ids["A"])  # noqa: E731
    client.post(f"{base}/history/undo", json={}, headers=h)
    assert node()["properties"]["notes"] == "uno" and node()["geometry"]["coordinates"] == [12.904, 41.46]
    client.post(f"{base}/history/undo", json={}, headers=h)
    assert node()["properties"]["notes"] is None
    client.post(f"{base}/history/redo", json={}, headers=h)
    assert node()["properties"]["notes"] == "uno"
    # Una modifica nuova svuota il ripristino.
    client.patch(f"{base}/nodes/{ids['T1']}", json={"notes": "x"}, headers=h)
    assert client.get(f"{base}/history/state", headers=h).json()["redo"] is None


def test_conflicts_and_roles(client, net, admin_headers, tecnico_headers):  # noqa: F811
    h, base, ids = net["h"], net["base"], net["ids"]
    client.patch(f"{base}/nodes/{ids['A']}", json={"notes": "progettista"}, headers=h)
    mine = client.get(f"{base}/history", headers=h).json()[0]["id"]
    client.patch(f"{base}/nodes/{ids['A']}", json={"notes": "tecnico"}, headers=tecnico_headers)
    # La modifica successiva del tecnico tocca lo stesso nodo.
    r = client.post(f"{base}/history/undo", json={"changeset_id": mine}, headers=h)
    assert r.status_code == 409 and "cambiati dopo" in r.json()["detail"]
    # Il tecnico non annulla le modifiche degli altri, ma le sue sì.
    assert client.post(f"{base}/history/undo", json={"changeset_id": mine}, headers=tecnico_headers).status_code == 403
    assert client.post(f"{base}/history/undo", json={}, headers=tecnico_headers).status_code == 200
    # Ora il progettista può annullare la sua.
    assert client.post(f"{base}/history/undo", json={"changeset_id": mine}, headers=h).status_code == 200
    # Niente più da annullare per il tecnico.
    assert client.post(f"{base}/history/undo", json={}, headers=tecnico_headers).status_code == 409
