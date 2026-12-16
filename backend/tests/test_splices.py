import io

from openpyxl import load_workbook

from tests.test_fiber import _cable, _feed, _post, _splitter, net  # noqa: F401  (fixture)


def _setup(client, net):  # noqa: F811
    """POP → pozzetto (giunto) → armadio: due cavi, uno splitter alimentato dall'OLT."""
    ids = net["ids"]
    c1 = _cable(client, net, "P", "Z", fibers=24)["properties"]["id"]
    c2 = _cable(client, net, "Z", "A", fibers=24)["properties"]["id"]
    s1 = _splitter(client, net, "A")
    fed = _feed(client, net, s1["id"], {"olt": {"node_id": ids["P"], "port": 1}})
    return c1, c2, s1, fed


def _url(net, path):  # noqa: F811
    return f"{net['base']}{path}"


def test_color_code():
    from app.services.splices import fiber_info

    # TIA/EIA-598
    assert fiber_info(1)["color"] == "blu" and fiber_info(1)["tube_color"] == "blu"
    assert fiber_info(2)["color"] == "arancione" and fiber_info(5)["color"] == "grigio" and fiber_info(12)["color"] == "acqua"
    f13 = fiber_info(13)
    assert f13["tube"] == 2 and f13["tube_color"] == "arancione" and f13["color"] == "blu"


def test_automatic_splices_fill_trays(client, net):  # noqa: F811
    h, z = net["h"], net["ids"]["Z"]
    c1, c2, _, fed = _setup(client, net)
    assert [f["cable_code"] for f in fed["fibers"]] == ["CV-001", "CV-002"]

    plan = client.get(_url(net, f"/nodes/{z}/splices"), headers=h).json()
    assert len(plan["splices"]) == 1
    s = plan["splices"][0]
    assert s["kind"] == "auto" and s["tray_id"] is None
    assert {s["a"]["cable_code"], s["b"]["cable_code"]} == {"CV-001", "CV-002"}
    assert s["a"]["fiber"] == 1 and s["a"]["color"] == "blu"
    assert {c["code"] for c in plan["cables"]} == {"CV-001", "CV-002"}
    cv1 = next(c for c in plan["cables"] if c["code"] == "CV-001")
    assert cv1["toward"] == "POP-001" and cv1["fibers"][0]["status"] == "giuntata" and cv1["fibers"][1]["status"] == "libera"

    plan = _post(client, h, _url(net, f"/nodes/{z}/trays"), {"capacity": 12})
    assert plan["trays"] == [{"id": plan["trays"][0]["id"], "number": 1, "capacity": 12, "used": 1,
                              "closure_id": None, "closure_number": None, "label": "Cartella 1"}]
    assert plan["splices"][0]["tray_number"] == 1 and plan["splices"][0]["position"] == 1
    assert client.post(_url(net, f"/nodes/{z}/trays"), json={"capacity": 10}, headers=h).status_code == 422

    # Nell'armadio la fibra termina sullo splitter: nessuna giunzione, stato "splitter".
    a_plan = client.get(_url(net, f"/nodes/{net['ids']['A']}/splices"), headers=h).json()
    assert a_plan["splices"] == []
    assert next(c for c in a_plan["cables"] if c["code"] == "CV-002")["fibers"][0]["status"] == "splitter"


