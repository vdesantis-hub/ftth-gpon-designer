from tests.test_fiber import _cable, _feed, _splitter, net  # noqa: F401  (fixture)

# Area intorno ad armadio e PTE (A, T1, T2), fuori POP e pozzetto.
AREA = {"type": "Polygon", "coordinates": [[[12.9035, 41.4575], [12.9050, 41.4575], [12.9050, 41.4625], [12.9035, 41.4625], [12.9035, 41.4575]]]}


def test_area_delete_preview_then_confirm(client, net):  # noqa: F811
    h, base, ids = net["h"], net["base"], net["ids"]
    _cable(client, net, "P", "A", fibers=24)          # esce dall'area: cavo collegato
    _cable(client, net, "A", "T1", fibers=12)         # tutto dentro
    s = _splitter(client, net, "A")
    _feed(client, net, s["id"], {"olt": {"node_id": ids["P"], "port": 1}})

    # Solo tratte e cavi: i nodi restano.
    r = client.post(f"{base}/area-delete", json={"area": AREA, "types": ["tratte", "cavi"]}, headers=h)
    assert r.status_code == 200, r.text
    p = r.json()
    assert (p["nodi"], p["tratte"], p["cavi"], p["confirmed"]) == (0, 2, 1, False)

    # Riepilogo con i nodi: anche il cavo dal POP (finisce sull'armadio) e il percorso ottico.
    p = client.post(f"{base}/area-delete", json={"area": AREA, "types": ["nodi", "tratte", "cavi", "edifici"]}, headers=h).json()
    assert (p["nodi"], p["tratte"], p["cavi"], p["cavi_collegati"], p["percorsi_ottici"]) == (3, 2, 1, 1, 1)
    assert set(p["codici_nodi"]) == {"ARM-001", "PTE-001", "PTE-002"}
    assert len(p["codici_cavi"]) == len(p["codici_cavi_collegati"]) == 1
    assert p["codici_cavi"] != p["codici_cavi_collegati"]
    # Niente è stato cancellato.
    assert len(client.get(f"{base}/network", headers=h).json()["nodes"]["features"]) == 5

    p = client.post(f"{base}/area-delete", json={"area": AREA, "types": ["nodi", "tratte", "cavi", "edifici"], "confirm": True}, headers=h).json()
    assert p["confirmed"] is True
    network = client.get(f"{base}/network", headers=h).json()
    assert {n["properties"]["code"] for n in network["nodes"]["features"]} == {"POP-001", "PZ-001"}
    assert len(network["routes"]["features"]) == 2  # P-Z e Z-A escono dall'area
    assert client.get(f"{base}/cables", headers=h).json()["features"] == []


def test_area_delete_needs_draw_permission(client, net, lettore_headers):  # noqa: F811
    r = client.post(f"{net['base']}/area-delete", json={"area": AREA, "types": ["nodi"]}, headers=lettore_headers)
    assert r.status_code == 403
