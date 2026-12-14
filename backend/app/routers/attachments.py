"""Foto e allegati di nodi, cartelle di giunzione, tratte, cavi e guasti."""

import io
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, undefer

from app.db import get_db
from app.models import Attachment, Cable, Incident, Node, Route, SpliceTray, User
from app.routers.projects import get_project_or_404
from app.security import get_current_user, has_permission

router = APIRouter(prefix="/api/projects/{project_id}", tags=["attachments"])

TargetType = Literal["node", "tray", "route", "cable", "incident"]
MAX_BYTES = 20 * 1024 * 1024
MAX_PER_ELEMENT = 50
IMAGE_MAX_SIDE = 2560
THUMB_SIDE = 320
# Tipi ammessi: niente HTML né SVG, che il browser eseguirebbe.
IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/heic", "image/heif"}
ALLOWED = IMAGE_TYPES | {
    "application/pdf",
    "text/plain",
    "text/csv",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.ms-excel",
    "application/msword",
    "application/zip",
    "application/octet-stream",  # file OTDR (.sor) e altri senza tipo
}
EXTENSIONS = {
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".heic": "image/heic",
    ".heif": "image/heif", ".pdf": "application/pdf", ".txt": "text/plain", ".csv": "text/csv", ".sor": "application/octet-stream",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", ".xls": "application/vnd.ms-excel",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", ".doc": "application/msword",
    ".zip": "application/zip",
}


def _check_target(db: Session, project_id: int, target_type: str, target_id: int) -> None:
    if target_type == "tray":
        tray = db.get(SpliceTray, target_id)
        node = db.get(Node, tray.node_id) if tray else None
        ok = node is not None and node.project_id == project_id
    else:
        model = {"node": Node, "route": Route, "cable": Cable, "incident": Incident}[target_type]
        obj = db.get(model, target_id)
        ok = obj is not None and obj.project_id == project_id
    if not ok:
        raise HTTPException(status_code=404, detail="Elemento non trovato")


def _content_type(upload: UploadFile) -> str:
    """Tipo dal nome del file (più affidabile del browser), ammesso solo se in elenco."""
    name = (upload.filename or "").lower()
    ext = name[name.rfind("."):] if "." in name else ""
    ctype = EXTENSIONS.get(ext)
    if ctype is None:
        raise HTTPException(status_code=415, detail="Tipo di file non ammesso: foto (JPG, PNG, WebP, HEIC), PDF, testo, Excel, Word, ZIP o misure OTDR (.sor)")
    return ctype


def _process_image(data: bytes) -> tuple[bytes, bytes | None, str]:
    """Raddrizza e riduce la foto (lato massimo 2560 px, JPEG) e crea la miniatura. Se non si legge, resta com'è."""
    from PIL import Image, ImageOps

    Image.MAX_IMAGE_PIXELS = 80_000_000
    try:
        with Image.open(io.BytesIO(data)) as img:
            img = ImageOps.exif_transpose(img)
            if img.mode not in ("RGB", "L"):
                img = img.convert("RGB")
            full = data
            ctype = None
            if max(img.size) > IMAGE_MAX_SIDE:
                big = img.copy()
                big.thumbnail((IMAGE_MAX_SIDE, IMAGE_MAX_SIDE))
                out = io.BytesIO()
                big.save(out, "JPEG", quality=85)
                full, ctype = out.getvalue(), "image/jpeg"
            thumb = img.copy()
            thumb.thumbnail((THUMB_SIDE, THUMB_SIDE))
            out = io.BytesIO()
            thumb.save(out, "JPEG", quality=80)
            return full, out.getvalue(), ctype or ""
    except Exception:  # noqa: BLE001 - immagine non leggibile (per esempio HEIC): si tiene il file senza miniatura
        return data, None, ""


def _out(a: Attachment) -> dict:
    return {
        "id": a.id,
        "target_type": a.target_type,
        "target_id": a.target_id,
        "filename": a.filename,
        "content_type": a.content_type,
        "size": a.size,
        "caption": a.caption,
        "is_image": a.content_type in IMAGE_TYPES,
        "has_thumbnail": a.thumbnail is not None,
        "uploaded_at": a.uploaded_at,
        "uploaded_by": a.uploaded_by,
    }


def _attachment(db: Session, project_id: int, attachment_id: int, *options) -> Attachment:
    a = db.get(Attachment, attachment_id, options=list(options))
    if a is None or a.project_id != project_id:
        raise HTTPException(status_code=404, detail="Allegato non trovato")
    return a