def test_manual_splices(client, net):  # noqa: F811
    h, ids = net["h"], net["ids"]
    z = ids["Z"]
    c1, c2, _, _ = _setup(client, net)
    other = _cable(client, net, "A", "T1", fibers=12)["properties"]["id"]
    _post(client, h, _url(net, f"/nodes/{z}/trays"), {"capacity": 12})

    plan = _post(client, h, _url(net, f"/nodes/{z}/splices"), {"a": {"cable_id": c1, "fiber": 5}, "b": {"cable_id": c2, "fiber": 7}, "notes": "passante"})
    manual = next(s for s in plan["splices"] if s["kind"] == "manuale")
    assert manual["tray_number"] == 1 and manual["position"] == 2 and manual["notes"] == "passante"
    assert manual["a"]["color"] == "grigio"

    def bad(a, b, code=409):
        r = client.post(_url(net, f"/nodes/{z}/splices"), json={"a": a, "b": b}, headers=h)
        assert r.status_code == code, r.text
        return r.json()["detail"]

    assert "già giuntata" in bad({"cable_id": c1, "fiber": 5}, {"cable_id": c2, "fiber": 9})
    assert "già giuntata" in bad({"cable_id": c1, "fiber": 1}, {"cable_id": c2, "fiber": 9})
    assert "non esiste" in bad({"cable_id": c1, "fiber": 30}, {"cable_id": c2, "fiber": 9})
    assert "non arriva" in bad({"cable_id": other, "fiber": 1}, {"cable_id": c2, "fiber": 9})
    assert "se stessa" in bad({"cable_id": c1, "fiber": 3}, {"cable_id": c1, "fiber": 3})

    # Spostamento in una nuova cartella da 6, posizione 3.
    plan = _post(client, h, _url(net, f"/nodes/{z}/trays"), {"capacity": 6})
    tray2 = plan["trays"][1]["id"]
    r = client.patch(_url(net, f"/splices/{manual['id']}"), json={"tray_id": tray2, "position": 3}, headers=h)
    assert r.status_code == 200
    moved = next(s for s in r.json()["splices"] if s["id"] == manual["id"])
    assert moved["tray_number"] == 2 and moved["position"] == 3
    assert client.patch(_url(net, f"/splices/{manual['id']}"), json={"tray_id": tray2, "position": 7}, headers=h).status_code == 422
    auto = next(s for s in r.json()["splices"] if s["kind"] == "auto")
    assert client.patch(_url(net, f"/splices/{auto['id']}"), json={"tray_id": tray2, "position": 3}, headers=h).status_code == 409

    # Le giunzioni dei percorsi non si cancellano a mano; quelle manuali sì.
    assert client.delete(_url(net, f"/splices/{auto['id']}"), headers=h).status_code == 409
    plan = client.delete(_url(net, f"/splices/{manual['id']}"), headers=h).json()
    assert [s["kind"] for s in plan["splices"]] == ["auto"]

    # Eliminando la prima cartella le sue giunzioni passano nei posti liberi delle altre; la seconda diventa la numero 1.
    tray1 = plan["trays"][0]["id"]
    plan = client.delete(_url(net, f"/splice-trays/{tray1}"), headers=h).json()
    assert [t["number"] for t in plan["trays"]] == [1] and plan["trays"][0]["capacity"] == 6
    assert plan["splices"][0]["tray_id"] == plan["trays"][0]["id"]
    plan = client.delete(_url(net, f"/splice-trays/{plan['trays'][0]['id']}"), headers=h).json()
    assert plan["trays"] == [] and plan["splices"][0]["tray_id"] is None


def test_manual_fibers_are_reserved_and_auto_follow_links(client, net):  # noqa: F811
    h, ids = net["h"], net["ids"]
    z = ids["Z"]
    c1, c2, s1, _ = _setup(client, net)
    _post(client, h, _url(net, f"/nodes/{z}/splices"), {"a": {"cable_id": c1, "fiber": 2}, "b": {"cable_id": c2, "fiber": 2}})
    s2 = _splitter(client, net, "A")
    fed = _feed(client, net, s2["id"], {"olt": {"node_id": ids["P"], "port": 2}})
    assert [f["fiber"] for f in fed["fibers"]] == [3, 3]  # la 2 è impegnata dalla giunzione manuale
    plan = client.get(_url(net, f"/nodes/{z}/splices"), headers=h).json()
    assert sorted((s["kind"], s["a"]["fiber"]) for s in plan["splices"]) == [("auto", 1), ("auto", 3), ("manuale", 2)]

    # Scollegando lo splitter sparisce la sua giunzione automatica.
    assert client.delete(_url(net, f"/splitters/{s2['id']}/input"), headers=h).status_code == 204
    plan = client.get(_url(net, f"/nodes/{z}/splices"), headers=h).json()
    assert sorted((s["kind"], s["a"]["fiber"]) for s in plan["splices"]) == [("auto", 1), ("manuale", 2)]

    # Il cavo resta non eliminabile finché una sua fibra è in un percorso ottico.
    r = client.delete(_url(net, f"/cables/{c1}"), headers=h)
    assert r.status_code == 409  # la fibra 1 è ancora in un percorso


