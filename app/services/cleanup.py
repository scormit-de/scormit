"""Endgültiges Löschen alter Soft-Delete-Einträge (DSGVO: Speicherbegrenzung).

Übernommen aus HTML-Share (docs/herkunft.md), auf Scormit-Tabellen gekürzt.
Soft-Delete behält Daten zunächst (Papierkorb), aber nicht ewig. Default-TTL:
30 Tage nach ``deleted_at``, einstellbar über
``app_settings.cleanup_soft_delete_days``.

Wird täglich per APScheduler-Job ausgeführt (siehe ``app.main``).
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..db import SessionLocal
from ..models import Course, CourseMedia, MediaAsset, User, UserSession, UserToken
from ..services import media as media_service
from ..services import audit as audit_service
from ..services import settings as settings_repo

log = logging.getLogger(__name__)

DEFAULT_SOFT_DELETE_DAYS = 30
# Hochgeladen, aber nie in einem Kurs verwendet: so lange liegen lassen.
ORPHAN_MEDIA_DAYS = 7


def _ttl_days(db: Session) -> int:
    return int(
        settings_repo.get_scalar(db, "cleanup_soft_delete_days", DEFAULT_SOFT_DELETE_DAYS)
        or DEFAULT_SOFT_DELETE_DAYS
    )


def run_cleanup() -> dict:
    """Löscht Soft-Delete-Einträge, deren ``deleted_at`` älter als die TTL ist.

    Returns ein Dict mit den Anzahlen pro Tabelle — für Logs und Audit.
    Verwaiste Medien und H5P-Inhalte räumen eigene Läufe auf (Stufe 2 und 5).
    """
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        ttl_days = _ttl_days(db)
        cutoff = now - timedelta(days=ttl_days)
        log.info("Cleanup startet: alles mit deleted_at < %s (TTL %s Tage)", cutoff.isoformat(), ttl_days)
        counts: dict[str, int] = {}

        # Kurse: Versionen, Mitglieder, Medien-Verweise, H5P-Verweise und
        # Exporte hängen per ON DELETE CASCADE daran.
        counts["courses"] = db.execute(
            delete(Course).where(Course.deleted_at.is_not(None), Course.deleted_at < cutoff)
        ).rowcount

        # Users zuletzt; Sessions, Tokens, Mitgliedschaften gehen per CASCADE mit.
        old_users = db.execute(
            select(User).where(User.deleted_at.is_not(None), User.deleted_at < cutoff)
        ).scalars().all()
        for user in old_users:
            if user.htmlshare_link_ref:
                # ADR 0006: Konto gelöscht → Zuordnung auch in HTML-Share trennen (best effort)
                from . import htmlshare
                try:
                    htmlshare.disconnect(db, user.htmlshare_link_ref)
                except htmlshare.HtmlShareError as exc:
                    log.warning("HTML-Share-Zuordnung von Konto %s nicht getrennt: %s", user.id, exc.message)
            db.delete(user)
        counts["users"] = len(old_users)

        counts["expired_sessions"] = db.execute(
            delete(UserSession).where(UserSession.expires_at < now)
        ).rowcount
        counts["used_or_expired_user_tokens"] = db.execute(
            delete(UserToken).where((UserToken.used_at.is_not(None)) | (UserToken.expires_at < now))
        ).rowcount

        # OAuth (Stufe 7): Codes, beendete Verbindungen, ungenutzte Clients
        from . import oauth as oauth_service

        counts.update(oauth_service.cleanup(db, now))

        # Audit-Log: Löschfrist (audit_retention_days, 0 = nie)
        counts.update(audit_service.cleanup(db, now))
        db.commit()

        counts["orphan_media"] = cleanup_media(db, now)
        db.commit()

        # Exporte nach 7 Tagen, Vorschauen nach 2 Stunden (Stufe 3)
        from . import exporter, preview

        counts["expired_exports"] = exporter.cleanup(db, now)
        counts["expired_previews"] = preview.cleanup(now)
        db.commit()

        # Verwaiste H5P-Inhalte (Stufe 5.5)
        from . import h5p as h5p_service

        counts["orphan_h5p"] = h5p_service.cleanup(db, now)
        from . import backups as backups_service

        counts["backups"] = backups_service.cleanup(db, now)
        db.commit()
        log.info("Cleanup fertig: %s", counts)
        return counts


def cleanup_media(db: Session, now: datetime) -> int:
    """``course_media`` neu berechnen, dann unbenutzte Medien löschen (Stufe 2.3).

    Ein Medium bleibt, solange ein Arbeitsstand oder eine Version darauf
    verweist, und mindestens ``ORPHAN_MEDIA_DAYS`` nach dem Hochladen.
    """
    for course in db.execute(select(Course)).scalars():
        media_service.recompute(db, course)
    db.flush()
    # Benutzt: in einem Kurs – und die umgewandelte Datei eines benutzten Mediums (replaced_by).
    used = set(db.execute(select(CourseMedia.sha256)).scalars())
    frontier = set(used)
    while frontier:
        nxt = set(db.execute(
            select(MediaAsset.replaced_by).where(MediaAsset.sha256.in_(frontier), MediaAsset.replaced_by.is_not(None))
        ).scalars()) - used
        used |= nxt
        frontier = nxt
    orphans = [
        a for a in db.execute(
            select(MediaAsset).where(MediaAsset.created_at < now - timedelta(days=ORPHAN_MEDIA_DAYS))
        ).scalars().all()
        if a.sha256 not in used
    ]
    for asset in orphans:
        db.delete(asset)
    db.flush()
    for asset in orphans:
        try:
            media_service.path_for(asset.sha256).unlink(missing_ok=True)
        except OSError as exc:  # pragma: no cover
            log.warning("Medium %s nicht gelöscht: %s", asset.sha256, exc)
    return len(orphans)
