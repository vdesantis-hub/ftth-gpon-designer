"""Muffole dentro i nodi (pozzetto, palo...) con le loro cartelle."""

import io

from openpyxl import load_workbook

from tests.test_fiber import _post, _splitter, net  # noqa: F401  (fixture)
from tests.test_splices import _setup, _url


def test_closure_in_pozzetto_with_trays(client, net):  # noqa: F811
    h, z = net["h"], net["ids"]["Z"]
    _setup(client, net)  # una giunzione automatica nel pozzetto Z

    # Una cartella già nel pozzetto: alla prima muffola ci entra dentro.
    _post(client, h, _url(net, f"/nodes/{z}/trays"), {"capacity": 6})
    plan = _post(client, h, _url(net, f"/nodes/{z}/closures"),
                 {"name": "Muffola A", "model": "96 fo", "max_trays": 4, "trays": 2, "tray_capacity": 12})
    assert plan["can_have_closures"] and plan["node_kind"] == "pozzetto"
    [c] = plan["closures"]
    assert c["number"] == 1 and c["name"] == "Muffola A" and c["trays"] == 3 and c["max_trays"] == 4
    assert [(t["number"], t["capacity"], t["closure_number"]) for t in plan["trays"]] == [(1, 6, 1), (2, 12, 1), (3, 12, 1)]
    assert plan["trays"][0]["label"] == "Muffola 1 · cartella 1"
    assert plan["splices"][0]["tray_label"] == "Muffola 1 · cartella 1" and plan["splices"][0]["tray_short"] == "M1·C1"

    # Senza dire dove, la cartella nuova va nella muffola; oltre il massimo no.
    plan = _post(client, h, _url(net, f"/nodes/{z}/trays"), {"capacity": 24})
    assert plan["trays"][-1]["closure_id"] == c["id"] and plan["trays"][-1]["number"] == 4
    r = client.post(_url(net, f"/nodes/{z}/trays"), json={"capacity": 12}, headers=h)
    assert r.status_code == 409 and "piene" in r.json()["detail"]

    # Seconda muffola: numerazione delle cartelle propria; una cartella si sposta tra le muffole.
    plan = _post(client, h, _url(net, f"/nodes/{z}/closures"), {"trays": 1})
    c2 = plan["closures"][1]
    assert c2["number"] == 2 and [t["label"] for t in plan["trays"] if t["closure_id"] == c2["id"]] == ["Muffola 2 · cartella 1"]
    moving = plan["trays"][1]["id"]
    r = client.patch(_url(net, f"/splice-trays/{moving}"), json={"closure_id": c2["id"]}, headers=h)
    assert r.status_code == 200, r.text
    plan = r.json()
    assert [t["number"] for t in plan["trays"] if t["closure_id"] == c["id"]] == [1, 2, 3]
    assert [t["number"] for t in plan["trays"] if t["closure_id"] == c2["id"]] == [1, 2]

    # Il massimo non può scendere sotto le cartelle presenti.
    assert client.patch(_url(net, f"/closures/{c['id']}"), json={"max_trays": 2}, headers=h).status_code == 409
    plan = client.patch(_url(net, f"/closures/{c['id']}"), json={"notes": "lato strada", "name": " "}, headers=h).json()
    assert plan["closures"][0]["notes"] == "lato strada" and plan["closures"][0]["name"] is None

    # La mappa sa che il pozzetto ha una muffola.
    nodes = client.get(f"{net['base']}/network", headers=h).json()["nodes"]["features"]
    assert next(n for n in nodes if n["id"] == z)["properties"]["closures"] == 2

    # Piano in Excel con muffola e cartella.
    wb = load_workbook(io.BytesIO(client.get(_url(net, f"/nodes/{z}/splices.xlsx"), headers=h).content))
    assert wb.active["A2"].value.startswith("2 muffole: M1 96 fo (3 cartelle); M2 (2 cartelle) · 5 cartelle")
    assert wb.active["A5"].value == "M1·C1"

    # Distinta materiali.
    bom = client.get(f"{net['base']}/bom", headers=h).json()
    assert any(r["item"].startswith("Muffola in pozzetto") and r["quantity"] == 2 for r in bom)

    # Tolta la prima muffola l'altra diventa la 1; la giunzione del percorso passa in un posto libero rimasto.
    plan = client.delete(_url(net, f"/closures/{c['id']}"), headers=h).json()
    assert [x["number"] for x in plan["closures"]] == [1] and plan["splices"][0]["tray_label"] == "Muffola 1 · cartella 1"
    assert all(t["closure_id"] == c2["id"] for t in plan["trays"])


def test_closure_rules_splitter_and_undo(client, net, tecnico_headers, lettore_headers):  # noqa: F811
    h, base, ids = net["h"], net["base"], net["ids"]
    z = ids["Z"]
    muf = _post(client, h, f"{base}/nodes", {"kind": "muffola", "coordinates": (12.9, 41.45)})["id"]
    ont = _post(client, h, f"{base}/nodes", {"kind": "ont", "coordinates": (12.91, 41.45)})["id"]
    assert client.post(_url(net, f"/nodes/{muf}/closures"), json={}, headers=h).status_code == 422
    assert client.post(_url(net, f"/nodes/{ont}/closures"), json={}, headers=h).status_code == 422

    # Nel pozzetto lo splitter va solo dopo aver messo la muffola.
    r = client.post(_url(net, f"/nodes/{z}/splitters"), json={"ratio": 8}, headers=h)
    assert r.status_code == 422 and "muffola" in r.json()["detail"]
    # Il tecnico può mettere muffole (come le cartelle), la consultazione no.
    assert client.post(_url(net, f"/nodes/{z}/closures"), json={}, headers=lettore_headers).status_code == 403
    _post(client, tecnico_headers, _url(net, f"/nodes/{z}/closures"), {"trays": 1})
    _splitter(client, net, "Z")

    # Annulla: tolto lo splitter, poi la muffola con la sua cartella.
    assert client.post(f"{base}/history/undo", json={}, headers=h).status_code == 200
    assert client.post(f"{base}/history/undo", json={}, headers=tecnico_headers).status_code == 200
    plan = client.get(_url(net, f"/nodes/{z}/splices"), headers=h).json()
    assert plan["closures"] == [] and plan["trays"] == []
    assert client.post(f"{base}/history/redo", json={}, headers=tecnico_headers).status_code == 200
    plan = client.get(_url(net, f"/nodes/{z}/splices"), headers=h).json()
    assert len(plan["closures"]) == 1 and len(plan["trays"]) == 1
