import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app.config import get_settings
from app.services import acs
from tests.test_fiber import T1, T2, _cable, _feed, _post, _splitter, net  # noqa: F401  (fixture)

ONT_A = (T1[0] + 0.0004, T1[1])
ONT_B = (T1[0] - 0.0004, T1[1])
ONT_C = (T2[0] + 0.0004, T2[1])


def _acs_ont(sn, status="online", rx=-20.5, cause=None, olt="olt1", lat=None, lng=None, desc=None):
    return {"id": f"{olt}/0/1/1:{sn[-1]}", "oltId": olt, "portPath": "0/1/1", "onuId": 1, "sn": sn, "status": status,
            "rxPower": rx, "oltRxPower": -24.0, "lastDownCause": cause, "description": desc, "lat": lat, "lng": lng}


@pytest.fixture
def fake_acs(monkeypatch):
    """ACS finto: i dati si cambiano in data[...] e la cache viene svuotata a ogni lettura."""
    s = get_settings()
    monkeypatch.setattr(s, "acs_url", "http://acs.test:7557")
    monkeypatch.setattr(s, "acs_token", "token-di-prova")
    monkeypatch.setattr(s, "acs_public_url", "https://acs.esempio.it")
    data = {"/api/onts": [], "/api/olts": [{"id": "olt1", "name": "OLT Latina", "reachable": True}], "/api/alarms?active=1": []}
    monkeypatch.setattr(acs, "_get", lambda path: data[path])
    acs.reset_cache()
    yield data
    acs.reset_cache()


def _monitoring(client, net):  # noqa: F811
    acs.reset_cache()
    r = client.get(f"{net['base']}/monitoring", headers=net["h"])
    assert r.status_code == 200, r.text
    return r.json()


def _network_with_onts(client, net):  # noqa: F811
    """POP → armadio (1:8) → PTE T1 (1:8) con due ONT, PTE T2 (1:8) con un ONT. Seriali negli attributi."""
    h, base, ids = net["h"], net["base"], net["ids"]
    _cable(client, net, "P", "A", fibers=24)
    _cable(client, net, "A", "T1", fibers=12)
    _cable(client, net, "A", "T2", fibers=12)
    l1, t1, t2 = _splitter(client, net, "A"), _splitter(client, net, "T1"), _splitter(client, net, "T2")
    _feed(client, net, l1["id"], {"olt": {"node_id": ids["P"], "port": 1}})
    _feed(client, net, t1["id"], {"splitter": {"splitter_id": l1["id"], "output": 1}})
    _feed(client, net, t2["id"], {"splitter": {"splitter_id": l1["id"], "output": 2}})
    for name, pte, coords, sn in (("OA", T1, ONT_A, "HWTC000000A1"), ("OB", T1, ONT_B, "HWTC000000B2"), ("OC", T2, ONT_C, "48575443000000C3")):
        ids[name] = _post(client, h, f"{base}/nodes", {"kind": "ont", "coordinates": coords, "attributes": {"acs_serial": sn}})["id"]
        _post(client, h, f"{base}/routes", {"laying": "aereo", "coordinates": [pte, coords]})
        _cable(client, net, "T1" if pte == T1 else "T2", name, fibers=1)
    client.patch(f"{base}/nodes/{ids['P']}", json={"attributes": {"pon_ports": 16, "acs_olt_id": "olt1"}}, headers=h)


def test_disabled_without_configuration(client, net):  # noqa: F811
    acs.reset_cache()
    assert client.get(f"{net['base']}/monitoring", headers=net["h"]).json() == {"enabled": False}


def test_normalize_serial():
    assert acs.normalize_sn("48575443-1A2B3C00") == "HWTC1A2B3C00"
    assert acs.normalize_sn(" hwtc1a2b3c00 (Mario)") == "HWTC1A2B3C00"


def test_status_levels_and_links(client, net, fake_acs):  # noqa: F811
    _network_with_onts(client, net)
    fake_acs["/api/onts"] = [
        _acs_ont("HWTC000000A1", rx=-19.2, desc="Rossi"),
        _acs_ont("HWTC000000B2", rx=-28.4),
        _acs_ont("HWTC000000C3", status="offline", cause="dying-gasp"),
    ]
    m = _monitoring(client, net)
    assert m["enabled"] and m["error"] is None
    by_code = {o["code"]: o for o in m["onts"]}
    assert [by_code[c]["level"] for c in ("ONT-001", "ONT-002", "ONT-003")] == ["ok", "segnale_basso", "spento"]
    a = by_code["ONT-001"]
    assert a["rx_power"] == -19.2 and a["description"] == "Rossi" and a["olt_name"] == "OLT Latina"
    assert a["link"] == "https://acs.esempio.it/#/cpe/olt1%2F0%2F1%2F1%3A1"
    assert "warning" not in a
    assert m["olts"][0]["code"] == "POP-001" and m["olts"][0]["onts_online"] == 2 and m["olts"][0]["onts_offline"] == 1
    # spento dal cliente: non è un guasto di fibra
    assert m["faults"] == []