@router.get("/attachments")
def list_attachments(
    project_id: int, target_type: TargetType, target_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> list[dict]:
    get_project_or_404(project_id, db)
    query = (
        select(Attachment)
        .options(undefer(Attachment.thumbnail))
        .where(Attachment.project_id == project_id, Attachment.target_type == target_type, Attachment.target_id == target_id)
        .order_by(Attachment.id)
    )
    return [_out(a) for a in db.scalars(query)]


@router.get("/attachments/counts")
def attachment_counts(project_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """Numero di allegati per elemento: {"node": {"12": 3}, ...}."""
    get_project_or_404(project_id, db)
    out: dict[str, dict[str, int]] = {}
    for t, i, n in db.execute(
        select(Attachment.target_type, Attachment.target_id, func.count()).where(Attachment.project_id == project_id).group_by(Attachment.target_type, Attachment.target_id)
    ):
        out.setdefault(t, {})[str(i)] = n
    return out


@router.post("/attachments", status_code=status.HTTP_201_CREATED)
async def upload_attachment(
    project_id: int,
    target_type: TargetType = Form(...),
    target_id: int = Form(...),
    caption: str | None = Form(None, max_length=500),
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    get_project_or_404(project_id, db)
    _check_target(db, project_id, target_type, target_id)
    count = db.scalar(select(func.count()).where(Attachment.project_id == project_id, Attachment.target_type == target_type, Attachment.target_id == target_id))
    if count >= MAX_PER_ELEMENT:
        raise HTTPException(status_code=422, detail=f"Al massimo {MAX_PER_ELEMENT} allegati per elemento")
    ctype = _content_type(file)
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="File troppo grande: al massimo 20 MB")
    if not data:
        raise HTTPException(status_code=422, detail="File vuoto")
    thumb = None
    filename = (file.filename or "allegato").replace("/", "_").replace("\\", "_")[-255:]
    if ctype in IMAGE_TYPES:
        data, thumb, new_type = _process_image(data)
        if new_type:
            ctype = new_type
            filename = filename.rsplit(".", 1)[0] + ".jpg"
    a = Attachment(
        project_id=project_id, target_type=target_type, target_id=target_id, filename=filename, content_type=ctype,
        size=len(data), caption=(caption or "").strip() or None, data=data, thumbnail=thumb, uploaded_by_id=user.id,
        uploaded_by=user.email,
    )
    db.add(a)
    db.commit()
    return _out(a)


def _file_response(data: bytes, ctype: str, filename: str, inline: bool) -> Response:
    disposition = "inline" if inline else "attachment"
    headers = {
        "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(filename)}",
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, max-age=3600",
    }
    if ctype != "application/pdf":
        # Il visore PDF del browser non funziona in sandbox; gli altri file sì.
        headers["Content-Security-Policy"] = "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; sandbox"
    return Response(content=data, media_type=ctype, headers=headers)


@router.get("/attachments/{attachment_id}/file")
def attachment_file(
    project_id: int, attachment_id: int, download: bool = False, _: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> Response:
    a = _attachment(db, project_id, attachment_id, undefer(Attachment.data))
    inline = not download and (a.content_type in IMAGE_TYPES or a.content_type == "application/pdf")
    return _file_response(a.data, a.content_type, a.filename, inline)


@router.get("/attachments/{attachment_id}/thumbnail")
def attachment_thumbnail(project_id: int, attachment_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> Response:
    a = _attachment(db, project_id, attachment_id, undefer(Attachment.thumbnail))
    if a.thumbnail is None:
        raise HTTPException(status_code=404, detail="Miniatura non disponibile")
    return _file_response(a.thumbnail, "image/jpeg", "miniatura.jpg", True)


class AttachmentUpdate(BaseModel):
    caption: str | None = Field(default=None, max_length=500)


@router.patch("/attachments/{attachment_id}")
def update_attachment(project_id: int, attachment_id: int, data: AttachmentUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    a = _attachment(db, project_id, attachment_id)
    if a.uploaded_by_id != user.id and not has_permission(user, "disegno"):
        raise HTTPException(status_code=403, detail="Puoi modificare solo i tuoi allegati")
    a.caption = (data.caption or "").strip() or None
    db.commit()
    return _out(a)


@router.delete("/attachments/{attachment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_attachment(project_id: int, attachment_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> None:
    a = _attachment(db, project_id, attachment_id)
    if a.uploaded_by_id != user.id and not has_permission(user, "disegno"):
        raise HTTPException(status_code=403, detail="Puoi eliminare solo i tuoi allegati")
    db.delete(a)
    db.commit()