def test_capacity_and_excel(client, net):  # noqa: F811
    h, z = net["h"], net["ids"]["Z"]
    c1, c2, _, _ = _setup(client, net)
    plan = _post(client, h, _url(net, f"/nodes/{z}/trays"), {"capacity": 6})
    tray = plan["trays"][0]["id"]
    auto = plan["splices"][0]["id"]
    client.patch(_url(net, f"/splices/{auto}"), json={"tray_id": tray, "position": 6}, headers=h)
    assert client.patch(_url(net, f"/splice-trays/{tray}"), json={"capacity": 6}, headers=h).status_code == 200
    plan = client.patch(_url(net, f"/splice-trays/{tray}"), json={"capacity": 24}, headers=h).json()
    assert plan["trays"][0]["capacity"] == 24

    r = client.get(_url(net, f"/nodes/{z}/splices.xlsx"), headers=h)
    assert r.status_code == 200 and 'giunzioni_PZ-001.xlsx' in r.headers["content-disposition"]
    ws = load_workbook(io.BytesIO(r.content)).active
    assert ws["A4"].value == "Cartella"
    assert ws["A5"].value == 1 and ws["B5"].value == 6 and ws["F5"].value == "F1 blu"


def test_odf(client, net, tecnico_headers, lettore_headers):  # noqa: F811
    h, ids = net["h"], net["ids"]
    p, z = ids["P"], ids["Z"]
    c1, c2, _, _ = _setup(client, net)  # CV-001 POP→pozzetto (fibra 1 dall'OLT), CV-002 pozzetto→armadio

    assert client.post(_url(net, f"/nodes/{p}/odfs"), json={"capacity": 36}, headers=h).status_code == 422
    plan = _post(client, h, _url(net, f"/nodes/{p}/odfs"), {"capacity": 24, "name": "Sala 1"})
    odf = plan["odfs"][0]
    assert (odf["number"], odf["capacity"], odf["name"], odf["used"]) == (1, 24, "Sala 1", 0)

    # Attestazione automatica del cavo: tutte le 24 fibre sulle 24 porte, anche quella che va all'OLT.
    r = client.post(_url(net, f"/odfs/{odf['id']}/connect"), json={"cable_id": c1}, headers=h)
    assert r.status_code == 200, r.text
    odf = r.json()["odfs"][0]
    assert odf["used"] == 24 and odf["ports"][0]["port"] == 1 and odf["ports"][0]["end"]["fiber"] == 1
    assert odf["ports"][12]["end"]["tube"] == 2
    cv1 = next(c for c in r.json()["cables"] if c["id"] == c1)
    assert {f["status"] for f in cv1["fibers"]} == {"odf"}
    r = client.post(_url(net, f"/odfs/{odf['id']}/ports"), json={"cable_id": c1, "fiber": 3}, headers=h)
    assert r.status_code == 409 and "già attestata" in r.json()["detail"]

    # Una fibra sull'ODF non si giunta; liberata la porta, sì.
    plan = _post(client, h, _url(net, f"/nodes/{p}/odfs"), {"capacity": 12})
    odf2 = plan["odfs"][1]
    assert odf2["number"] == 2
    other = _cable(client, net, "P", "Z", fibers=12)["properties"]["id"]
    r = client.post(_url(net, f"/nodes/{p}/splices"), json={"a": {"cable_id": c1, "fiber": 5}, "b": {"cable_id": other, "fiber": 1}}, headers=h)
    assert r.status_code == 409 and "ODF" in r.json()["detail"]
    port5 = next(x for x in odf["ports"] if x["port"] == 5)
    assert client.delete(_url(net, f"/odf-ports/{port5['id']}"), headers=h).status_code == 200
    _post(client, h, _url(net, f"/nodes/{p}/splices"), {"a": {"cable_id": c1, "fiber": 5}, "b": {"cable_id": other, "fiber": 1}})
    # Ora la fibra 5 è giuntata: non va sull'ODF.
    r = client.post(_url(net, f"/odfs/{odf['id']}/ports"), json={"cable_id": c1, "fiber": 5, "port": 5}, headers=h)
    assert r.status_code == 409 and "giuntata" in r.json()["detail"]

    # Porta scelta a mano, porta occupata, porta oltre la capacità.
    plan = _post(client, h, _url(net, f"/odfs/{odf2['id']}/ports"), {"cable_id": other, "fiber": 2, "port": 7, "notes": "verso OLT"})
    p7 = plan["odfs"][1]["ports"][0]
    assert (p7["port"], p7["notes"], p7["end"]["color"]) == (7, "verso OLT", "arancione")
    assert client.post(_url(net, f"/odfs/{odf2['id']}/ports"), json={"cable_id": other, "fiber": 3, "port": 7}, headers=h).status_code == 409
    assert client.post(_url(net, f"/odfs/{odf2['id']}/ports"), json={"cable_id": other, "fiber": 3, "port": 13}, headers=h).status_code == 422
    # Non si riduce sotto la porta più alta usata.
    assert client.patch(_url(net, f"/odfs/{odf['id']}"), json={"capacity": 12}, headers=h).status_code == 409
    assert client.patch(_url(net, f"/odfs/{odf2['id']}"), json={"capacity": 48, "name": "Rack B"}, headers=h).json()["odfs"][1]["capacity"] == 48

    # Ruoli: il tecnico gestisce gli ODF, la consultazione no.
    r = client.post(_url(net, f"/odfs/{odf2['id']}/connect"), json={"cable_id": other, "count": 3}, headers=tecnico_headers)
    assert r.status_code == 200 and r.json()["odfs"][1]["used"] == 4
    assert client.post(_url(net, f"/nodes/{p}/odfs"), json={"capacity": 12}, headers=lettore_headers).status_code == 403

    # Excel del nodo e distinta.
    xlsx = client.get(_url(net, f"/nodes/{p}/splices.xlsx"), headers=h)
    ws = load_workbook(io.BytesIO(xlsx.content)).active
    values = [c for row in ws.iter_rows(values_only=True) for c in row if c]
    assert any(str(v).startswith("ODF ·") for v in values) and "Sala 1" in " ".join(str(v) for v in values)
    bom = client.get(_url(net, "/bom"), headers=h).json()
    items = {r["item"]: r["quantity"] for r in bom if r["category"] == "ODF"}
    assert items == {"ODF da 24 porte": 1, "ODF da 48 porte": 1}
    wb = load_workbook(io.BytesIO(client.get(_url(net, "/bom.xlsx"), headers=h).content))
    assert wb["ODF"].max_row == 1 + 23 + 4

    # Bretelle: porta 1 dell'ODF 1 con porta 7 dell'ODF 2, e una porta vuota con un'altra porta vuota.
    pa = {"odf_id": odf["id"], "port": 1}
    plan = _post(client, h, _url(net, f"/nodes/{p}/odf-patches"), {"a": pa, "b": {"odf_id": odf2["id"], "port": 7}, "notes": "verso OLT 1/1"})
    x = plan["patches"][0]
    assert (x["a"]["odf_number"], x["a"]["port"], x["a"]["end"]["fiber"]) == (1, 1, 1)
    assert (x["b"]["odf_number"], x["b"]["port"], x["b"]["end"]["fiber"], x["notes"]) == (2, 7, 2, "verso OLT 1/1")
    bad = client.post(_url(net, f"/nodes/{p}/odf-patches"), json={"a": {"odf_id": odf2["id"], "port": 7}, "b": {"odf_id": odf2["id"], "port": 30}}, headers=h)
    assert bad.status_code == 409 and "già una bretella" in bad.json()["detail"]
    assert client.post(_url(net, f"/nodes/{p}/odf-patches"), json={"a": pa, "b": pa}, headers=h).status_code in (409, 422)
    plan = _post(client, h, _url(net, f"/nodes/{p}/odf-patches"), {"a": {"odf_id": odf2["id"], "port": 40}, "b": {"odf_id": odf2["id"], "port": 41}},)
    assert plan["patches"][1]["a"]["end"] is None
    assert client.patch(_url(net, f"/odfs/{odf2['id']}"), json={"capacity": 24}, headers=h).status_code == 409
    z_odf = _post(client, h, _url(net, f"/nodes/{z}/odfs"), {"capacity": 12})["odfs"][0]
    assert client.post(_url(net, f"/nodes/{p}/odf-patches"), json={"a": {"odf_id": odf["id"], "port": 2}, "b": {"odf_id": z_odf["id"], "port": 1}}, headers=h).status_code == 422
    xlsx = client.get(_url(net, f"/nodes/{p}/splices.xlsx"), headers=h)
    text = " ".join(str(c) for row in load_workbook(io.BytesIO(xlsx.content)).active.iter_rows(values_only=True) for c in row if c)
    assert "ODF 2 porta 7 (CV-003 F2)" in text and "2 bretelle" in text
    assert {r["item"]: r["quantity"] for r in client.get(_url(net, "/bom"), headers=h).json()}["Bretelle ottiche"] == 2
    removed = client.delete(_url(net, f"/odf-patches/{plan['patches'][1]['id']}"), headers=h).json()
    assert len(removed["patches"]) == 1

    # Eliminando il primo ODF (e la sua bretella) il secondo diventa il numero 1; nell'ONT non si mette.
    plan = client.delete(_url(net, f"/odfs/{odf['id']}"), headers=h).json()
    assert [(o["number"], o["name"]) for o in plan["odfs"]] == [(1, "Rack B")] and plan["patches"] == []
    ont = _post(client, h, f"{net['base']}/nodes", {"kind": "ont", "coordinates": [12.5, 41.9]})["id"]
    assert client.post(_url(net, f"/nodes/{ont}/odfs"), json={"capacity": 12}, headers=h).status_code == 422


