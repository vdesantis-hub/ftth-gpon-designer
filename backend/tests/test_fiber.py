import json

import pytest

# Rete di prova a Latina (circa 85 m per 0,001° di longitudine).
P = (12.9000, 41.4600)   # POP
Z = (12.9020, 41.4600)   # pozzetto
A = (12.9040, 41.4600)   # armadio
T1 = (12.9040, 41.4615)  # PTE nord
T2 = (12.9040, 41.4585)  # PTE sud


def _post(client, headers, url, payload, expected=201):
    r = client.post(url, json=payload, headers=headers)
    assert r.status_code == expected, r.text
    return r.json()


@pytest.fixture
def net(client, user_headers):
    h = user_headers
    pid = _post(client, h, "/api/projects", {"name": "Fibra"})["id"]
    base = f"/api/projects/{pid}"
    ids = {}
    for name, kind, coords in [("P", "pop", P), ("Z", "pozzetto", Z), ("A", "armadio", A), ("T1", "pte", T1), ("T2", "pte", T2)]:
        ids[name] = _post(client, h, f"{base}/nodes", {"kind": kind, "coordinates": coords})["id"]
    for a, b in [(P, Z), (Z, A), (A, T1), (A, T2)]:
        _post(client, h, f"{base}/routes", {"laying": "scavo", "coordinates": [a, b]})
    return {"pid": pid, "base": base, "ids": ids, "h": h}


def _cable(client, net, a, b, fibers=24, expected=201, **extra):
    return _post(
        client, net["h"], f"{net['base']}/cables",
        {"start_node_id": net["ids"][a], "end_node_id": net["ids"][b], "fiber_count": fibers, **extra}, expected,
    )


def _splitter(client, net, node, ratio=8):
    return _post(client, net["h"], f"{net['base']}/nodes/{net['ids'][node]}/splitters", {"ratio": ratio})


def _feed(client, net, splitter_id, payload, expected=200):
    r = client.put(f"{net['base']}/splitters/{splitter_id}/input", json=payload, headers=net["h"])
    assert r.status_code == expected, r.text
    return r.json()


def test_cable_follows_shortest_route_path(client, net):
    cable = _cable(client, net, "P", "A", slack_m=20)
    props = cable["properties"]
    assert props["code"] == "CV-001"
    assert len(props["route_ids"]) == 2
    assert props["length_m"] == pytest.approx(2 * 167 + 20, abs=3)
    assert cable["geometry"]["type"] == "LineString"
    assert props["start_code"] == "POP-001" and props["end_code"] == "ARM-001"


def test_cable_without_route_path(client, net):
    h, base = net["h"], net["base"]
    lonely = _post(client, h, f"{base}/nodes", {"kind": "pte", "coordinates": (12.95, 41.5)})["id"]
    r = client.post(f"{base}/cables", json={"start_node_id": net["ids"]["P"], "end_node_id": lonely, "fiber_count": 12}, headers=h)
    assert r.status_code == 422
    assert "Nessuna sequenza di tratte" in r.json()["detail"]


def test_full_chain_and_building_path(client, net):
    h, base, ids = net["h"], net["base"], net["ids"]
    _cable(client, net, "P", "A", fibers=24)
    _cable(client, net, "A", "T1", fibers=12)
    _cable(client, net, "A", "T2", fibers=12)
    l1 = _splitter(client, net, "A")
    assert l1["level"] == 1 and l1["loss_db"] == 10.5
    t1 = _splitter(client, net, "T1")
    t2 = _splitter(client, net, "T2")
    assert t1["level"] == 2

    fed = _feed(client, net, l1["id"], {"olt": {"node_id": ids["P"], "port": 3}})
    assert fed["source"]["olt"]["port"] == 3
    assert fed["fibers"] == [{"cable_code": "CV-001", "fiber": 1, "from_code": "POP-001", "to_code": "ARM-001"}]
    _feed(client, net, t1["id"], {"splitter": {"splitter_id": l1["id"], "output": 1}})
    fed2 = _feed(client, net, t2["id"], {"splitter": {"splitter_id": l1["id"], "output": 2}})
    assert fed2["fibers"][0]["cable_code"] == "CV-003" and fed2["fibers"][0]["fiber"] == 1

    # Porta e uscita già occupate.
    other = _splitter(client, net, "T2")
    _feed(client, net, other["id"], {"splitter": {"splitter_id": l1["id"], "output": 2}}, expected=409)
    # Il primo livello ora risulta con due uscite in uso.
    splitters = client.get(f"{base}/splitters", headers=h).json()
    assert next(s for s in splitters if s["id"] == l1["id"])["used_outputs"] == [1, 2]

    # Edifici vicino ai PTE: uno troppo lontano.
    buildings = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [T1[0] + 0.0003, T1[1]]}, "properties": {"ui": 4}},
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [T2[0] - 0.0003, T2[1]]}, "properties": {"ui": 6}},
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [12.99, 41.47]}, "properties": {"ui": 1}},
    ]}
    r = client.post(f"{base}/buildings/import", files={"file": ("b.geojson", json.dumps(buildings).encode())}, headers=h)
    assert r.json()["imported"] == 3
    res = _post(client, h, f"{base}/buildings/assign-pte", {"max_distance_m": 100}, expected=200)
    assert res["assigned"] == 2 and res["unassigned"] == 1

    paths = client.get(f"{base}/optical-paths", headers=h).json()
    near_t1 = next(p for p in paths if p["pte_code"] == "PTE-001")
    assert near_t1["complete"] is True
    assert near_t1["olt"] == {"node_code": "POP-001", "port": 3}
    assert near_t1["splitter_loss_db"] == pytest.approx(21.0)
    assert near_t1["drop_length_m"] == pytest.approx(25, abs=2)
    assert near_t1["splices"] == 0
    far = next(p for p in paths if p["pte_code"] is None)
    assert far["complete"] is False

    detail = client.get(f"{base}/buildings/{near_t1['building_id']}/optical-path", headers=h).json()
    assert [s["type"] for s in detail["steps"]] == ["olt", "fiber", "splitter", "fiber", "splitter", "drop", "building"]
    assert detail["steps"][2]["output"] == 1


