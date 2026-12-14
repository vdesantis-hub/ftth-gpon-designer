"""Strati scaricati da servizi WFS: elenco degli strati, download dell'area visibile come strato
di riferimento oppure come edifici e civici del progetto."""

import json
import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import ReferenceLayer, User
from app.routers.buildings import save_buildings
from app.routers.projects import get_project_or_404
from app.schemas import ReferenceLayerUpdate, WfsDownload
from app.security import get_current_user
from app.services import wfs
from app.services.building_import import ImportErrorMsg, parse_buildings

router = APIRouter(tags=["wfs"])
log = logging.getLogger(__name__)

# Colori assegnati a rotazione ai nuovi strati.
PALETTE = ["#e8590c", "#0c8599", "#9c36b5", "#2f9e44", "#c2255c", "#1971c2", "#f08c00", "#5c940d"]


def _servers() -> list[wfs.WfsServer]:
    return wfs.parse_servers(get_settings().wfs_servers)


def _server(server_id: int) -> wfs.WfsServer:
    for server in _servers():
        if server.id == server_id:
            return server
    raise HTTPException(status.HTTP_404_NOT_FOUND, "Servizio WFS non configurato")


def _bad_gateway(exc: wfs.WfsError) -> HTTPException:
    return HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc))


def _layer_out(layer: ReferenceLayer, with_data: bool = True) -> dict:
    out = {
        "id": layer.id,
        "name": layer.name,
        "source": layer.source,
        "typename": layer.typename,
        "color": layer.color,
        "visible": layer.visible,
        "feature_count": layer.feature_count,
        "created_at": layer.created_at,
    }
    if with_data:
        out["data"] = layer.data
    return out


@router.get("/api/wfs/servers")
def list_servers(_: User = Depends(get_current_user)) -> list[dict]:
    return [{"id": s.id, "name": s.name, "url": s.url} for s in _servers()]


@router.get("/api/wfs/servers/{server_id}/layers")
def list_layers(server_id: int, _: User = Depends(get_current_user)) -> list[dict]:
    try:
        return wfs.layers(_server(server_id).url)
    except wfs.WfsError as exc:
        raise _bad_gateway(exc) from exc


@router.post("/api/projects/{project_id}/wfs-download", status_code=status.HTTP_201_CREATED)
def download(project_id: int, data: WfsDownload, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    get_project_or_404(project_id, db)
    server = _server(data.server_id)
    settings = get_settings()
    try:
        gdf = wfs.get_features(server.url, data.typename, data.bbox, settings.wfs_max_features, settings.wfs_timeout_s)
    except wfs.WfsError as exc:
        raise _bad_gateway(exc) from exc
    if gdf.empty:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Nessun elemento di questo strato nell'area visibile.")
    truncated = len(gdf) >= settings.wfs_max_features
    note = (
        f"Scaricati i primi {settings.wfs_max_features} elementi: avvicina la mappa per avere tutta l'area."
        if truncated
        else None
    )

    if data.target == "edifici":
        try:
            parsed = parse_buildings(gdf, default_units=data.default_units)
        except ImportErrorMsg as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
        try:
            result = save_buildings(db, project_id, parsed, data.replace)
        except SQLAlchemyError as exc:
            db.rollback()
            log.exception("Salvataggio degli edifici da WFS non riuscito")
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, f"Edifici non salvati: {str(exc.orig or exc).splitlines()[0][:300]}"
            ) from exc
        if note:
            result.warnings.append(note)
        return {"target": "edifici", "result": result.model_dump()}

    count = db.scalar(select(func.count(ReferenceLayer.id)).where(ReferenceLayer.project_id == project_id))
    layer = ReferenceLayer(
        project_id=project_id,
        name=(data.title or data.typename)[:255],
        source=server.name[:255],
        typename=data.typename,
        color=PALETTE[(count or 0) % len(PALETTE)],
        feature_count=len(gdf),
        data=json.loads(gdf.to_json(na="null", drop_id=True, default=str)),
    )
    db.add(layer)
    db.commit()
    db.refresh(layer)
    return {"target": "riferimento", "layer": _layer_out(layer, with_data=False), "warning": note}


@router.get("/api/projects/{project_id}/reference-layers")
def list_reference_layers(project_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[dict]:
    get_project_or_404(project_id, db)
    layers = db.scalars(select(ReferenceLayer).where(ReferenceLayer.project_id == project_id).order_by(ReferenceLayer.id))
    return [_layer_out(layer) for layer in layers]


def _reference_layer(db: Session, project_id: int, layer_id: int) -> ReferenceLayer:
    layer = db.get(ReferenceLayer, layer_id)
    if layer is None or layer.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Strato non trovato")
    return layer


@router.patch("/api/projects/{project_id}/reference-layers/{layer_id}")
def update_reference_layer(
    project_id: int, layer_id: int, data: ReferenceLayerUpdate, _: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    layer = _reference_layer(db, project_id, layer_id)
    for field, value in data.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(layer, field, value)
    db.commit()
    return _layer_out(layer, with_data=False)


@router.delete("/api/projects/{project_id}/reference-layers/{layer_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_reference_layer(project_id: int, layer_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> None:
    db.delete(_reference_layer(db, project_id, layer_id))
    db.commit()
