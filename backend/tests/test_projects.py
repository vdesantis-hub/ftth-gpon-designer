def test_project_crud(client, user_headers):
    r = client.post("/api/projects", json={"name": "Lotto 1", "municipality": "Latina"}, headers=user_headers)
    assert r.status_code == 201
    project = r.json()
    assert project["status"] == "bozza"
    assert project["building_count"] == 0
    assert project["bbox"] is None

    listed = client.get("/api/projects", headers=user_headers).json()
    assert [p["name"] for p in listed] == ["Lotto 1"]

    r = client.patch(f"/api/projects/{project['id']}", json={"status": "in progettazione"}, headers=user_headers)
    assert r.status_code == 200
    assert r.json()["status"] == "in progettazione"

    bad = client.patch(f"/api/projects/{project['id']}", json={"status": "boh"}, headers=user_headers)
    assert bad.status_code == 422

    assert client.delete(f"/api/projects/{project['id']}", headers=user_headers).status_code == 204
    assert client.get(f"/api/projects/{project['id']}", headers=user_headers).status_code == 404


def test_projects_require_login(client):
    assert client.get("/api/projects").status_code == 401
