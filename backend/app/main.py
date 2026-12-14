import logging

from anyio import to_thread
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.db import SessionLocal
from app.models import AuditEntry
from app.routers import area_delete, auth, buildings, design, export, fiber, maps, network, projects, splices, wfs
from app.security import client_ip

settings = get_settings()
if len(settings.secret_key) < 16 or settings.secret_key == "cambia-questa-chiave":
    raise RuntimeError("SECRET_KEY mancante o troppo corta: impostala nel file .env (openssl rand -base64 48)")
if len(settings.secret_key) < 32:
    logging.getLogger("ftth").warning("SECRET_KEY corta: usa almeno 32 caratteri casuali (openssl rand -base64 48)")

app = FastAPI(
    title="FTTH GPON Designer",
    version="0.1.0",
    docs_url="/api/docs" if settings.api_docs else None,
    redoc_url=None,
    openapi_url="/api/openapi.json" if settings.api_docs else None,
)


def _write_audit(entry: AuditEntry) -> None:
    with SessionLocal() as db:
        db.add(entry)
        db.commit()


@app.middleware("http")
async def audit_and_headers(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path.startswith("/api/"):
        # Le risposte delle API non vanno in cache (dati riservati).
        response.headers.setdefault("Cache-Control", "no-store")
        actor = getattr(request.state, "actor", None)
        if request.method in ("POST", "PUT", "PATCH", "DELETE") and actor is not None and not path.startswith("/api/auth/"):
            entry = AuditEntry(user_id=actor[0], user_email=actor[1], ip=client_ip(request), action="modifica",
                               detail=f"{request.method} {path} → {response.status_code}")
            await to_thread.run_sync(_write_audit, entry)
    return response

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(projects.router)
app.include_router(buildings.router)
app.include_router(network.router)
app.include_router(fiber.router)
app.include_router(design.router)
app.include_router(export.router)
app.include_router(splices.router)
app.include_router(maps.router)
app.include_router(wfs.router)
app.include_router(area_delete.router)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
