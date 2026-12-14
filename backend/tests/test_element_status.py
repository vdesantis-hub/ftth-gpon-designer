from tests.test_area_delete import AREA
from tests.test_fiber import _cable, net  # noqa: F401  (fixture)


def test_status_default_and_update(client, net, tecnico_headers, lettore_headers):  # noqa: F811
    h, base, ids = net["h"], net["base"], net["ids"]
    cable = _cable(client, net, "A", "T1", fibers=12)
    network = client.get(f"{base}/network", headers=h).json()
    assert {f["properties"]["status"] for f in network["nodes"]["features"] + network["routes"]["features"]} == {"progetto"}
    assert cable["properties"]["status"] == "progetto"
    route_id = network["routes"]["features"][0]["id"]

    r = client.patch(f"{base}/nodes/{ids['A']}", json={"status": "in_esercizio"}, headers=h)
    assert r.json()["properties"]["status"] == "in_esercizio"
    assert client.patch(f"{base}/nodes/{ids['A']}", json={"status": "rotto"}, headers=h).status_code == 422
    assert client.patch(f"{base}/nodes/{ids['A']}", json={"status": None}, headers=h).status_code == 422

    # Il tecnico cambia lo stato (guasti) ma non il resto.
    assert client.patch(f"{base}/cables/{cable['id']}", json={"status": "guasto"}, headers=tecnico_headers).json()["properties"]["status"] == "guasto"
    assert client.patch(f"{base}/routes/{route_id}", json={"status": "in_costruzione"}, headers=tecnico_headers).status_code == 200
    assert client.patch(f"{base}/nodes/{ids['T1']}", json={"status": "guasto", "notes": "Sportello rotto"}, headers=tecnico_headers).status_code == 200
    assert client.patch(f"{base}/cables/{cable['id']}", json={"slack_m": 5}, headers=tecnico_headers).status_code == 403
    assert client.patch(f"{base}/routes/{route_id}", json={"depth_cm": 40}, headers=tecnico_headers).status_code == 403
    assert client.patch(f"{base}/nodes/{ids['T1']}", json={"code": "X"}, headers=tecnico_headers).status_code == 403
    # Consultazione: niente.
    assert client.patch(f"{base}/cables/{cable['id']}", json={"status": "progetto"}, headers=lettore_headers).status_code == 403


def test_area_status(client, net):  # noqa: F811
    h, base = net["h"], net["base"]
    _cable(client, net, "A", "T1", fibers=12)
    _cable(client, net, "P", "A", fibers=24)  # esce dall'area: resta com'è
    body = {"area": AREA, "status": "in_esercizio", "types": ["nodi", "tratte", "cavi"]}
    p = client.post(f"{base}/area-status", json=body, headers=h).json()
    assert (p["nodi"], p["tratte"], p["cavi"], p["confirmed"]) == (3, 2, 1, False)
    network = client.get(f"{base}/network", headers=h).json()
    assert {f["properties"]["status"] for f in network["nodes"]["features"]} == {"progetto"}
    assert client.post(f"{base}/area-status", json={**body, "confirm": True}, headers=h).json()["confirmed"] is True
    network = client.get(f"{base}/network", headers=h).json()
    by_code = {f["properties"]["code"]: f["properties"]["status"] for f in network["nodes"]["features"]}
    assert by_code == {"POP-001": "progetto", "PZ-001": "progetto", "ARM-001": "in_esercizio", "PTE-001": "in_esercizio", "PTE-002": "in_esercizio"}
    cables = {f["properties"]["code"]: f["properties"]["status"] for f in client.get(f"{base}/cables", headers=h).json()["features"]}
    assert cables == {"CV-001": "in_esercizio", "CV-002": "progetto"}
