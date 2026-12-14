from tests.test_fiber import _cable, _post, net  # noqa: F401  (fixture)


def test_pozzetti_every_30_m_and_cables_follow(client, net):  # noqa: F811
    h, base, ids = net["h"], net["base"], net["ids"]
    network = client.get(f"{base}/network", headers=h).json()
    za = next(r for r in network["routes"]["features"] if {r["properties"]["start_node_id"], r["properties"]["end_node_id"]} == {ids["Z"], ids["A"]})
    rid, length = za["properties"]["id"], za["properties"]["length_m"]
    client.patch(f"{base}/routes/{rid}", json={"depth_cm": 60, "ducts": [{"kind": "tubo", "diameter_mm": 50, "quantity": 2}]}, headers=h)
    # Cavo dall'armadio al POP: percorre la tratta Z-A al contrario.
    cable = _cable(client, net, "A", "P", fibers=24)["properties"]["id"]

    r = client.post(f"{base}/routes/{rid}/split-every", json={"interval_m": 30}, headers=h)
    assert r.status_code == 200, r.text
    expected = int((length - 1) // 30)
    assert r.json()["nodes"] == expected and len(r.json()["routes"]) == expected + 1

    network = client.get(f"{base}/network", headers=h).json()
    pieces = [f for f in network["routes"]["features"] if f["properties"]["id"] in r.json()["routes"]]
    assert all(abs(p["properties"]["length_m"] - 30) < 0.5 for p in pieces[:-1])
    assert abs(sum(p["properties"]["length_m"] for p in pieces) - length) < 0.5
    assert all(p["properties"]["depth_cm"] == 60 and p["properties"]["ducts"][0]["quantity"] == 2 for p in pieces)
    pozzetti = [n for n in network["nodes"]["features"] if n["properties"]["kind"] == "pozzetto"]
    assert len(pozzetti) == 1 + expected and pozzetti[-1]["properties"]["code"].startswith("PZ")

    # Il cavo passa da tutti i pezzi, nell'ordine giusto (dall'armadio verso il pozzetto Z, poi al POP).
    cables = client.get(f"{base}/cables", headers=h).json()["features"]
    c = next(f for f in cables if f["properties"]["id"] == cable)
    assert len(c["properties"]["route_ids"]) == expected + 2
    assert c["properties"]["route_ids"][:expected + 1] == r.json()["routes"][::-1]

    assert client.post(f"{base}/routes/{pieces[0]['properties']['id']}/split-every", json={"interval_m": 50}, headers=h).status_code == 422
