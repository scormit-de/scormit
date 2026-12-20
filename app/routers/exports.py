"""Export und Vorschau (Stufe 3.4, 3.6).

- ``POST /api/v1/courses/{id}/exports`` legt eine Version an (oder nimmt eine
  bestehende), prüft den Kurs und baut das Paket im Hintergrund.
- ``GET /api/v1/courses/{id}/exports`` die Exporte eines Kurses und ob er schon
  an HTML-Share gesendet wurde.
- ``GET /api/v1/exports/{id}`` Status, ``…/download`` das ZIP (7 Tage).
- ``POST /api/v1/courses/{id}/preview`` Vorschau-Link (2 Stunden).
- ``GET /preview/{token}/…`` die Vorschau selbst: ohne Sitzung, mit
  ``Content-Security-Policy: sandbox`` (undurchsichtiger Ursprung) und
  ``Access-Control-Allow-Origin: *`` (ADR 0005).
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path
import uuid
from datetime import datetime, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Request
from fastapi import Path as PathParam
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import CurrentUser, require_scope
from ..exceptions import AppError, NotFound
from ..models import Course, CourseMember, CourseVersion, ExportJob
from ..schemas import envelope
from ..services import audit, course_check, exporter, git_mirror, h5p_client, media, package_content, preview
from ..services import settings as settings_service
from .courses import _add_version, _load

router = APIRouter(prefix="/api/v1", tags=["exports"])
preview_router = APIRouter(prefix="/preview", tags=["preview"], include_in_schema=False)

FORMAT_LABEL = {"scorm12": "SCORM 1.2", "scorm2004": "SCORM 2004", "html": "Offline-HTML"}

PREVIEW_CSP = (
    "sandbox allow-scripts allow-popups allow-popups-to-escape-sandbox allow-forms; "
    "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
    "font-src 'self'; connect-src 'self'; media-src 'self'; base-uri 'none'; form-action 'none'"
)


class ExportCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    format: Literal["scorm12", "scorm2004", "html"]
    version: int | None = Field(default=None, ge=1)


class PreviewCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    runtime: Literal["none", "scorm12", "scorm2004"] = "scorm2004"


def _slug(title: str) -> str:
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("Ä", "Ae"), ("Ö", "Oe"), ("Ü", "Ue"), ("ß", "ss")):
        title = title.replace(a, b)
    text = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    text = re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-").lower()
    return (text or "kurs")[:60]


def _job_dict(job: ExportJob) -> dict:
    return {
        "id": str(job.id),
        "format": job.format,
        "status": job.status,
        "version": job.version_number,
        "bytes": job.bytes,
        "downloadUrl": f"/api/v1/exports/{job.id}/download" if job.status == "done" else None,
        "error": job.error,
        "expiresAt": job.expires_at.isoformat() if job.expires_at else None,
    }


def _job_for(db: Session, job_id: uuid.UUID, user: CurrentUser) -> ExportJob:
    """Auftrag eines Kurses, in dem ich Mitglied bin (sonst 404)."""
    job = db.get(ExportJob, job_id)
    if job is None or db.get(CourseMember, (job.course_id, user.id)) is None:
        raise NotFound("export", "Diesen Export gibt es nicht, oder du hast keinen Zugriff.")
    return job


@router.post("/courses/{course_id}/exports", status_code=202)
def create_export(
    course_id: uuid.UUID,
    payload: ExportCreate,
    request: Request,
    background: BackgroundTasks,
    user: Annotated[CurrentUser, Depends(require_scope("courses:export"))],
    db: Annotated[Session, Depends(get_db)],
):
    allowed = settings_service.get_scalar(db, "export_formats", ["scorm12", "scorm2004", "html"]) or []
    if payload.format not in allowed:
        raise AppError(422, "EXPORT_FORMAT_DISABLED",
                       f"{FORMAT_LABEL[payload.format]} ist auf dieser Instanz ausgeschaltet.", "format")
    reused = None
    if payload.version is None:
        course, _ = _load(db, course_id, user, "editor", lock=True)
        snapshot = course.draft
        # Wurde gerade gespeichert und seither nichts geändert, nimmt der Export
        # diese Version – sonst entstünden zwei gleiche Versionen hintereinander.
        latest = db.execute(
            select(CourseVersion).where(CourseVersion.course_id == course.id)
            .order_by(CourseVersion.number.desc()).limit(1)
        ).scalar_one_or_none()
        if latest is not None and latest.snapshot == course.draft:
            reused = latest
    else:
        course, _ = _load(db, course_id, user)
        version = db.execute(select(CourseVersion).where(
            CourseVersion.course_id == course.id, CourseVersion.number == payload.version)).scalar_one_or_none()
        if version is None:
            raise NotFound("version", "Diese Version gibt es nicht.")
        snapshot = version.snapshot

    errors = [p for p in course_check.check(db, snapshot, course.id) if p["severity"] == "error"]
    if errors:
        err = AppError(422, "COURSE_INVALID", f"Der Kurs hat noch Fehler: {errors[0]['message']}")
        err.detail["problems"] = errors
        raise err

    if reused is not None:
        version = reused
    elif payload.version is None:
        version = _add_version(db, course, user, f"Export {FORMAT_LABEL[payload.format]}", "export")
        background.add_task(git_mirror.run_sync)
    job = ExportJob(course_id=course.id, version_number=version.number, format=payload.format,
                    status="queued", requested_by=user.id)
    db.add(job)
    db.flush()
    audit.write(db, action="course.export_started", actor_user_id=user.id, target_type="course",
                payload={"course_id": str(course.id), "format": payload.format, "version": version.number},
                request=request)
    db.commit()
    background.add_task(exporter.run_job, job.id)
    return JSONResponse(status_code=202, content={"data": _job_dict(job)})


EXPORT_LIST_LIMIT = 20


@router.get("/courses/{course_id}/exports")
def list_exports(
    course_id: uuid.UUID,
    user: Annotated[CurrentUser, Depends(require_scope("courses:export"))],
    db: Annotated[Session, Depends(get_db)],
):
    """Die letzten Exporte des Kurses (neueste zuerst) und der Stand bei HTML-Share."""
    course, _ = _load(db, course_id, user)
    now = datetime.now(timezone.utc)
    jobs = db.execute(
        select(ExportJob).where(ExportJob.course_id == course.id)
        .order_by(ExportJob.created_at.desc()).limit(EXPORT_LIST_LIMIT)
    ).scalars().all()
    items = []
    for job in jobs:
        item = _job_dict(job)
        expired = bool(job.expires_at and job.expires_at < now) or (
            job.status == "done" and not exporter.export_path(job.id).is_file())
        item["createdAt"] = job.created_at.isoformat() if job.created_at else None
        item["expired"] = expired
        if expired:
            item["downloadUrl"] = None
        items.append(item)
    page_id = db.get(Course, course.id).htmlshare_page_id
    return envelope({"htmlshare": {"sent": page_id is not None, "pageId": page_id}, "items": items})


@router.get("/exports/{job_id}")
def get_export(
    job_id: uuid.UUID,
    user: Annotated[CurrentUser, Depends(require_scope("courses:export"))],
    db: Annotated[Session, Depends(get_db)],
):
    return envelope(_job_dict(_job_for(db, job_id, user)))


@router.get("/exports/{job_id}/download")
def download_export(
    job_id: uuid.UUID,
    user: Annotated[CurrentUser, Depends(require_scope("courses:export"))],
    db: Annotated[Session, Depends(get_db)],
):
    job = _job_for(db, job_id, user)
    path = exporter.export_path(job.id)
    if job.status != "done":
        raise AppError(409, "EXPORT_NOT_READY", "Der Export ist noch nicht fertig.")
    if (job.expires_at and job.expires_at < datetime.now(timezone.utc)) or not path.is_file():
        raise AppError(410, "EXPORT_EXPIRED", "Dieser Export ist abgelaufen. Starte ihn neu.")
    version = db.execute(select(CourseVersion).where(
        CourseVersion.course_id == job.course_id, CourseVersion.number == job.version_number)).scalar_one()
    name = f"{_slug(version.snapshot.get('title', ''))}-v{job.version_number}-{job.format}.zip"
    return FileResponse(path, media_type="application/zip", filename=name,
                        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.post("/courses/{course_id}/preview")
def create_preview(
    course_id: uuid.UUID,
    user: Annotated[CurrentUser, Depends(require_scope("courses:read"))],
    db: Annotated[Session, Depends(get_db)],
    payload: PreviewCreate | None = None,
):
    course, _ = _load(db, course_id, user)
    runtime = payload.runtime if payload else "scorm2004"
    token, expires = preview.create(db, str(course.id), course.revision, course.draft, runtime)
    return envelope({"url": f"/preview/{token}/", "expiresAt": expires.isoformat(), "revision": course.revision})


# --- Vorschau selbst ----------------------------------------------------------

_MIMES = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".json": "application/json",
          ".woff": "font/woff", ".woff2": "font/woff2", ".ttf": "font/ttf", ".svg": "image/svg+xml",
          ".png": "image/png", ".jpg": "image/jpeg", ".gif": "image/gif", ".eot": "application/vnd.ms-fontobject"}


def _mime(name: str) -> str:
    return _MIMES.get(Path(name).suffix.lower(), "application/octet-stream")


def _preview_headers(content_type: str) -> dict:
    return {
        "Content-Type": content_type,
        "Content-Security-Policy": PREVIEW_CSP,
        "Access-Control-Allow-Origin": "*",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Cache-Control": "no-store",
        "Cross-Origin-Resource-Policy": "cross-origin",
    }


GONE = "Diese Vorschau ist abgelaufen. Öffne sie im Editor neu.".encode()


@preview_router.get("/{token}/{path:path}")
def serve_preview(token: Annotated[str, PathParam(max_length=64)], path: str):
    record = preview.load(token)
    if record is None:
        return Response(GONE, status_code=404, headers=_preview_headers("text/plain; charset=utf-8"))
    content = record["content"]
    course = content["course"]
    if path in ("", "index.html"):
        font = f"fonts/{record['font']}.css" if record.get("font") else None
        body = exporter.index_html(exporter.Page(course["language"], f"Vorschau: {course['title']}",
                                                 exporter.CSP_PACKAGE, font, runtime=record["runtime"],
                                                 h5p=bool(record.get("h5p")), katex=bool(content.get("katex"))))
        return Response(body, headers=_preview_headers("text/html; charset=utf-8"))
    try:
        if path == "content.json":
            return Response(package_content.dumps(content).encode(),
                            headers=_preview_headers("application/json"))
        if path in ("player.js", "runtime.js"):
            return Response(exporter._player_file(path), headers=_preview_headers("text/javascript; charset=utf-8"))
        if path == "player.css":
            return Response(exporter._player_file(path), headers=_preview_headers("text/css; charset=utf-8"))
    except exporter.PlayerMissing:
        return Response(b"Player nicht gebaut.", status_code=503, headers=_preview_headers("text/plain"))
    if path.startswith("fonts/") and record.get("font"):
        key = record["font"]
        css, files = exporter.font_files(key)
        name = path.removeprefix("fonts/")
        if name == f"{key}.css":
            return Response(css, headers=_preview_headers("text/css; charset=utf-8"))
        if name in files:
            return Response(files[name], headers=_preview_headers("font/woff2"))
    if path.startswith("h5p-standalone/") and record.get("h5p"):
        name = path.removeprefix("h5p-standalone/")
        root = exporter.player_dir() / "h5p-standalone"
        target = (root / name).resolve()
        if root.resolve() in target.parents and target.is_file():
            return Response(target.read_bytes(), headers=_preview_headers(_mime(name)))
    if path.startswith("h5p/") and record.get("h5p"):
        parts = path.split("/")
        in_content = len(parts) > 3 and parts[1] == "content" and parts[2] in record["h5p"]
        in_libraries = len(parts) > 3 and parts[1] == "libraries"
        if (in_content or in_libraries) and ".." not in parts:
            try:
                data, mime = h5p_client.standalone_file("/".join(parts[1:]))
                return Response(data, headers=_preview_headers(mime))
            except (h5p_client.H5PUnavailable, h5p_client.H5PError):
                pass
    if path.startswith("katex/") and content.get("katex"):
        try:
            files = exporter.katex_files()
        except exporter.PlayerMissing:
            files = {}
        if path in files:
            return Response(files[path], headers=_preview_headers(_mime(path)))
    if path in record["files"]:
        sha, mime = record["files"][path]
        file = media.path_for(sha)
        if file.is_file():
            # FileResponse: Range-Anfragen (Safari spielt Video nur damit), kein Einlesen in den Speicher.
            headers = _preview_headers(mime)
            headers.pop("Content-Type")
            return FileResponse(file, media_type=mime, headers=headers)
    return Response(b"Nicht gefunden.", status_code=404, headers=_preview_headers("text/plain; charset=utf-8"))