def test_tube_colors(client, net):  # noqa: F811
    """Fibre per tubetto e colori dei tubetti scelti nella scheda del cavo, usati anche nel piano di giunzione."""
    h, z = net["h"], net["ids"]["Z"]
    c1, c2, _, _ = _setup(client, net)
    cable = client.get(f"{net['base']}/cables", headers=h).json()["features"][0]["properties"]
    assert cable["fibers_per_tube"] == 12 and not cable["custom_tube_colors"]
    assert [(t["tube"], t["color"], t["first"], t["last"]) for t in cable["tubes"]] == [(1, "blu", 1, 12), (2, "arancione", 13, 24)]

    r = client.patch(f"{net['base']}/cables/{c1}", json={"fibers_per_tube": 6, "tube_colors": ["rosso", "verde", "nero", "giallo", "viola"]}, headers=h)
    assert r.status_code == 200, r.text
    p = r.json()["properties"]
    assert p["custom_tube_colors"] and [t["color"] for t in p["tubes"]] == ["rosso", "verde", "nero", "giallo"]
    assert p["tubes"][1]["first"] == 7 and p["tubes"][1]["hex"] == "#2f9e44"

    plan = client.get(_url(net, f"/nodes/{z}/splices"), headers=h).json()
    f8 = next(c for c in plan["cables"] if c["id"] == c1)["fibers"][7]
    assert (f8["tube"], f8["tube_color"], f8["color"]) == (2, "verde", "arancione")

    assert client.patch(f"{net['base']}/cables/{c1}", json={"tube_colors": ["fucsia"]}, headers=h).status_code == 422
    assert client.patch(f"{net['base']}/cables/{c1}", json={"fibers_per_tube": 5}, headers=h).status_code == 422
    p = client.patch(f"{net['base']}/cables/{c1}", json={"tube_colors": None}, headers=h).json()["properties"]
    assert not p["custom_tube_colors"] and [t["color"] for t in p["tubes"]] == ["blu", "arancione", "verde", "marrone"]