def test_fault_on_common_element(client, net, fake_acs):  # noqa: F811
    _network_with_onts(client, net)
    # I due ONT del PTE nord offline per perdita di segnale, quello del PTE sud funziona: guasto tra armadio e PTE nord.
    fake_acs["/api/onts"] = [
        _acs_ont("HWTC000000A1", status="offline", cause="LOS"),
        _acs_ont("HWTC000000B2", status="offline", cause="LOSi/LOBi"),
        _acs_ont("HWTC000000C3"),
    ]
    m = _monitoring(client, net)
    assert len(m["faults"]) == 1
    f = m["faults"][0]
    assert f["kind"] == "comune" and f["count"] == 2 and f["label"] == "cavo CV-002" and f["upstream_label"] == "ARM-001"
    assert sorted(f["ont_codes"]) == ["ONT-001", "ONT-002"]
    assert f["geometry"]["type"] == "LineString"

    # Tutti offline: guasto sulla porta PON (o sull'OLT), prima del primo cavo.
    for o in fake_acs["/api/onts"]:
        o.update(status="offline", lastDownCause="LOS")
    f = _monitoring(client, net)["faults"][0]
    assert f["label"] == "porta PON 1 dell'OLT in POP-001" and f["count"] == 3 and f["upstream_label"] is None

    # Un solo cliente offline (unico ONT monitorato sotto T2): il guasto è dal cavo armadio-PTE sud in giù.
    for o in fake_acs["/api/onts"]:
        o.update(status="online", lastDownCause=None)
    fake_acs["/api/onts"][2].update(status="offline", lastDownCause="LOS")
    f = _monitoring(client, net)["faults"]
    assert len(f) == 1 and f[0]["kind"] == "singolo" and f[0]["label"] == "cavo CV-003" and f[0]["upstream_label"] == "ARM-001"
    assert f[0]["ont_codes"] == ["ONT-003"]


def test_wrong_olt_and_missing_serial(client, net, fake_acs):  # noqa: F811
    _network_with_onts(client, net)
    h, base, ids = net["h"], net["base"], net["ids"]
    fake_acs["/api/olts"].append({"id": "olt9", "name": "OLT Sezze", "reachable": False})
    fake_acs["/api/onts"] = [_acs_ont("HWTC000000A1", olt="olt9")]
    client.patch(f"{base}/nodes/{ids['OC']}", json={"attributes": {}}, headers=h)
    by_code = {o["code"]: o for o in _monitoring(client, net)["onts"]}
    assert "OLT Sezze" in by_code["ONT-001"]["warning"] and "POP-001" in by_code["ONT-001"]["warning"]
    assert by_code["ONT-002"]["level"] == "non_trovato"
    assert by_code["ONT-003"]["level"] == "senza_seriale"


def test_lists_and_match_by_position(client, net, fake_acs, lettore_headers):  # noqa: F811
    h, base = net["h"], net["base"]
    n1 = _post(client, h, f"{base}/nodes", {"kind": "ont", "coordinates": ONT_A})["id"]
    n2 = _post(client, h, f"{base}/nodes", {"kind": "ont", "coordinates": ONT_C})["id"]
    fake_acs["/api/onts"] = [
        _acs_ont("HWTC000000A1", lat=ONT_A[1] + 0.00005, lng=ONT_A[0], desc="Rossi"),   # ~5 m
        _acs_ont("HWTC000000Z9", lat=ONT_A[1] + 0.00010, lng=ONT_A[0]),                 # ~11 m, stesso nodo: perde
        _acs_ont("HWTC000000C3", lat=ONT_C[1] + 0.01, lng=ONT_C[0]),                    # troppo lontano
        _acs_ont("HWTC000000D4"),                                                       # senza posizione
    ]
    acs.reset_cache()
    lists = client.get(f"{base}/monitoring/acs", headers=h).json()
    assert len(lists["onts"]) == 4 and lists["olts"][0]["name"] == "OLT Latina"

    preview = client.post(f"{base}/monitoring/match", json={}, headers=h).json()
    assert [(p["node_id"], p["sn"]) for p in preview["pairs"]] == [(n1, "HWTC000000A1")]
    assert preview["applied"] is False
    # chi consulta non può abbinare
    assert client.post(f"{base}/monitoring/match", json={"apply": True}, headers=lettore_headers).status_code == 403
    assert client.post(f"{base}/monitoring/match", json={"apply": True}, headers=h).json()["applied"] is True
    nodes = {f["properties"]["id"]: f["properties"] for f in client.get(f"{base}/network", headers=h).json()["nodes"]["features"]}
    assert nodes[n1]["attributes"]["acs_serial"] == "HWTC000000A1" and "acs_serial" not in nodes[n2]["attributes"]
    acs.reset_cache()
    linked = {o["sn"]: o["linked_node_id"] for o in client.get(f"{base}/monitoring/acs", headers=h).json()["onts"]}
    assert linked["HWTC000000A1"] == n1 and linked["HWTC000000Z9"] is None
    # i dati di monitoraggio si leggono anche in sola consultazione
    assert client.get(f"{base}/monitoring", headers=lettore_headers).status_code == 200


