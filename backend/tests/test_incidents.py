import json

from tests.test_fiber import T1, T2, _cable, _feed, _post, _splitter, net  # noqa: F401  (fixture)


def _network_with_customers(client, net):  # noqa: F811
    h, base, ids = net["h"], net["base"], net["ids"]
    feeder = _cable(client, net, "P", "A", fibers=24)
    c1 = _cable(client, net, "A", "T1", fibers=12)
    _cable(client, net, "A", "T2", fibers=12)
    l1 = _splitter(client, net, "A")
    t1 = _splitter(client, net, "T1")
    t2 = _splitter(client, net, "T2")
    _feed(client, net, l1["id"], {"olt": {"node_id": ids["P"], "port": 1}})
    _feed(client, net, t1["id"], {"splitter": {"splitter_id": l1["id"], "output": 1}})
    _feed(client, net, t2["id"], {"splitter": {"splitter_id": l1["id"], "output": 2}})
    fc = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [T1[0] + 0.0003, T1[1]]}, "properties": {"ui": 4}},
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [T2[0] - 0.0003, T2[1]]}, "properties": {"ui": 6}},
    ]}
    client.post(f"{base}/buildings/import", files={"file": ("b.geojson", json.dumps(fc).encode())}, headers=h)
    _post(client, h, f"{base}/buildings/assign-pte", {"max_distance_m": 100}, expected=200)
    return feeder, c1


def test_impact_of_elements(client, net):  # noqa: F811
    h, base, ids = net["h"], net["base"], net["ids"]
    feeder, c1 = _network_with_customers(client, net)
    imp = lambda **q: client.get(f"{base}/impact", params=q, headers=h).json()  # noqa: E731
    assert (imp(cable_id=feeder["id"])["buildings"], imp(cable_id=feeder["id"])["units"]) == (2, 10)
    assert imp(cable_id=feeder["id"], fiber=1)["buildings"] == 2
    assert imp(cable_id=feeder["id"], fiber=2)["buildings"] == 0
    assert imp(cable_id=c1["id"])["units"] == 4
    assert imp(node_id=ids["T2"])["units"] == 6
    assert imp(node_id=ids["A"])["buildings"] == 2
    # Il pozzetto è attraversato dal cavo di alimentazione senza fermate.
    assert imp(node_id=ids["Z"])["buildings"] == 2
    route_a_t1 = next(f["id"] for f in client.get(f"{base}/network", headers=h).json()["routes"]["features"] if f["properties"]["end_node_id"] == ids["T1"])
    assert imp(route_id=route_a_t1)["units"] == 4
    assert client.get(f"{base}/impact", params={"node_id": ids["A"], "cable_id": c1["id"]}, headers=h).status_code == 422


def test_incident_lifecycle(client, net, tecnico_headers, lettore_headers):  # noqa: F811
    h, base = net["h"], net["base"]
    _feeder, c1 = _network_with_customers(client, net)
    body = {"cable_id": c1["id"], "title": "Cavo tranciato da scavo", "coordinates": [12.904, 41.4605]}
    assert client.post(f"{base}/incidents", json=body, headers=lettore_headers).status_code == 403
    r = client.post(f"{base}/incidents", json=body, headers=tecnico_headers)
    assert r.status_code == 201, r.text
    inc = r.json()
    assert (inc["affected_buildings"], inc["affected_units"], inc["status"]) == (1, 4, "aperto")
    assert inc["target"]["label"] == c1["properties"]["code"] and inc["coordinates"] == [12.904, 41.4605]
    cable = lambda: next(c for c in client.get(f"{base}/cables", headers=h).json()["features"] if c["id"] == c1["id"])  # noqa: E731
    assert cable()["properties"]["status"] == "guasto"
    assert len(client.get(f"{base}/incidents", params={"open_only": True}, headers=h).json()) == 1

    r = client.patch(f"{base}/incidents/{inc['id']}", json={"status": "chiuso", "resolution": "Giuntato"}, headers=tecnico_headers)
    assert r.json()["closed_by"] and r.json()["resolution"] == "Giuntato"
    assert cable()["properties"]["status"] == "in_esercizio"
    assert client.get(f"{base}/incidents", params={"open_only": True}, headers=h).json() == []
    assert client.get(f"{base}/incidents/{inc['id']}/impact", headers=h).json()["units"] == 4
    assert client.delete(f"{base}/incidents/{inc['id']}", headers=tecnico_headers).status_code == 403
    assert client.delete(f"{base}/incidents/{inc['id']}", headers=h).status_code == 204
