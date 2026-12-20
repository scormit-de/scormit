"""Konto-Sicherung (`/api/v1/me/backups`, Stufe 9c).

Stand lesen, anfordern und Automatik gehen mit der Browser-Sitzung oder einem
Token mit dem Scope ``backups:write`` (ADR 0007; damit auch über MCP).
Herunterladen, Löschen und Einspielen bleiben der Browser-Sitzung vorbehalten
(Datenmenge, Nähe zu Geheimnissen). Download nur für die Eigentümerin.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Request, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from ..db import get_db
from ..deps import CurrentUser, cookie_only, session_or_scope
from ..exceptions import AppError
from ..models import User, UserBackup
from ..schemas import envelope
from ..services import audit, backup_import, backups

router = APIRouter(prefix="/api/v1/me/backups", tags=["backups"])
CHUNK = 1024 * 1024


def _state(db: Session, account: User) -> dict:
    due = backups.next_due_at(db, account)
    return {
        "enabled": backups.enabled(db),
        "autoEnabled": backups.auto_enabled(db),
        "maxMb": backups.max_bytes(db) // 1024 // 1024,
        "retentionDays": backups.retention(db).days,
        "settings": {"mode": account.backup_mode, "intervalDays": account.backup_interval_days},
        "nextDueAt": due.isoformat() if due else None,
        "lastReadyAt": (lambda v: v.isoformat() if v else None)(backups.last_ready_at(db, account.id)),
        "ownedCourses": len(backups.owned_courses(db, account.id)),
        "items": [backups.as_dict(r) for r in backups.list_backups(db, account.id)],
    }


@router.get("")
def list_my_backups(
    user: Annotated[CurrentUser, Depends(session_or_scope("backups:write"))],
    db: Annotated[Session, Depends(get_db)],
):
    """Eigene Sicherungen, Einstellungen, nächster Termin."""
    return envelope(_state(db, user.user))


@router.post("", status_code=202)
def create_backup(
    request: Request,
    user: Annotated[CurrentUser, Depends(session_or_scope("backups:write"))],
    db: Annotated[Session, Depends(get_db)],
):
    """Sicherung anfordern; sie wird im Hintergrund gebaut (Stand per GET abfragen)."""
    row = backups.request_backup(db, user.user)
    audit.write(db, action="backup.requested", actor_user_id=user.id, target_type="backup",
                payload={"via": user.auth_method}, request=request)
    db.commit()
    return envelope(backups.as_dict(row))


class BackupSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["off", "remind", "auto"]
    intervalDays: Literal[7, 14, 30] = 14


@router.put("/settings")
def save_settings(
    payload: BackupSettings,
    user: Annotated[CurrentUser, Depends(session_or_scope("backups:write"))],
    db: Annotated[Session, Depends(get_db)],
):
    """Erinnerung bzw. automatische Sicherung einstellen."""
    backups.require_enabled(db)
    if payload.mode == "auto" and not backups.auto_enabled(db):
        raise AppError(422, "BACKUP_AUTO_DISABLED", "Automatische Sicherungen sind auf diesem Server abgeschaltet.")
    account = db.get(User, user.id)
    account.backup_mode, account.backup_interval_days = payload.mode, payload.intervalDays
    db.commit()
    return envelope(_state(db, account))


@router.get("/{backup_id}/download")
def download_backup(
    backup_id: uuid.UUID,
    user: Annotated[CurrentUser, Depends(cookie_only)],
    db: Annotated[Session, Depends(get_db)],
):
    row = backups.get_own(db, user.id, backup_id, "export")
    path = backups.file_path(row)
    if row.status != "ready" or not path.is_file():
        raise AppError(404, "BACKUP_NOT_READY", "Diese Sicherung ist nicht (mehr) verfügbar.")
    row.downloaded_at = datetime.now(timezone.utc)
    db.commit()
    return FileResponse(path, media_type="application/zip", filename=backups.download_name(row),
                        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


@router.delete("/{backup_id}", status_code=204)
def delete_backup(
    backup_id: uuid.UUID,
    user: Annotated[CurrentUser, Depends(cookie_only)],
    db: Annotated[Session, Depends(get_db)],
):
    row = backups.get_own(db, user.id, backup_id)
    if row.status in ("pending", "running"):
        raise AppError(409, "BACKUP_RUNNING", "Die Sicherung wird gerade erstellt.")
    backups.delete_backup(db, row)
    db.commit()
    return Response(status_code=204)


# --- Einspielen -------------------------------------------------------------------------

@router.post("/import", status_code=201)
async def upload_import(
    user: Annotated[CurrentUser, Depends(cookie_only)],
    db: Annotated[Session, Depends(get_db)],
    file: Annotated[UploadFile, File()],
):
    """ZIP hochladen und prüfen (Probelauf). Angelegt wird erst mit ``apply``."""
    backups.require_enabled(db)
    limit = backups.max_bytes(db)
    if backups.imports_today(db, user.id) >= backups.max_per_day(db) * 2:
        raise AppError(429, "BACKUP_LIMIT", "Heute wurden schon genug Sicherungen hochgeladen. Versuche es morgen wieder.")
    row = UserBackup(user_id=user.id, kind="import", status="pending", trigger="manual")
    db.add(row)
    db.commit()
    path = backups.file_path(row)
    size = 0
    try:
        with path.open("wb") as fh:
            while chunk := await file.read(CHUNK):
                size += len(chunk)
                if size > limit:
                    raise AppError(413, "BACKUP_TOO_LARGE", f"Die Datei ist größer als {limit // 1024 // 1024} MB.")
                fh.write(chunk)
        preview = await run_in_threadpool(backup_import.plan, db, user.user, path, limit)
    except AppError as exc:
        path.unlink(missing_ok=True)
        db.rollback()
        row = db.get(UserBackup, row.id)
        row.status, row.error, row.size_bytes = "failed", exc.message[:1000], size
        db.commit()
        raise
    row.status, row.size_bytes, row.preview = "ready", size, preview
    row.course_count = len(preview["courses"])
    row.ready_at = datetime.now(timezone.utc)
    db.commit()
    return envelope(backups.as_dict(row))


@router.post("/import/{backup_id}/apply")
async def apply_import(
    backup_id: uuid.UUID,
    request: Request,
    user: Annotated[CurrentUser, Depends(cookie_only)],
    db: Annotated[Session, Depends(get_db)],
):
    """Geprüfte Sicherung übernehmen: neue Kurse, nichts wird überschrieben."""
    backups.require_enabled(db)
    row = backups.get_own(db, user.id, backup_id, "import")
    path = backups.file_path(row)
    if row.status != "ready" or not path.is_file():
        raise AppError(409, "BACKUP_NOT_READY", "Diese Sicherung wurde schon eingespielt oder ist abgelaufen.")
    try:
        result = await run_in_threadpool(backup_import.apply, db, user.user, row, path, backups.max_bytes(db))
    except AppError:
        db.rollback()
        raise
    path.unlink(missing_ok=True)
    return envelope(result)
