from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.routers import auth, buildings, design, export, fiber, maps, network, projects, splices, wfs

app = FastAPI(
    title="FTTH GPON Designer",
    version="0.1.0",
    docs_url="/api/docs",
    redoc_url=None,
    openapi_url="/api/openapi.json",
)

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


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
