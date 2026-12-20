"""H5P-API (Stufe 5, ADR 0002).

- ``GET /api/v1/h5p/types``: freigegebene und installierte Inhaltstypen.
- ``POST /api/v1/courses/{id}/h5p``: ``.h5p`` importieren – nur, wenn alle
  Bibliotheken installiert sind und der Haupttyp freigegeben ist.
- ``/api/v1/courses/{id}/h5p/contents``: Inhalte per Parameter anlegen, lesen,
  neu fassen (jede Fassung = neue ``contentId``) – für Skripte und MCP (F11).
- ``/api/v1/admin/h5p/libraries``: Superadmin sieht freigegebene Typen mit
  Stand und installiert sie aus dem H5P-Hub.
"""
from __future__ import annotations

import copy
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Request, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import CurrentUser, require_scope, require_superadmin
from ..exceptions import AppError
from ..schemas import envelope
from ..services import audit, course_ops, h5p, h5p_client
from .courses import _load, _save

router = APIRouter(prefix="/api/v1", tags=["h5p"])
MAX_PACKAGE = 100 * 1024 * 1024


def _need_h5p(db: Session) -> None:
    if not h5p.available(db):
        raise AppError(404, "H5P_DISABLED", "H5P ist auf dieser Instanz ausgeschaltet.")


def _service_error(exc: Exception) -> AppError:
    if isinstance(exc, h5p_client.H5PUnavailable):
        return AppError(502, "H5P_UNAVAILABLE", "Der H5P-Dienst antwortet gerade nicht. Bitte später erneut versuchen.")
    assert isinstance(exc, h5p_client.H5PError)
    return AppError(exc.status if exc.status in (403, 404, 422) else 502, exc.code, exc.message)


def _types(db: Session, caller: h5p_client.Caller) -> tuple[list[dict], bool]:
    try:
        data = h5p_client.content_types(caller)
    except (h5p_client.H5PUnavailable, h5p_client.H5PError) as exc:
        raise _service_error(exc) from None
    allowed = h5p.allowed_types(db)
    return [t for t in data["contentTypes"] if t["machineName"] in allowed], data.get("hubReachable", False)


@router.get("/h5p/types")
def list_types(
    user: Annotated[CurrentUser, Depends(require_scope("courses:read"))],
    db: Annotated[Session, Depends(get_db)],
):
    """Freigegebene und installierte Typen (zum Anlegen von H5P-Blöcken)."""
    _need_h5p(db)
    types, _ = _types(db, h5p.caller(user))
    return envelope([
        {"machineName": t["machineName"], "title": t["title"], "version": t["installed"]}
        for t in types if t["installed"]
    ])


def _accept(db: Session, request: Request, user: CurrentUser, course_id, result: dict, action: str) -> dict:
    if not h5p.library_allowed(db, result["library"]):
        raise AppError(422, "H5P_LIBRARY_NOT_ALLOWED",
                       f"Der H5P-Typ {h5p.machine_name(result['library'])} ist hier nicht freigegeben.")
    h5p.register(db, result["contentId"], course_id, result["library"], user.id)
    audit.write(db, action=action, actor_user_id=user.id, target_type="course",
                payload={"course_id": str(course_id), "content_id": result["contentId"], "library": result["library"]},
                request=request)
    db.commit()
    return {"contentId": result["contentId"], "library": result["library"], "title": result.get("title") or ""}


@router.post("/courses/{course_id}/h5p", status_code=201)
async def import_package(
    course_id: uuid.UUID,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_scope("courses:write"))],
    db: Annotated[Session, Depends(get_db)],
    file: Annotated[UploadFile, File()],
):
    """``.h5p``-Datei → neuer Inhalt im Kurs (ohne neue Bibliotheken für Nicht-Superadmins)."""
    _need_h5p(db)
    course, _ = _load(db, course_id, user, "editor")
    data = await file.read(MAX_PACKAGE + 1)
    if len(data) > MAX_PACKAGE:
        raise AppError(413, "H5P_PACKAGE_TOO_LARGE", "Das H5P-Paket ist größer als 100 MB.")
    try:
        result = h5p_client.import_package(data, h5p.caller(user))
    except (h5p_client.H5PUnavailable, h5p_client.H5PError) as exc:
        raise _service_error(exc) from None
    return envelope(_accept(db, request, user, course.id, result, "h5p.imported"))


class ContentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    library: str = Field(..., pattern=r"^H5P\.[A-Za-z0-9]+ [0-9]+\.[0-9]+$")
    title: str | None = Field(default=None, max_length=255)
    params: dict


class ContentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, max_length=255)
    params: dict


def _own_content(db: Session, course_id, content_id: str) -> None:
    if h5p.course_of(db, content_id) != course_id:
        raise AppError(404, "H5P_NOT_FOUND", "Diesen H5P-Inhalt gibt es in diesem Kurs nicht.")


