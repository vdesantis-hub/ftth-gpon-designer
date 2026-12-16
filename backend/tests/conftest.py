import os

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://ftth:ftth@localhost:5432/ftth_test")
os.environ.setdefault("SECRET_KEY", "chiave-di-test-lunga-almeno-trentadue-caratteri")

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.db import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
import hashlib  # noqa: E402
import secrets  # noqa: E402
from datetime import timedelta  # noqa: E402

from app.models import User, UserSession  # noqa: E402
from app.routers.auth import reset_ip_failures  # noqa: E402
from app.security import hash_password, now  # noqa: E402

BACKEND_DIR = os.path.dirname(os.path.dirname(__file__))


@pytest.fixture(scope="session", autouse=True)
def migrated_db():
    cfg = Config(os.path.join(BACKEND_DIR, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(BACKEND_DIR, "alembic"))
    command.upgrade(cfg, "head")
    yield


@pytest.fixture(autouse=True)
def clean_tables():
    yield
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE attachments, incidents, change_log, change_sets, audit_log, user_sessions, reference_layers, odf_fronts, odf_patches, odf_ports, odfs, splices, splice_trays, closures, link_fibers, links, splitters, cable_routes, cables, ducts, routes, nodes, buildings, projects, users RESTART IDENTITY CASCADE"))


PASSWORD = "Password-di-prova-42"


def _make_user(email: str, role: str) -> int:
    with SessionLocal() as db:
        user = User(email=email, name=email.split("@")[0], password_hash=hash_password(PASSWORD), role=role)
        db.add(user)
        db.commit()
        return user.id


def _session_headers(user_id: int) -> dict[str, str]:
    """Sessione creata direttamente (senza il passo del codice), usata con l'intestazione Bearer."""
    token = secrets.token_urlsafe(32)
    with SessionLocal() as db:
        t = now()
        db.add(UserSession(token_hash=hashlib.sha256(token.encode()).hexdigest(), user_id=user_id, last_seen_at=t,
                           expires_at=t + timedelta(hours=12)))
        db.commit()
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(autouse=True)
def reset_login_limits():
    reset_ip_failures()
    yield
    reset_ip_failures()


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def admin_headers(client):
    return _session_headers(_make_user("admin@esempio.it", "amministratore"))


@pytest.fixture
def user_headers(client):
    return _session_headers(_make_user("progettista@esempio.it", "progettista"))


@pytest.fixture
def tecnico_headers(client):
    return _session_headers(_make_user("tecnico@esempio.it", "tecnico"))


@pytest.fixture
def lettore_headers(client):
    return _session_headers(_make_user("lettore@esempio.it", "consultazione"))