class _FakeAcsHandler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        if self.headers.get("Authorization") != "Bearer giusto":
            self.send_response(403)
            self.end_headers()
            return
        body = json.dumps([] if self.path != "/api/olts" else [{"id": "olt1", "name": "OLT"}]).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def test_real_http_token_and_errors(monkeypatch):
    srv = HTTPServer(("127.0.0.1", 0), _FakeAcsHandler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    s = get_settings()
    try:
        monkeypatch.setattr(s, "acs_url", f"http://127.0.0.1:{srv.server_port}")
        monkeypatch.setattr(s, "acs_token", "giusto")
        acs.reset_cache()
        snap = acs.snapshot()
        assert snap.error is None and snap.olts[0]["name"] == "OLT"
        # token sbagliato: errore chiaro, restano i dati precedenti
        monkeypatch.setattr(s, "acs_token", "sbagliato")
        snap = acs.snapshot(force=True)
        assert "rifiuta il token" in snap.error and snap.olts[0]["name"] == "OLT"
        # ACS spento
        monkeypatch.setattr(s, "acs_url", "http://127.0.0.1:9")
        assert "non raggiungibile" in acs.snapshot(force=True).error
    finally:
        srv.shutdown()
        acs.reset_cache()


def test_unreachable_olt_or_stale_reading_is_unknown(client, net, fake_acs, monkeypatch):  # noqa: F811
    from datetime import datetime, timedelta, timezone
    _network_with_onts(client, net)
    now = datetime.now(timezone.utc)
    fresh = now.isoformat().replace("+00:00", "Z")
    old = (now - timedelta(hours=2)).isoformat().replace("+00:00", "Z")
    fake_acs["/api/onts"] = [
        {**_acs_ont("HWTC000000A1"), "updatedAt": fresh},
        {**_acs_ont("HWTC000000B2", status="offline", cause="LOS"), "updatedAt": old},
        {**_acs_ont("HWTC000000C3"), "updatedAt": "0001-01-01T00:00:00Z"},
    ]
    by_code = {o["code"]: o for o in _monitoring(client, net)["onts"]}
    assert by_code["ONT-001"]["level"] == "ok" and "unknown_reason" not in by_code["ONT-001"]
    assert by_code["ONT-002"]["level"] == "sconosciuto" and "min fa" in by_code["ONT-002"]["unknown_reason"]
    assert by_code["ONT-003"]["level"] == "ok"  # data mancante: nessun giudizio sull'età

    # OLT non raggiungibile: nessun ONT online o offline, nessun guasto calcolato.
    fake_acs["/api/olts"][0]["reachable"] = False
    for o in fake_acs["/api/onts"]:
        o.update(status="offline", lastDownCause="LOS", updatedAt=fresh)
    m = _monitoring(client, net)
    assert {o["level"] for o in m["onts"]} == {"sconosciuto"}
    assert "OLT Latina" in m["onts"][0]["unknown_reason"] and m["onts"][0]["warning"] == m["onts"][0]["unknown_reason"]
    assert m["faults"] == []
    pop = m["olts"][0]
    assert (pop["onts_online"], pop["onts_offline"], pop["onts_unknown"]) == (0, 0, 3)

    # ACS che non risponde da tempo: i dati in memoria non bastano per dire online.
    fake_acs["/api/olts"][0]["reachable"] = True
    for o in fake_acs["/api/onts"]:
        o.update(status="online", lastDownCause=None)
    acs.reset_cache()
    client.get(f"{net['base']}/monitoring", headers=net["h"])  # lettura riuscita
    acs._snapshot.fetched_at -= 600
    acs._last_try = 0
    monkeypatch.setattr(acs, "_get", lambda path: (_ for _ in ()).throw(acs.AcsError("ACS non raggiungibile")))
    m = client.get(f"{net['base']}/monitoring", headers=net["h"]).json()
    assert m["error"] and {o["level"] for o in m["onts"]} == {"sconosciuto"}
    assert "ACS non raggiungibile da 10 min" in m["onts"][0]["unknown_reason"]
