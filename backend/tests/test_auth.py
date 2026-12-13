def test_login_wrong_password(client, admin_headers):
    r = client.post("/api/auth/token", data={"username": "admin@esempio.it", "password": "sbagliata"})
    assert r.status_code == 401


def test_me_requires_token(client):
    assert client.get("/api/auth/me").status_code == 401


def test_me(client, admin_headers):
    r = client.get("/api/auth/me", headers=admin_headers)
    assert r.status_code == 200
    assert r.json()["email"] == "admin@esempio.it"
    assert r.json()["is_admin"] is True


def test_login_email_case_insensitive(client, admin_headers):
    r = client.post("/api/auth/token", data={"username": "ADMIN@esempio.it", "password": "password123"})
    assert r.status_code == 200


def test_admin_creates_user(client, admin_headers):
    r = client.post(
        "/api/users",
        json={"email": "Nuovo@Esempio.it", "name": "Nuovo", "password": "password123"},
        headers=admin_headers,
    )
    assert r.status_code == 201
    assert r.json()["email"] == "nuovo@esempio.it"
    dup = client.post(
        "/api/users",
        json={"email": "nuovo@esempio.it", "name": "Altro", "password": "password123"},
        headers=admin_headers,
    )
    assert dup.status_code == 409


def test_non_admin_cannot_create_user(client, user_headers):
    r = client.post(
        "/api/users",
        json={"email": "x@esempio.it", "name": "X", "password": "password123"},
        headers=user_headers,
    )
    assert r.status_code == 403
