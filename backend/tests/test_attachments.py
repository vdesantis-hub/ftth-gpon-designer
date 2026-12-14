import io

from PIL import Image

from tests.test_fiber import net  # noqa: F401  (fixture)


def _jpeg(w: int, h: int) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (w, h), (200, 30, 30)).save(out, "JPEG")
    return out.getvalue()


def _upload(client, net, headers, name, data, target_type="node", target_id=None, caption=None):  # noqa: F811
    form = {"target_type": target_type, "target_id": str(target_id or net["ids"]["A"])}
    if caption:
        form["caption"] = caption
    return client.post(f"{net['base']}/attachments", data=form, files={"file": (name, data)}, headers=headers)


def test_upload_photo_thumbnail_and_download(client, net):  # noqa: F811
    h, base = net["h"], net["base"]
    r = _upload(client, net, h, "armadio.jpg", _jpeg(4000, 3000), caption="Armadio aperto")
    assert r.status_code == 201, r.text
    a = r.json()
    assert a["is_image"] and a["has_thumbnail"] and a["caption"] == "Armadio aperto"
    full = client.get(f"{base}/attachments/{a['id']}/file", headers=h)
    assert full.headers["content-type"] == "image/jpeg" and "inline" in full.headers["content-disposition"]
    assert max(Image.open(io.BytesIO(full.content)).size) == 2560
    thumb = client.get(f"{base}/attachments/{a['id']}/thumbnail", headers=h)
    assert max(Image.open(io.BytesIO(thumb.content)).size) == 320
    assert full.headers["x-content-type-options"] == "nosniff" and "sandbox" in full.headers["content-security-policy"]

    pdf = _upload(client, net, h, "verbale.pdf", b"%PDF-1.4 prova").json()
    assert not pdf["is_image"] and not pdf["has_thumbnail"]
    dl = client.get(f"{base}/attachments/{pdf['id']}/file", params={"download": True}, headers=h)
    assert dl.headers["content-disposition"].startswith("attachment")

    items = client.get(f"{base}/attachments", params={"target_type": "node", "target_id": net["ids"]["A"]}, headers=h).json()
    assert [i["filename"] for i in items] == ["armadio.jpg", "verbale.pdf"]
    assert client.get(f"{base}/attachments/counts", headers=h).json() == {"node": {str(net["ids"]["A"]): 2}}


def test_rejected_files_and_targets(client, net):  # noqa: F811
    h = net["h"]
    assert _upload(client, net, h, "pagina.html", b"<script>alert(1)</script>").status_code == 415
    assert _upload(client, net, h, "disegno.svg", b"<svg/>").status_code == 415
    assert _upload(client, net, h, "x.jpg", b"", ).status_code == 422
    assert _upload(client, net, h, "x.jpg", _jpeg(10, 10), target_id=999999).status_code == 404
    # Un file che non è davvero un'immagine resta com'è, senza miniatura.
    r = _upload(client, net, h, "finta.jpg", b"non sono una foto")
    assert r.status_code == 201 and r.json()["has_thumbnail"] is False


def test_roles_and_reattach_after_undo(client, net, tecnico_headers, lettore_headers):  # noqa: F811
    h, base, ids = net["h"], net["base"], net["ids"]
    assert _upload(client, net, lettore_headers, "a.jpg", _jpeg(10, 10)).status_code == 403
    mine = _upload(client, net, tecnico_headers, "a.jpg", _jpeg(10, 10), target_id=ids["T1"]).json()
    other = _upload(client, net, h, "b.jpg", _jpeg(10, 10), target_id=ids["T1"]).json()
    assert client.patch(f"{base}/attachments/{mine['id']}", json={"caption": "ok"}, headers=tecnico_headers).status_code == 200
    assert client.delete(f"{base}/attachments/{other['id']}", headers=tecnico_headers).status_code == 403
    assert client.delete(f"{base}/attachments/{mine['id']}", headers=tecnico_headers).status_code == 204

    # Cancellato il nodo e poi annullata la cancellazione, l'allegato è di nuovo lì.
    assert client.delete(f"{base}/nodes/{ids['T1']}", headers=h).status_code == 204
    assert client.post(f"{base}/history/undo", json={}, headers=h).status_code == 200
    items = client.get(f"{base}/attachments", params={"target_type": "node", "target_id": ids["T1"]}, headers=h).json()
    assert [i["id"] for i in items] == [other["id"]]