def test_splices_when_changing_cable(client, net):
    ids = net["ids"]
    _cable(client, net, "P", "Z", fibers=12)
    _cable(client, net, "Z", "A", fibers=12)
    l1 = _splitter(client, net, "A")
    fed = _feed(client, net, l1["id"], {"olt": {"node_id": ids["P"], "port": 1}})
    assert [f["cable_code"] for f in fed["fibers"]] == ["CV-001", "CV-002"]
    t1 = _splitter(client, net, "T1")
    # Nessun cavo verso T1: errore chiaro e nessun collegamento creato.
    r = client.put(f"{net['base']}/splitters/{t1['id']}/input", json={"splitter": {"splitter_id": l1["id"], "output": 1}}, headers=net["h"])
    assert r.status_code == 422 and "Nessun cavo" in r.json()["detail"]
    assert client.get(f"{net['base']}/splitters", headers=net["h"]).json()[1]["source"] is None


def test_fibers_run_out_and_capacity_rules(client, net):
    ids, h, base = net["ids"], net["h"], net["base"]
    cable = _cable(client, net, "P", "A", fibers=2)
    splitters = [_splitter(client, net, "A") for _ in range(3)]
    _feed(client, net, splitters[0]["id"], {"olt": {"node_id": ids["P"], "port": 1}})
    _feed(client, net, splitters[1]["id"], {"olt": {"node_id": ids["P"], "port": 2}})
    r = client.put(f"{base}/splitters/{splitters[2]['id']}/input", json={"olt": {"node_id": ids["P"], "port": 3}}, headers=h)
    assert r.status_code == 422  # fibre esaurite
    # Non si riduce un cavo sotto le fibre in uso, né lo si elimina.
    assert client.patch(f"{base}/cables/{cable['id']}", json={"fiber_count": 1}, headers=h).status_code == 422
    assert client.delete(f"{base}/cables/{cable['id']}", headers=h).status_code == 409
    # Porta PON inesistente e splitter in un pozzetto.
    assert client.put(f"{base}/splitters/{splitters[2]['id']}/input", json={"olt": {"node_id": ids["P"], "port": 99}}, headers=h).status_code == 422
    assert client.post(f"{base}/nodes/{ids['Z']}/splitters", json={"ratio": 8}, headers=h).status_code == 422
    # Eliminando uno splitter le sue fibre tornano libere.
    assert client.delete(f"{base}/splitters/{splitters[0]['id']}", headers=h).status_code == 204
    _feed(client, net, splitters[2]["id"], {"olt": {"node_id": ids["P"], "port": 3}})


def test_cycle_and_protected_deletes(client, net):
    ids, h, base = net["ids"], net["h"], net["base"]
    _cable(client, net, "A", "T1")
    s1 = _splitter(client, net, "A")
    s2 = _splitter(client, net, "T1")
    _feed(client, net, s2["id"], {"splitter": {"splitter_id": s1["id"], "output": 1}})
    _feed(client, net, s1["id"], {"splitter": {"splitter_id": s2["id"], "output": 1}}, expected=422)
    # Nodi e tratte usati da cavi non si eliminano.
    assert client.delete(f"{base}/nodes/{ids['T1']}", headers=h).status_code == 409
    route_id = client.get(f"{base}/cables", headers=h).json()["features"][0]["properties"]["route_ids"][0]
    assert client.delete(f"{base}/routes/{route_id}", headers=h).status_code == 409


