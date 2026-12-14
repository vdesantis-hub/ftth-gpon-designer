import io
import json

import pytest
from openpyxl import load_workbook

from tests.test_fiber import T1, T2, _cable, _feed, _post, _splitter, net  # noqa: F401  (fixture)


@pytest.fixture
def designed(client, net):  # noqa: F811
    """Rete completa: POP → armadio (1:8) → due PTE (1:8), tre edifici."""
    ids, h, base = net["ids"], net["h"], net["base"]
    _cable(client, net, "P", "A", fibers=24, slack_m=20)
    _cable(client, net, "A", "T1", fibers=12)
    _cable(client, net, "A", "T2", fibers=12)
    l1 = _splitter(client, net, "A")
    t1 = _splitter(client, net, "T1")
    _splitter(client, net, "T2")  # non alimentato
    _feed(client, net, l1["id"], {"olt": {"node_id": ids["P"], "port": 1}})
    _feed(client, net, t1["id"], {"splitter": {"splitter_id": l1["id"], "output": 1}})
    features = [
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [T1[0] + 0.0003, T1[1]]}, "properties": {"ui": 4, "via": "Via Uno"}},
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [T2[0] - 0.0003, T2[1]]}, "properties": {"ui": 2, "via": "Via Due"}},
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [12.99, 41.47]}, "properties": {"ui": 1, "via": "Via Lontana"}},
    ]
    client.post(f"{base}/buildings/import", files={"file": ("b.geojson", json.dumps({"type": "FeatureCollection", "features": features}).encode())}, headers=h)
    _post(client, h, f"{base}/buildings/assign-pte", {"max_distance_m": 100}, expected=200)
    return net


def test_default_rules_and_update(client, designed):
    h, base = designed["h"], designed["base"]
    rules = client.get(f"{base}/rules", headers=h).json()
    assert rules["olt_class"] == "C++" and rules["budget_db"] == 35.0 and rules["level1_ratio"] == 8
    rules["budget_db"] = 20
    assert client.put(f"{base}/rules", json=rules, headers=h).json()["budget_db"] == 20
    assert client.put(f"{base}/rules", json={**rules, "fiber_db_per_km": -1}, headers=h).status_code == 422


def test_budget_breakdown(client, designed):
    h, base = designed["h"], designed["base"]
    data = client.get(f"{base}/budget", headers=h).json()
    ok = next(r for r in data["rows"] if r["address"] == "Via Uno")
    assert ok["status"] == "ok"
    assert ok["splitters_db"] == 21.0
    assert ok["connectors"] == 6 and ok["connectors_db"] == 3.0
    assert ok["margin_db"] == 3.0
    expected_fiber = round(ok["total_length_m"] / 1000 * 0.35, 2)
    assert ok["fiber_db"] == pytest.approx(expected_fiber, abs=0.01)
    assert ok["total_db"] == pytest.approx(21 + 3 + 3 + expected_fiber, abs=0.02)
    assert ok["reserve_db"] == pytest.approx(35 - ok["total_db"], abs=0.01)
    statuses = {r["address"]: r["status"] for r in data["rows"]}
    assert statuses["Via Due"] == "incompleto" and statuses["Via Lontana"] == "incompleto"
    assert data["summary"]["ok"] == 1 and data["summary"]["incompleti"] == 2

    # Con un budget più stretto lo stesso edificio va fuori budget.
    rules = client.get(f"{base}/rules", headers=h).json()
    client.put(f"{base}/rules", json={**rules, "budget_db": 25}, headers=h)
    row = next(r for r in client.get(f"{base}/budget", headers=h).json()["rows"] if r["address"] == "Via Uno")
    assert row["status"] == "fuori budget"
    detail = client.get(f"{base}/buildings/{row['building_id']}/optical-path", headers=h).json()
    assert detail["budget"]["status"] == "fuori budget"


def test_checks(client, designed):
    h, base, ids = designed["h"], designed["base"], designed["ids"]
    # Rapporto eccessivo: un 1:16 sotto l'1:8 fa 1:128.
    big = _post(client, h, f"{base}/nodes/{ids['T1']}/splitters", {"ratio": 16})
    level1 = next(s["id"] for s in client.get(f"{base}/splitters", headers=h).json() if s["level"] == 1)
    _feed(client, designed, big["id"], {"splitter": {"splitter_id": level1, "output": 3}})
    data = client.get(f"{base}/checks", headers=h).json()
    codes = [i["code"] for i in data["issues"]]
    assert "splitter_non_alimentato" in codes
    assert "rapporto_pon" in codes
    assert "edificio_senza_pte" in codes
    assert "percorso_incompleto" in codes
    assert data["errors"] >= 2
    # Gli errori vengono prima degli avvisi e hanno coordinate.
    severities = [i["severity"] for i in data["issues"]]
    assert severities == sorted(severities, key=lambda s: s != "errore")
    assert all(i["coordinates"] for i in data["issues"])


def test_bom_and_excel(client, designed):
    h, base = designed["h"], designed["base"]
    bom = client.get(f"{base}/bom", headers=h).json()
    items = {(r["category"], r["item"]): r for r in bom}
    assert items[("Infrastruttura", "Scavo tradizionale")]["unit"] == "m"
    assert items[("Cavi ottici", "Cavo 24 fibre G.657A2")]["quantity"] == pytest.approx(2 * 167 + 20, abs=3)
    assert items[("Splitter", "Splitter PLC 1:8")]["quantity"] == 3
    assert items[("Nodi", "PTE")]["quantity"] == 2
    assert items[("Collegamenti d'utente", "Unità immobiliari servite")]["quantity"] == 6

    r = client.get(f"{base}/bom.xlsx", headers=h)
    assert r.status_code == 200
    assert "attachment" in r.headers["content-disposition"]
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ["Distinta materiali", "Budget ottico", "Controlli", "Giunzioni", "ODF", "Regole"]
    assert wb["Distinta materiali"]["A1"].value == "Categoria"
    assert wb["Budget ottico"].max_row == 4
