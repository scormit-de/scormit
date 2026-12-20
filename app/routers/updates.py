"""Updates aus dem Admin-Bereich.

- ``GET  /api/v1/admin/updates``         Stand, mögliche Versionen, Verlauf
- ``POST /api/v1/admin/updates``         Update starten (frischer Code aus der App)
- ``GET  /api/v1/admin/updates/{uuid}``  Stand eines Auftrags (für die Anzeige)

Nur der Superadmin, nur mit Browser-Sitzung: API-Tokens und MCP kommen hier
nicht hin (``require_superadmin``). Starten verlangt zusätzlich eine
eingerichtete Zwei-Faktor-Anmeldung und einen frischen Code, auch wenn die
Sitzung schon bestätigt ist. Die App schreibt nur ``request.json``; ob und wie
das Update läuft, entscheidet der Update-Dienst des Servers
(``services/updates.py``, ``deploy/updater``).

Hinweis: ``from __future__ import annotations`` ist hier NICHT aktiv – wie in
``routers/mfa.py`` bricht slowapis ``@limiter.limit`` sonst die Auflösung der
Pydantic-Schemas.
"""
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import CurrentUser, require_superadmin
from ..exceptions import AppError, NotFound, ValidationError
from ..rate_limit import limiter
from ..schemas import Envelope, envelope
from ..schemas.updates import UpdateCreateIn, UpdateOut, UpdatesOverviewOut
from ..services import audit, mfa
from ..services import updates as updates_service

router = APIRouter(prefix="/api/v1/admin/updates", tags=["admin", "updates"])

MSG_NEEDS_2FA = (
    "Updates startet nur, wer die Zwei-Faktor-Anmeldung eingerichtet hat. "
    "Einschalten unter Admin → Einstellungen, einrichten im Profil."
)


@router.get("", response_model=Envelope[UpdatesOverviewOut])
def overview(
    user: Annotated[CurrentUser, Depends(require_superadmin)],
    db: Annotated[Session, Depends(get_db)],
):
    """Laufende Version, Kanal, Sperre, mögliche Versionen und die letzten 20 Aufträge."""
    updates_service.sync_status(db)
    mfa_ready = mfa.confirmed_totp(db, user.id) is not None
    return envelope(UpdatesOverviewOut(**updates_service.overview(db, mfa_ready=mfa_ready)))


@router.post("", response_model=Envelope[UpdateOut], status_code=201)
@limiter.limit("10/5minutes")
def create(
    request: Request,
    payload: UpdateCreateIn,
    user: Annotated[CurrentUser, Depends(require_superadmin)],
    db: Annotated[Session, Depends(get_db)],
):
    """Update auf ``target`` starten – nur mit frischem Code aus der Authenticator-App."""
    target = payload.target.strip()
    rel = updates_service.load_releases()
    if rel is None:
        raise AppError(409, "UPDATER_MISSING", updates_service.MSG_UPDATER_MISSING)
    if not updates_service.valid_tag(target):
        raise AppError(
            422,
            "UPDATE_TARGET_UNKNOWN",
            "Ungültiger Versionsname (erwartet z. B. v0.11.1 oder v0.12.0-rc1).",
            field="target",
        )
    updates_service.sync_status(db)
    if updates_service.active_row(db) is not None:
        raise AppError(409, "UPDATE_IN_PROGRESS", updates_service.MSG_IN_PROGRESS)
    updates_service.check_target(rel, target)

    # Der Code kommt zuletzt, damit ein Tippfehler bei der Version keinen Versuch kostet.
    totp = mfa.confirmed_totp(db, user.id)
    if totp is None:
        raise AppError(403, "UPDATE_NEEDS_2FA", MSG_NEEDS_2FA)
    code = payload.code.strip()
    if not code:
        raise ValidationError("Bitte den Code aus der Authenticator-App eingeben.", field="code")
    try:
        mfa.check_totp(db, user.user, totp, code, request)
    except AppError as exc:
        # Fehlversuch und Sperre hält mfa fest; hier kommt dazu, wofür der Code war.
        audit.write(
            db,
            action="update.code_failed",
            actor_user_id=user.id,
            target_type="user",
            target_id=user.id,
            payload={"to": target, "reason": getattr(exc, "code", None) or "invalid"},
            request=request,
        )
        db.commit()
        raise

    row = updates_service.create(db, user=user.user, target=target, rel=rel, request=request)
    db.commit()
    db.refresh(row)
    return envelope(UpdateOut(**updates_service.row_out(db, row)))


@router.get("/{update_uuid}", response_model=Envelope[UpdateOut])
def status(
    update_uuid: str,
    _user: Annotated[CurrentUser, Depends(require_superadmin)],
    db: Annotated[Session, Depends(get_db)],
):
    """Stand eines Auftrags; überträgt vorher ``status.json``."""
    updates_service.sync_status(db)
    row = updates_service.find(db, update_uuid)
    if row is None:
        raise NotFound("update", "Diesen Update-Auftrag gibt es nicht.")
    return envelope(UpdateOut(**updates_service.row_out(db, row, with_log=True)))