def test_pte_capacity_limits_assignment(client, net):
    h, base = net["h"], net["base"]
    _post(client, h, f"{base}/nodes/{net['ids']['T1']}/splitters", {"ratio": 4})
    features = [
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [T1[0] + 0.0002 * (i + 1), T1[1]]}, "properties": {"ui": 3}}
        for i in range(2)
    ]
    client.post(f"{base}/buildings/import", files={"file": ("b.geojson", json.dumps({"type": "FeatureCollection", "features": features}).encode())}, headers=h)
    res = _post(client, h, f"{base}/buildings/assign-pte", {"max_distance_m": 60}, expected=200)
    assert res["assigned"] == 1
    assert any("PTE pieni" in w for w in res["warnings"])


def test_drop_cable_to_ont(client, net):
    h, base = net["h"], net["base"]
    ont = _post(client, h, f"{base}/nodes", {"kind": "ont", "coordinates": (12.9050, 41.4615)})
    assert ont["properties"]["code"].startswith("ONT")
    net["ids"]["U"] = ont["id"]
    _post(client, h, f"{base}/routes", {"laying": "aereo", "coordinates": [T1, (12.9050, 41.4615)]})
    for fibers in (1, 2):
        assert _cable(client, net, "T1", "U", fibers=fibers)["properties"]["fiber_count"] == fibers
    # L'ONT è la terminazione dal cliente: niente splitter.
    r = client.post(f"{base}/nodes/{ont['id']}/splitters", json={"ratio": 8}, headers=h)
    assert r.status_code == 422
    items = {r["item"] for r in client.get(f"{base}/bom", headers=h).json()}
    assert {"Cavo drop 1 fibra G.657A2", "Cavo drop 2 fibre G.657A2", "ONT (cliente)"} <= items


def test_building_uses_drop_cable_to_nearby_ont(client, net):
    h, base, ids = net["h"], net["base"], net["ids"]
    _cable(client, net, "P", "A", fibers=24)
    _cable(client, net, "A", "T1", fibers=12)
    l1 = _splitter(client, net, "A")
    t1 = _splitter(client, net, "T1")
    _feed(client, net, l1["id"], {"olt": {"node_id": ids["P"], "port": 1}})
    _feed(client, net, t1["id"], {"splitter": {"splitter_id": l1["id"], "output": 1}})
    home = (T1[0] + 0.0003, T1[1])
    fc = {"type": "FeatureCollection", "features": [{"type": "Feature", "geometry": {"type": "Point", "coordinates": home}, "properties": {"ui": 1}}]}
    client.post(f"{base}/buildings/import", files={"file": ("b.geojson", json.dumps(fc).encode())}, headers=h)
    _post(client, h, f"{base}/buildings/assign-pte", {"max_distance_m": 100}, expected=200)
    before = client.get(f"{base}/optical-paths", headers=h).json()[0]
    assert before["drop_length_m"] == pytest.approx(25, abs=2) and before["ont_code"] is None

    # ONT a casa del cliente, raggiunto da un drop aereo che fa una deviazione (circa 25 + 2×33 m).
    ont = _post(client, h, f"{base}/nodes", {"kind": "ont", "coordinates": (home[0], home[1] + 0.00005)})
    net["ids"]["U"] = ont["id"]
    _post(client, h, f"{base}/routes", {"laying": "aereo", "coordinates": [T1, (T1[0], T1[1] + 0.0003), (home[0], home[1] + 0.0003), (home[0], home[1] + 0.00005)]})
    drop = _cable(client, net, "T1", "U", fibers=1)
    after = client.get(f"{base}/optical-paths", headers=h).json()[0]
    assert after["ont_code"] == ont["properties"]["code"]
    assert after["drop_length_m"] > 60
    assert after["total_length_m"] > before["total_length_m"] + 30
    assert after["budget"]["fiber_db"] >= before["budget"]["fiber_db"]
    detail = client.get(f"{base}/buildings/{after['building_id']}/optical-path", headers=h).json()
    step = next(s for s in detail["steps"] if s["type"] == "drop")
    assert step["cable_code"] == drop["properties"]["code"] and step["ont_code"] == ont["properties"]["code"]

    # Con un raggio più piccolo della distanza edificio-ONT torna alla distanza in linea d'aria.
    rules = client.get(f"{base}/rules", headers=h).json()
    client.put(f"{base}/rules", json={**rules, "ont_radius_m": 2}, headers=h)
    assert client.get(f"{base}/optical-paths", headers=h).json()[0]["ont_code"] is None
