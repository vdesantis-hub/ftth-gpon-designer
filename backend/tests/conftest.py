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
from app.models import User  # noqa: E402
from app.security import hash_password  # noqa: E402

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
        conn.execute(text("TRUNCATE reference_layers, splices, splice_trays, link_fibers, links, splitters, cable_routes, cables, ducts, routes, nodes, buildings, projects, users RESTART IDENTITY CASCADE"))


def _make_user(email: str, admin: bool) -> None:
    with SessionLocal() as db:
        db.add(User(email=email, name=email.split("@")[0], password_hash=hash_password("password123"), is_admin=admin))
        db.commit()


def _login(client: TestClient, email: str) -> dict[str, str]:
    r = client.post("/api/auth/token", data={"username": email, "password": "password123"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def admin_headers(client):
    _make_user("admin@esempio.it", admin=True)
    return _login(client, "admin@esempio.it")


@pytest.fixture
def user_headers(client):
    _make_user("progettista@esempio.it", admin=False)
    return _login(client, "progettista@esempio.it")
