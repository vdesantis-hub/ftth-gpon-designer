import time
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

from app import totp
from app.db import SessionLocal
from app.main import app
from app.models import User, UserSession
from app.security import now, password_problems
from tests.conftest import PASSWORD, _make_user

CSRF = {"X-FTTH": "1"}


@pytest.fixture
def web():
    """Client come il browser: HTTPS, cookie di sessione."""
    with TestClient(app, base_url="https://testserver") as c:
        yield c


def _code(email: str, offset: int = 0) -> str:
    with SessionLocal() as db:
        user = db.query(User).filter(User.email == email).one()
        return totp.code_at(user.totp_secret, time.time() + offset)


def _enroll(web, email: str, password: str = PASSWORD) -> dict:
    r = web.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["step"] == "attivazione" and body["qr"].startswith("data:image/svg+xml")
    assert body["otpauth_uri"].startswith("otpauth://totp/")
    r = web.post("/api/auth/login/verify", json={"pending": body["pending"], "code": totp.code_at(body["secret"])})
    assert r.status_code == 200, r.text
    return r.json()


def test_password_policy():
    assert password_problems("corta")
    assert password_problems("tuttominuscolemaunpo")  # un solo tipo di carattere
    assert password_problems("Mario-Rossi-2026!", "mario@esempio.it", "Mario Rossi")
    assert password_problems("Password123")
    assert not password_problems("Fibra-Ottica-Roma-77")


def test_full_login_with_app_and_recovery(web, client):
    _make_user("admin@esempio.it", "amministratore")
    assert web.get("/api/auth/me").status_code == 401
    done = _enroll(web, "admin@esempio.it")
    assert done["step"] == "fatto" and done["user"]["role"] == "amministratore"
    codes = done["recovery_codes"]
    assert len(codes) == 10 and len(set(codes)) == 10
    cookie = web.cookies.get("ftth_session")
    assert cookie
    me = web.get("/api/auth/me").json()
    assert me["email"] == "admin@esempio.it" and "utenti" in me["permissions"] and me["totp_enabled"]

    # Scrittura dal browser: serve l'intestazione anti-CSRF.
    assert web.post("/api/projects", json={"name": "X"}).status_code == 403
    assert web.post("/api/projects", json={"name": "X"}, headers=CSRF).status_code == 201

    # Uscita: la sessione non vale più.
    assert web.post("/api/auth/logout", headers=CSRF).status_code == 204
    assert client.get("/api/auth/me", cookies={"ftth_session": cookie}).status_code == 401

    # Secondo accesso: password, poi codice; lo stesso codice non vale due volte.
    r = web.post("/api/auth/login", json={"email": "ADMIN@esempio.it", "password": PASSWORD})
    assert r.json()["step"] == "codice" and "secret" not in r.json()
    pending = r.json()["pending"]
    used = _code("admin@esempio.it", 0)
    with SessionLocal() as db:  # il codice dell'attivazione è già stato usato in questo intervallo
        db.execute(update(User).values(totp_last_step=totp.current_step() - 2))
        db.commit()
    assert web.post("/api/auth/login/verify", json={"pending": pending, "code": used}).status_code == 200
    web.post("/api/auth/logout", headers=CSRF)
    pending = web.post("/api/auth/login", json={"email": "admin@esempio.it", "password": PASSWORD}).json()["pending"]
    assert web.post("/api/auth/login/verify", json={"pending": pending, "code": used}).status_code == 401

    # Codice di recupero: vale una volta sola.
    r = web.post("/api/auth/login/verify", json={"pending": pending, "code": codes[0]})
    assert r.status_code == 200 and r.json()["recovery_codes_left"] == 9
    web.post("/api/auth/logout", headers=CSRF)
    pending = web.post("/api/auth/login", json={"email": "admin@esempio.it", "password": PASSWORD}).json()["pending"]
    assert web.post("/api/auth/login/verify", json={"pending": pending, "code": codes[0]}).status_code == 401
    assert web.post("/api/auth/login/verify", json={"pending": "falso", "code": "123456"}).status_code == 401


def test_wrong_password_and_lockout(web, client):
    _make_user("admin@esempio.it", "amministratore")
    assert web.post("/api/auth/login", json={"email": "nessuno@esempio.it", "password": "x"}).status_code == 401
    for _ in range(5):
        assert web.post("/api/auth/login", json={"email": "admin@esempio.it", "password": "sbagliata"}).status_code == 401
    r = web.post("/api/auth/login", json={"email": "admin@esempio.it", "password": PASSWORD})
    assert r.status_code == 423 and "bloccato" in r.json()["detail"]


def test_session_expires_when_idle(web):
    _make_user("admin@esempio.it", "amministratore")
    _enroll(web, "admin@esempio.it")
    assert web.get("/api/auth/me").status_code == 200
    with SessionLocal() as db:
        db.execute(update(UserSession).values(last_seen_at=now() - timedelta(minutes=61)))
        db.commit()
    r = web.get("/api/auth/me")
    assert r.status_code == 401 and "scaduta" in r.json()["detail"]