@router.post("/courses/{course_id}/h5p/contents", status_code=201)
def create_content(
    course_id: uuid.UUID,
    payload: ContentCreate,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_scope("courses:write"))],
    db: Annotated[Session, Depends(get_db)],
):
    _need_h5p(db)
    course, _ = _load(db, course_id, user, "editor")
    if not h5p.library_allowed(db, payload.library):
        raise AppError(422, "H5P_LIBRARY_NOT_ALLOWED", f"Der H5P-Typ {h5p.machine_name(payload.library)} ist hier nicht freigegeben.")
    try:
        result = h5p_client.create_content(payload.library, payload.params, payload.title, h5p.caller(user))
    except (h5p_client.H5PUnavailable, h5p_client.H5PError) as exc:
        raise _service_error(exc) from None
    return envelope(_accept(db, request, user, course.id, result, "h5p.created"))


@router.get("/courses/{course_id}/h5p/contents/{content_id}")
def get_content(
    course_id: uuid.UUID,
    content_id: str,
    user: Annotated[CurrentUser, Depends(require_scope("courses:read"))],
    db: Annotated[Session, Depends(get_db)],
):
    _need_h5p(db)
    course, _ = _load(db, course_id, user)
    _own_content(db, course.id, content_id)
    try:
        data = h5p_client.get_content(content_id, h5p.caller(user))
    except (h5p_client.H5PUnavailable, h5p_client.H5PError) as exc:
        raise _service_error(exc) from None
    return envelope({"contentId": content_id, "library": data["library"], "title": data["title"], "params": data["params"]})


@router.put("/courses/{course_id}/h5p/contents/{content_id}", status_code=201)
def update_content(
    course_id: uuid.UUID,
    content_id: str,
    payload: ContentUpdate,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_scope("courses:write"))],
    db: Annotated[Session, Depends(get_db)],
):
    """Neue Fassung (neue ``contentId``); Blöcke im Arbeitsstand zeigen danach auf sie."""
    _need_h5p(db)
    course, role = _load(db, course_id, user, "editor", lock=True)
    _own_content(db, course.id, content_id)
    try:
        old = h5p_client.get_content(content_id, h5p.caller(user))
        result = h5p_client.create_content(old["library"], payload.params, payload.title or old["title"], h5p.caller(user))
    except (h5p_client.H5PUnavailable, h5p_client.H5PError) as exc:
        raise _service_error(exc) from None
    h5p.register(db, result["contentId"], course.id, result["library"], user.id)
    doc = copy.deepcopy(course.draft)
    changed = 0
    for _lesson, block in course_ops.iter_blocks(doc):
        if block["type"] == "h5p" and str(block["data"].get("contentId")) == content_id:
            block["data"]["contentId"] = result["contentId"]
            block["data"]["title"] = (result.get("title") or block["data"]["title"])[:255]
            block["rev"] += 1
            changed += 1
    if changed:
        _save(db, course, doc, user)
    audit.write(db, action="h5p.updated", actor_user_id=user.id, target_type="course",
                payload={"course_id": str(course.id), "from": content_id, "to": result["contentId"], "blocks": changed},
                request=request)
    db.commit()
    return envelope({"contentId": result["contentId"], "library": result["library"], "title": result.get("title") or "",
                     "blocksUpdated": changed})


# --- Admin: Bibliotheken -------------------------------------------------------

@router.get("/admin/h5p/libraries")
def admin_libraries(
    user: Annotated[CurrentUser, Depends(require_superadmin)],
    db: Annotated[Session, Depends(get_db)],
):
    """Freigegebene Typen mit installierter und neuester Fassung."""
    _need_h5p(db)
    types, hub = _types(db, h5p.caller(user))
    allowed = h5p.allowed_types(db)
    known = {t["machineName"] for t in types}
    missing = [{"machineName": m, "title": m, "summary": "", "latest": None, "installed": None} for m in sorted(allowed - known)]
    return envelope({"hubReachable": hub, "contentTypes": types + missing})


@router.post("/admin/h5p/libraries/{machine_name}/install")
def admin_install(
    machine_name: str,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_superadmin)],
    db: Annotated[Session, Depends(get_db)],
):
    _need_h5p(db)
    if machine_name not in h5p.allowed_types(db):
        raise AppError(422, "H5P_LIBRARY_NOT_ALLOWED", f"{machine_name} steht nicht auf der Freigabeliste.")
    try:
        result = h5p_client.install(machine_name, h5p.caller(user))
    except (h5p_client.H5PUnavailable, h5p_client.H5PError) as exc:
        raise _service_error(exc) from None
    audit.write(db, action="h5p.library_installed", actor_user_id=user.id, target_type="h5p",
                payload={"machine_name": machine_name, "installed": [r["name"] for r in result.get("installed", [])]},
                request=request)
    db.commit()
    return envelope(result)
