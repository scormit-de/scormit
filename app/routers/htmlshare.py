"""HTML-Share-Anbindung (Stufe 6, ADR 0006).

- ``POST /api/v1/admin/htmlshare/check`` (Superadmin): „Verbindung prüfen“.
- ``/api/v1/admin/htmlshare/links…`` (Admin): Konten zuordnen (Vorschlag per
  E-Mail), Status abfragen, trennen. Erst nach Freigabe in HTML-Share gilt sie.
- ``/api/v1/me/htmlshare``: eigene Verbindung sehen und trennen.
- ``POST /api/v1/exports/{id}/htmlshare``: fertiges SCORM-Paket senden – neue
  Seite oder neue Version; nach 404 wird neu angelegt.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import CurrentUser, get_current_user, require_scope, require_superadmin
from ..exceptions import AppError, NotFound
from ..models import Course, CourseMember, CourseVersion, ExportJob, User
from ..schemas import envelope
from ..services import audit, exporter, htmlshare
from .admin import require_users_admin
from .exports import _slug

router = APIRouter(prefix="/api/v1", tags=["htmlshare"])
STATUSES = ("pending", "confirmed", "rejected", "disconnected")


def _error(exc: htmlshare.HtmlShareError) -> AppError:
    status = exc.status if exc.status in (400, 403, 404, 409, 413, 422, 429) else 502
    return AppError(status, f"HTMLSHARE_{exc.code}" if not exc.code.startswith("HTMLSHARE_") else exc.code, exc.message)


def _need(db: Session) -> None:
    if not htmlshare.configured(db):
        raise AppError(409, "HTMLSHARE_NOT_CONFIGURED",
                       "HTML-Share ist hier noch nicht eingerichtet (Einstellungen → HTML-Share, nur Superadmin).")


def _refresh(db: Session, user: User) -> str | None:
    """Status bei HTML-Share abfragen und merken; None = keine Zuordnung."""
    if not user.htmlshare_link_ref:
        return None
    try:
        status = htmlshare.link(db, user.htmlshare_link_ref).get("status")
    except htmlshare.HtmlShareError as exc:
        if exc.code == "NOT_FOUND":
            status = "disconnected"
        else:
            raise
    if status in STATUSES and status != user.htmlshare_link_status:
        user.htmlshare_link_status = status
        db.commit()
    return user.htmlshare_link_status


def _link_dict(user: User) -> dict:
    return {
        "userId": user.id,
        "name": user.display_name,
        "email": user.email,
        "role": user.role,
        "status": user.htmlshare_link_status if user.htmlshare_link_ref else None,
    }


# --- Superadmin: Verbindung prüfen ---------------------------------------------

@router.post("/admin/htmlshare/check")
def check_connection(
    request: Request,
    user: Annotated[CurrentUser, Depends(require_superadmin)],
    db: Annotated[Session, Depends(get_db)],
):
    _need(db)
    try:
        who = htmlshare.whoami(db)
    except htmlshare.HtmlShareError as exc:
        raise _error(exc) from None
    audit.write(db, action="htmlshare.checked", actor_user_id=user.id, target_type="htmlshare",
                payload={"partner": who.get("name"), "key_prefix": who.get("key_prefix")}, request=request)
    db.commit()
    return envelope({
        "name": who.get("name"),
        "keyPrefix": who.get("key_prefix"),
        "expiresAt": who.get("expires_at"),
        "actions": who.get("actions", []),
        "scormEnabled": who.get("scorm_enabled", False),
    })


# --- Admin: Kontenzuordnung ----------------------------------------------------

@router.get("/admin/htmlshare/links")
def list_links(
    user: Annotated[CurrentUser, Depends(require_users_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    """Konten mit letztem bekanntem Status (live abfragen: ``…/refresh``)."""
    users = db.execute(
        select(User).where(User.deleted_at.is_(None), User.is_active.is_(True)).order_by(User.last_name, User.first_name)
    ).scalars().all()
    return envelope({"configured": htmlshare.configured(db), "users": [_link_dict(u) for u in users]})


def _target(db: Session, admin: CurrentUser, user_id: int) -> User:
    target = db.get(User, user_id)
    if target is None or target.deleted_at is not None:
        raise NotFound("user", "Dieses Konto gibt es nicht.")
    if target.role == "superadmin" and not admin.is_superadmin:
        raise AppError(403, "FORBIDDEN", "Das Superadmin-Konto verwaltet nur der Superadmin.")
    return target


@router.post("/admin/htmlshare/links/{user_id}", status_code=202)
def propose_link(
    user_id: int,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_users_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    """Vorschlag an HTML-Share (E-Mail des Kontos). HTML-Share antwortet immer „pending“."""
    _need(db)
    target = _target(db, user, user_id)
    if target.htmlshare_link_ref and target.htmlshare_link_status in ("pending", "confirmed"):
        _refresh(db, target)
        if target.htmlshare_link_status in ("pending", "confirmed"):
            return envelope(_link_dict(target))
    try:
        result = htmlshare.propose(db, target.email)
    except htmlshare.HtmlShareError as exc:
        raise _error(exc) from None
    target.htmlshare_link_ref = result["ref"]
    target.htmlshare_link_status = result.get("status", "pending")
    audit.write(db, action="htmlshare.link_proposed", actor_user_id=user.id, target_type="user", target_id=target.id,
                payload={"ref_prefix": result["ref"][:8]}, request=request)
    db.commit()
    return envelope(_link_dict(target))


@router.post("/admin/htmlshare/links/{user_id}/refresh")
def refresh_link(
    user_id: int,
    user: Annotated[CurrentUser, Depends(require_users_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    _need(db)
    target = _target(db, user, user_id)
    try:
        _refresh(db, target)
    except htmlshare.HtmlShareError as exc:
        raise _error(exc) from None
    return envelope(_link_dict(target))


def _disconnect(db: Session, request: Request, actor: CurrentUser, target: User, by: str) -> None:
    if target.htmlshare_link_ref:
        try:
            htmlshare.disconnect(db, target.htmlshare_link_ref)
        except htmlshare.HtmlShareError as exc:
            raise _error(exc) from None
        audit.write(db, action="htmlshare.link_disconnected", actor_user_id=actor.id, target_type="user",
                    target_id=target.id, payload={"by": by}, request=request)
    target.htmlshare_link_ref = None
    target.htmlshare_link_status = None
    db.commit()


@router.delete("/admin/htmlshare/links/{user_id}", status_code=204)
def delete_link(
    user_id: int,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_users_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    _need(db)
    _disconnect(db, request, user, _target(db, user, user_id), "admin")
    return Response(status_code=204)


# --- Lehrkraft: eigene Verbindung ------------------------------------------------

@router.get("/me/htmlshare")
def my_link(
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    if not htmlshare.configured(db):
        return envelope({"configured": False, "status": None})
    try:
        status = _refresh(db, user.user)
    except htmlshare.HtmlShareError:
        status = user.user.htmlshare_link_status  # HTML-Share gerade nicht erreichbar: letzter Stand
    return envelope({"configured": True, "status": status, "email": user.user.email})


@router.delete("/me/htmlshare", status_code=204)
def my_disconnect(
    request: Request,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    if htmlshare.configured(db):
        _disconnect(db, request, user, user.user, "self")
    return Response(status_code=204)


# --- Senden ---------------------------------------------------------------------

@router.post("/exports/{job_id}/htmlshare", status_code=201)
def send_export(
    job_id: uuid.UUID,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_scope("courses:export"))],
    db: Annotated[Session, Depends(get_db)],
):
    """Fertigen SCORM-Export an HTML-Share senden (neue Seite oder neue Version)."""
    _need(db)
    job = db.get(ExportJob, job_id)
    member = db.get(CourseMember, (job.course_id, user.id)) if job else None
    if job is None or member is None:
        raise NotFound("export", "Diesen Export gibt es nicht, oder du hast keinen Zugriff.")
    if member.role == "viewer":
        raise AppError(403, "COURSE_READ_ONLY", "Senden dürfen nur Mitautor:innen und Besitzer:innen.")
    if job.format not in ("scorm12", "scorm2004"):
        raise AppError(422, "HTMLSHARE_FORMAT", "An HTML-Share lassen sich nur SCORM-Pakete senden.")
    path = exporter.export_path(job.id)
    if job.status != "done" or not path.is_file() or (job.expires_at and job.expires_at < datetime.now(timezone.utc)):
        raise AppError(409, "EXPORT_NOT_READY", "Der Export ist nicht fertig oder abgelaufen.")
    me = user.user
    ref = me.htmlshare_link_ref
    if not ref:
        raise AppError(409, "HTMLSHARE_NOT_LINKED",
                       "Dein Konto ist nicht mit HTML-Share verbunden. Bitte den Admin um eine Zuordnung.")
    course = db.get(Course, job.course_id)
    version = db.execute(select(CourseVersion).where(
        CourseVersion.course_id == job.course_id, CourseVersion.number == job.version_number)).scalar_one()
    data = path.read_bytes()
    filename = f"{_slug(version.snapshot.get('title', ''))}-v{job.version_number}-{job.format}.zip"
    try:
        htmlshare.check_upload(htmlshare.limits(db, ref), len(data))
        created = False
        result = None
        if course.htmlshare_page_id:
            try:
                result = htmlshare.new_version(db, ref, course.htmlshare_page_id, data, filename,
                                               f"Scormit Version {job.version_number}")
            except htmlshare.HtmlShareError as exc:
                if exc.code != "NOT_FOUND":
                    raise
                result = None  # Seite gelöscht oder fremd: neu anlegen
        if result is None:
            result = htmlshare.create_page(db, ref, data, filename, version.snapshot.get("title", "Kurs"))
            created = True
    except htmlshare.HtmlShareError as exc:
        if exc.code in ("PARTNER_LINK_PENDING", "PARTNER_LINK_DISCONNECTED", "PARTNER_LINK_INVALID"):
            me.htmlshare_link_status = {"PARTNER_LINK_PENDING": "pending"}.get(exc.code, "disconnected")
            db.commit()
        raise _error(exc) from None
    course.htmlshare_page_id = int(result["page_id"])
    audit.write(db, action="htmlshare.sent", actor_user_id=user.id, target_type="course",
                payload={"course_id": str(course.id), "version": job.version_number, "format": job.format,
                         "page_id": course.htmlshare_page_id, "page_version": result.get("version"),
                         "created": created, "bytes": len(data)},
                request=request)
    db.commit()
    return envelope({
        "pageId": course.htmlshare_page_id,
        "pageVersion": result.get("version"),
        "created": created,
        "manageUrl": result.get("manage_url"),
    })
