import pytest

from tests.test_fiber import _cable, net  # noqa: F401  (fixture)
from tests.test_incidents import _network_with_customers

M_PER_DEG = 83_480  # metri per grado di longitudine a 41,46° circa


def test_otdr_along_cable(client, net):  # noqa: F811
    h, base, ids = net["h"], net["base"], net["ids"]
    cable = _cable(client, net, "P", "A", fibers=24)
    seg = client.get(f"{base}/network", headers=h).json()["routes"]["features"][0]["properties"]["length_m"]
    shot = lambda **b: client.post(f"{base}/otdr", json={"cable_id": cable["id"], **b}, headers=h)  # noqa: E731

    r = shot(from_node_id=ids["P"], distance_m=100).json()
    assert r["coordinates"][0] == pytest.approx(12.9 + 100 / M_PER_DEG, abs=2e-5)
    assert r["previous_node"] == {"code": "POP-001", "distance_m": 100.0}
    assert r["next_node"]["code"] == "PZ-001" and r["next_node"]["distance_m"] == pytest.approx(seg - 100, abs=0.2)
    assert r["path_length_m"] == pytest.approx(2 * seg, abs=0.5) and r["beyond_end"] is False

    # Dall'altro estremo: sulla tratta Z-A, vicino all'armadio.
    r = shot(from_node_id=ids["A"], distance_m=50).json()
    assert r["coordinates"][0] == pytest.approx(12.904 - 50 / M_PER_DEG, abs=2e-5)
    assert r["previous_node"]["code"] == "ARM-001" and r["next_node"]["code"] == "PZ-001"

    # Eccesso di fibra del 2%: 102 m di fibra sono 100 m di cavo.
    assert shot(from_node_id=ids["P"], distance_m=102, excess_pct=2).json()["coordinates"][0] == pytest.approx(12.9 + 100 / M_PER_DEG, abs=2e-5)

    # Scorta di 20 m: 10 m arrotolati nel POP.
    client.patch(f"{base}/cables/{cable['id']}", json={"slack_m": 20}, headers=h)
    assert shot(from_node_id=ids["P"], distance_m=8).json()["where"] == "scorta"
    assert shot(from_node_id=ids["P"], distance_m=110).json()["coordinates"][0] == pytest.approx(12.9 + 100 / M_PER_DEG, abs=2e-5)

    far = shot(from_node_id=ids["P"], distance_m=5000).json()
    assert far["beyond_end"] is True and far["coordinates"] == [12.904, 41.46]
    assert shot(from_node_id=ids["T1"], distance_m=10).status_code == 422


def test_otdr_towards_building(client, net, lettore_headers):  # noqa: F811
    h, base = net["h"], net["base"]
    _network_with_customers(client, net)
    path = client.get(f"{base}/optical-paths", headers=h).json()
    near_t1 = next(p for p in path if p["pte_code"] == "PTE-001")
    total = near_t1["total_length_m"]
    body = {"building_id": near_t1["building_id"], "distance_m": total - 5}
    r = client.post(f"{base}/otdr", json=body, headers=lettore_headers)
    assert r.status_code == 200, r.text
    r = r.json()
    assert r["where"] == "collegamento" and r["previous_node"]["code"] == "PTE-001"
    assert r["path_length_m"] == pytest.approx(total, abs=1)
    # Sul cavo di distribuzione A-T1, oltre i 333 m del cavo di alimentazione.
    r = client.post(f"{base}/otdr", json={**body, "distance_m": 340}, headers=h).json()
    assert r["cable_code"] == "CV-002" and r["previous_node"]["code"] == "ARM-001"