def test_plan_lists_node_splitters(client, net):  # noqa: F811
    """Vista a colonne: gli splitter del nodo con ingresso (fibra in arrivo) e uscite."""
    h, ids = net["h"], net["ids"]
    _, c2, s1, _ = _setup(client, net)
    plan = client.get(_url(net, f"/nodes/{ids['A']}/splices"), headers=h).json()
    assert len(plan["splitters"]) == 1
    sp = plan["splitters"][0]
    assert sp["id"] == s1["id"] and sp["ratio"] == 8 and sp["number"] == 1
    assert "porta PON 1" in sp["input"]["source"]
    assert sp["input"]["end"]["cable_id"] == c2 and sp["input"]["end"]["fiber"] == 1
    assert [o["output"] for o in sp["outputs"]] == list(range(1, 9))
    assert all(o["target"] is None for o in sp["outputs"])
    assert plan["units_served"] == 0
    # Nel pozzetto non ci sono splitter.
    assert client.get(_url(net, f"/nodes/{ids['Z']}/splices"), headers=h).json()["splitters"] == []


def test_odf_port_card(client, net, tecnico_headers, lettore_headers):  # noqa: F811
    """Scheda della porta ODF: retro (fibra), fronte (porta PON, altro ODF, splitter) e note salvati insieme."""
    h, ids = net["h"], net["ids"]
    p = ids["P"]
    c1, _, _, _ = _setup(client, net)  # la porta PON 1 del POP alimenta lo splitter dell'armadio
    sp = _splitter(client, net, "P", ratio=4)
    plan = _post(client, h, _url(net, f"/nodes/{p}/odfs"), {"capacity": 12, "name": "Sala"})
    plan = _post(client, h, _url(net, f"/nodes/{p}/odfs"), {"capacity": 12})
    o1, o2 = plan["odfs"][0]["id"], plan["odfs"][1]["id"]
    assert [x["port"] for x in plan["pon_ports"]] == [1]

    def save(odf, port, body, expected=200, headers=h):
        r = client.put(_url(net, f"/odfs/{odf}/ports/{port}"), json=body, headers=headers)
        assert r.status_code == expected, r.text
        return r.json()

    # Retro + fronte PON + note in una volta.
    plan = save(o1, 1, {"back": {"cable_id": c1, "fiber": 1}, "front": {"kind": "pon", "olt_port": 1}, "notes": "OLT slot 1"})
    odf = plan["odfs"][0]
    assert odf["used"] == 1 and odf["ports"][0]["end"]["fiber"] == 1 and odf["ports"][0]["notes"] == "OLT slot 1"
    f = odf["fronts"][0]
    assert (f["port"], f["kind"], f["olt_port"]) == (1, "pon", 1) and f["label"].startswith("Porta PON 1 → splitter 1:8")
    # La stessa porta PON non va su due porte; la stessa fibra nemmeno.
    assert "già sulla porta 1" in client.put(_url(net, f"/odfs/{o1}/ports/2"), json={"front": {"kind": "pon", "olt_port": 1}}, headers=h).json()["detail"]
    save(o1, 2, {"back": {"cable_id": c1, "fiber": 1}}, 409)
    # Una richiesta sbagliata non cambia niente.
    plan = save(o1, 1, {"back": {"cable_id": c1, "fiber": 2}, "front": {"kind": "splitter", "splitter_id": sp["id"], "splitter_port": 9}}, 422)
    plan = client.get(_url(net, f"/nodes/{p}/splices"), headers=h).json()
    assert plan["odfs"][0]["ports"][0]["end"]["fiber"] == 1 and plan["odfs"][0]["fronts"][0]["kind"] == "pon"

    # Fronte su uno splitter del nodo: ingresso e uscite, una porta di splitter una volta sola.
    plan = save(o1, 2, {"back": {"cable_id": c1, "fiber": 2}, "front": {"kind": "splitter", "splitter_id": sp["id"], "splitter_port": 0}})
    assert plan["odfs"][0]["fronts"][1]["label"] == "Splitter 1 (1:4) · ingresso"
    save(o1, 3, {"front": {"kind": "splitter", "splitter_id": sp["id"], "splitter_port": 0}}, 409)
    plan = save(o1, 3, {"front": {"kind": "splitter", "splitter_id": sp["id"], "splitter_port": 4}})
    assert plan["odfs"][0]["fronts"][2]["label"] == "Splitter 1 (1:4) · uscita 4"

    # Fronte verso un altro ODF = bretella; cambiandolo la bretella si sposta o sparisce.
    plan = save(o1, 4, {"front": {"kind": "odf", "odf_id": o2, "port": 5}, "notes": "bretella gialla"})
    x = plan["patches"][0]
    assert (x["a"]["odf_id"], x["a"]["port"], x["b"]["odf_id"], x["b"]["port"]) == (o1, 4, o2, 5)
    save(o2, 6, {"front": {"kind": "odf", "odf_id": o1, "port": 4}}, 409)  # la porta 4 ha già una bretella
    save(o2, 6, {"front": {"kind": "odf", "odf_id": o1, "port": 1}}, 409)  # la porta 1 ha già la PON
    plan = save(o1, 4, {"front": {"kind": "odf", "odf_id": o2, "port": 8}, "notes": "bretella gialla"})
    assert len(plan["patches"]) == 1 and plan["patches"][0]["b"]["port"] == 8
    # Salvare di nuovo la porta dall'altro lato non duplica la bretella.
    plan = save(o2, 8, {"front": {"kind": "odf", "odf_id": o1, "port": 4}})
    assert len(plan["patches"]) == 1
    plan = save(o1, 4, {"front": {"kind": "nessuno"}})
    assert plan["patches"] == [] and [f["port"] for f in plan["odfs"][0]["fronts"]] == [1, 2, 3]

    # Svuotare la porta: niente fibra, niente fronte, niente note.
    plan = save(o1, 2, {"front": {"kind": "nessuno"}})
    assert [q["port"] for q in plan["odfs"][0]["ports"]] == [1] and [f["port"] for f in plan["odfs"][0]["fronts"]] == [1, 3]
    # Capienza: non scende sotto la porta usata dal fronte.
    save(o2, 12, {"front": {"kind": "pon", "olt_port": 2}})
    assert client.patch(_url(net, f"/odfs/{o2}"), json={"capacity": 12}, headers=h).status_code == 200
    save(o1, 13, {"front": {"kind": "pon", "olt_port": 3}}, 422)

    # Excel: colonna Fronte.
    xlsx = client.get(_url(net, f"/nodes/{p}/splices.xlsx"), headers=h)
    text = " ".join(str(c) for row in load_workbook(io.BytesIO(xlsx.content)).active.iter_rows(values_only=True) for c in row if c)
    assert "Fronte" in text and "Porta PON 1" in text and "Splitter 1 (1:4) · uscita 4" in text and "OLT slot 1" in text
    # Il tecnico salva la porta, la consultazione no.
    save(o1, 6, {"notes": "provata"}, 200, tecnico_headers)
    save(o1, 5, {"front": {"kind": "pon", "olt_port": 5}}, 403, lettore_headers)