def test_new_user_must_change_password(web, client, admin_headers):
    r = client.post("/api/users", json={"email": "Nuovo@Esempio.it", "name": "Nuovo Utente", "role": "tecnico"}, headers=admin_headers)
    assert r.status_code == 201, r.text
    temp = r.json()["temporary_password"]
    assert r.json()["email"] == "nuovo@esempio.it" and r.json()["role"] == "tecnico"
    assert client.post("/api/users", json={"email": "nuovo@esempio.it", "name": "Altro"}, headers=admin_headers).status_code == 409

    done = _enroll(web, "nuovo@esempio.it", temp)
    assert done["user"]["must_change_password"] is True
    assert web.get("/api/projects").status_code == 403
    weak = web.post("/api/auth/password", json={"current_password": temp, "new_password": "corta"}, headers=CSRF)
    assert weak.status_code == 422
    assert web.post("/api/auth/password", json={"current_password": "sbagliata", "new_password": "Fibra-Ottica-Roma-77"}, headers=CSRF).status_code == 401
    assert web.post("/api/auth/password", json={"current_password": temp, "new_password": "Fibra-Ottica-Roma-77"}, headers=CSRF).status_code == 204
    assert web.get("/api/projects").status_code == 200


def test_roles_and_permissions(client, admin_headers, user_headers, tecnico_headers, lettore_headers):
    pid = client.post("/api/projects", json={"name": "Rete"}, headers=user_headers).json()["id"]
    base = f"/api/projects/{pid}"
    node = client.post(f"{base}/nodes", json={"kind": "muffola", "coordinates": [12.5, 41.9]}, headers=user_headers).json()["id"]

    # Consultazione: legge e stampa, non modifica.
    assert client.get(f"{base}/network", headers=lettore_headers).status_code == 200
    assert client.post("/api/projects", json={"name": "No"}, headers=lettore_headers).status_code == 403
    assert client.post(f"{base}/nodes/{node}/trays", json={"capacity": 12}, headers=lettore_headers).status_code == 403
    assert client.get(f"{base}/export/geojson", headers=lettore_headers).status_code == 200

    # Tecnico: cartelle, giunzioni e note dei nodi; niente disegno.
    assert client.post(f"{base}/nodes/{node}/trays", json={"capacity": 12}, headers=tecnico_headers).status_code == 201
    assert client.patch(f"{base}/nodes/{node}", json={"notes": "Muffola rifatta"}, headers=tecnico_headers).status_code == 200
    assert client.patch(f"{base}/nodes/{node}", json={"coordinates": [12.6, 41.9]}, headers=tecnico_headers).status_code == 403
    assert client.post(f"{base}/nodes", json={"kind": "pte", "coordinates": [12.5, 41.9]}, headers=tecnico_headers).status_code == 403
    assert client.delete(f"{base}/nodes/{node}", headers=tecnico_headers).status_code == 403

    # Solo l'amministratore gestisce gli utenti e legge il registro.
    for h in (user_headers, tecnico_headers, lettore_headers):
        assert client.get("/api/users", headers=h).status_code == 403
        assert client.get("/api/audit", headers=h).status_code == 403
    assert client.get("/api/users", headers=admin_headers).status_code == 200
    log = client.get("/api/audit", headers=admin_headers).json()
    assert any(e["action"] == "modifica" and e["user_email"] == "tecnico@esempio.it" and "trays" in e["detail"] for e in log)


def test_admin_user_management(web, client, admin_headers):
    admins = client.get("/api/users", headers=admin_headers).json()
    me = admins[0]["id"]
    # Non si può togliere l'ultimo amministratore.
    assert client.patch(f"/api/users/{me}", json={"role": "progettista"}, headers=admin_headers).status_code == 409
    assert client.patch(f"/api/users/{me}", json={"active": False}, headers=admin_headers).status_code == 409

    uid = _make_user("progettista@esempio.it", "progettista")
    _enroll(web, "progettista@esempio.it")
    assert web.get("/api/auth/me").status_code == 200
    # Disattivato: la sessione si chiude e non entra più.
    assert client.patch(f"/api/users/{uid}", json={"active": False}, headers=admin_headers).json()["active"] is False
    assert web.get("/api/auth/me").status_code == 401
    assert web.post("/api/auth/login", json={"email": "progettista@esempio.it", "password": PASSWORD}).status_code == 401
    client.patch(f"/api/users/{uid}", json={"active": True}, headers=admin_headers)

    # Telefono perso: l'amministratore azzera la verifica, al prossimo accesso si riattiva.
    assert client.post(f"/api/users/{uid}/reset-2fa", headers=admin_headers).json()["totp_enabled"] is False
    assert web.post("/api/auth/login", json={"email": "progettista@esempio.it", "password": PASSWORD}).json()["step"] == "attivazione"

    temp = client.post(f"/api/users/{uid}/reset-password", headers=admin_headers).json()["temporary_password"]
    assert not password_problems(temp)
    roles = client.get("/api/users/roles", headers=admin_headers).json()
    assert [r["role"] for r in roles] == ["amministratore", "progettista", "tecnico", "consultazione"]
    actions = {e["action"] for e in client.get("/api/audit", headers=admin_headers).json()}
    assert {"accesso", "verifica_attivata", "utente_modificato", "verifica_azzerata", "password_reimpostata"} <= actions


def test_change_email(client, admin_headers, user_headers):
    users = client.get("/api/users", headers=admin_headers).json()
    other = next(u for u in users if u["role"] == "progettista")
    admin = next(u for u in users if u["role"] == "amministratore")
    r = client.patch(f"/api/users/{other['id']}", json={"email": "Nuova.Email@Azienda.it"}, headers=admin_headers)
    assert r.status_code == 200 and r.json()["email"] == "nuova.email@azienda.it"
    assert client.patch(f"/api/users/{admin['id']}", json={"email": "nuova.email@azienda.it"}, headers=admin_headers).status_code == 409
    assert client.patch(f"/api/users/{admin['id']}", json={"email": "non-valida"}, headers=admin_headers).status_code == 422
    assert client.patch(f"/api/users/{admin['id']}", json={"email": "x@y.it"}, headers=user_headers).status_code == 403
