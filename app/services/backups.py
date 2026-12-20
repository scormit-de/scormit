"""Konto-Sicherung (Stufe 9c): Export im Hintergrund, Grenzen, Aufräumen, Erinnerung.

Übernommen aus HTML-Share (``app/services/backups.py``, Plan
``2026-11-06-nutzer-backup.md``): Abläufe, Grenzen und Schutz. Das Format ist
Scormit-eigen::

    manifest.json                     format, backup_format_version, App-Stand, files[] {path,size,sha256}
    account.json                      Profil-Einstellungen, Kurse mit Versionen und H5P-Inhalten
    content/<kurs>/course.json        Arbeitsstand
    content/<kurs>/versions/<n>.json  Versionen
    media/<sha256>.<ext>              verwendete Medien (nach dem Umwandeln die neue Datei)
    h5p/<contentId>.h5p               H5P-Inhalte als .h5p-Paket
    README.html                       Erklärung

Gesichert werden nur Kurse, die man besitzt (``owner``). Nie dabei: Mitglieder,
Tokens, OAuth-Verbindungen, Passwörter, 2FA, Export-ZIPs.
Verweise laufen über Paketpfade und Kurs-UUIDs, nie über Datenbank-IDs.
Geprüft wird beim Einspielen ``backup_format_version``, nicht die App-Version.
"""
from __future__ import annotations

import asyncio
import hashlib
import html
import json
import logging
import os
import shutil
import zipfile
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from ..exceptions import AppError
from ..models import Course, CourseMember, CourseVersion, User, UserBackup
from ..version import APP_VERSION, alembic_revision, git_commit
from . import audit, h5p_client, package_content
from . import h5p as h5p_service
from . import media as media_service
from . import settings as settings_service

log = logging.getLogger(__name__)

FORMAT = "scormit-account-backup"
BACKUP_FORMAT_VERSION = 1
MANIFEST = "manifest.json"
ACCOUNT = "account.json"
STALE_AFTER = timedelta(hours=6)
LOCK_KEY = 0x5C0B_AC01  # Advisory-Lock: nur ein Bauvorgang gleichzeitig
INTERVALS = (7, 14, 30)
MODES = ("off", "remind", "auto")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _int(db: Session, key: str, default: int, low: int, high: int) -> int:
    try:
        value = int(settings_service.get_scalar(db, key, default) or default)
    except (TypeError, ValueError):
        value = default
    return max(low, min(high, value))


def enabled(db: Session) -> bool:
    return bool(settings_service.get_scalar(db, "backups_enabled", True))


def auto_enabled(db: Session) -> bool:
    return enabled(db) and bool(settings_service.get_scalar(db, "backup_auto_enabled", True))


def require_enabled(db: Session) -> None:
    if not enabled(db):
        raise AppError(403, "BACKUPS_DISABLED", "Konto-Sicherungen sind auf diesem Server abgeschaltet.")


def max_bytes(db: Session) -> int:
    return _int(db, "backup_max_mb", 500, 10, 5000) * 1024 * 1024


def max_per_day(db: Session) -> int:
    return _int(db, "backup_max_per_day", 3, 1, 20)


def retention(db: Session) -> timedelta:
    return timedelta(days=_int(db, "backup_retention_days", 7, 1, 60))


def backup_dir() -> Path:
    path = Path(os.environ.get("DATA_DIR", "/app/data")) / "backups"
    path.mkdir(parents=True, exist_ok=True)
    return path


def file_path(row: UserBackup) -> Path:
    return backup_dir() / f"{row.uuid}.zip"


def download_name(row: UserBackup) -> str:
    stamp = (row.ready_at or row.created_at or _now()).strftime("%Y-%m-%d")
    return f"scormit-sicherung-{stamp}.zip"


def as_dict(row: UserBackup) -> dict:
    out = {
        "id": str(row.uuid), "kind": row.kind, "status": row.status, "trigger": row.trigger,
        "bytes": row.size_bytes, "courses": row.course_count, "error": row.error,
        "createdAt": row.created_at.isoformat() if row.created_at else None,
        "readyAt": row.ready_at.isoformat() if row.ready_at else None,
        "expiresAt": row.expires_at.isoformat() if row.expires_at else None,
        "downloadedAt": row.downloaded_at.isoformat() if row.downloaded_at else None,
    }
    if row.kind == "import" and row.preview is not None:
        out["preview"] = row.preview
    return out


# --- Aufträge --------------------------------------------------------------------

def request_backup(db: Session, user: User, trigger: str = "manual") -> UserBackup:
    """Neuen Export-Auftrag anlegen (eine offene Sicherung je Person, Tagesgrenze)."""
    require_enabled(db)
    open_ = db.execute(
        select(UserBackup).where(UserBackup.user_id == user.id, UserBackup.kind == "export",
                                 UserBackup.status.in_(("pending", "running")))
    ).scalar_one_or_none()
    if open_ is not None:
        raise AppError(409, "BACKUP_RUNNING", "Eine Sicherung wird gerade erstellt. Bitte warte, bis sie fertig ist.")
    today = db.execute(
        select(func.count()).select_from(UserBackup).where(
            UserBackup.user_id == user.id, UserBackup.kind == "export",
            UserBackup.created_at > _now() - timedelta(days=1))
    ).scalar() or 0
    if today >= max_per_day(db):
        raise AppError(429, "BACKUP_LIMIT", f"Höchstens {max_per_day(db)} Sicherungen am Tag. Versuche es morgen wieder.")
    if not owned_courses(db, user.id):
        raise AppError(422, "BACKUP_EMPTY", "Du besitzt noch keinen Kurs. Es gibt nichts zu sichern.")
    row = UserBackup(user_id=user.id, kind="export", status="pending", trigger=trigger)
    db.add(row)
    db.flush()
    return row


def imports_today(db: Session, user_id: int) -> int:
    return db.execute(select(func.count()).select_from(UserBackup).where(
        UserBackup.user_id == user_id, UserBackup.kind == "import",
        UserBackup.created_at > _now() - timedelta(days=1))).scalar() or 0


def owned_courses(db: Session, user_id: int) -> list[Course]:
    return list(db.execute(
        select(Course).join(CourseMember, CourseMember.course_id == Course.id)
        .where(CourseMember.user_id == user_id, CourseMember.role == "owner", Course.deleted_at.is_(None))
        .order_by(Course.created_at)
    ).scalars())


def get_own(db: Session, user_id: int, backup_uuid, kind: str | None = None) -> UserBackup:
    row = db.execute(select(UserBackup).where(UserBackup.uuid == backup_uuid, UserBackup.user_id == user_id)).scalar_one_or_none()
    if row is None or (kind and row.kind != kind):
        raise AppError(404, "BACKUP_NOT_FOUND", "Diese Sicherung gibt es nicht.")
    return row


def list_backups(db: Session, user_id: int) -> list[UserBackup]:
    return list(db.execute(
        select(UserBackup).where(UserBackup.user_id == user_id, UserBackup.status != "expired")
        .order_by(UserBackup.created_at.desc()).limit(20)
    ).scalars())


def delete_backup(db: Session, row: UserBackup) -> None:
    file_path(row).unlink(missing_ok=True)
    row.status = "expired"


# --- Bauen -------------------------------------------------------------------------

@dataclass
class Built:
    size: int
    courses: int


class _Writer:
    """ZIP schreiben, Prüfsummen und Größe mitzählen."""

    def __init__(self, zf: zipfile.ZipFile, limit: int):
        self.zf, self.limit, self.size, self.files = zf, limit, 0, []

    def add(self, name: str, data: bytes, compress: bool = True) -> None:
        self.size += len(data)
        if self.size > self.limit:
            raise AppError(413, "BACKUP_TOO_LARGE",
                           f"Deine Kurse sind zusammen größer als {self.limit // 1024 // 1024} MB. "
                           "Bitte wende dich an den Admin.")
        info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED if compress else zipfile.ZIP_STORED
        info.external_attr = 0o644 << 16
        self.zf.writestr(info, data)
        self.files.append({"path": name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()})

    def add_json(self, name: str, value) -> None:
        self.add(name, json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8"))


def _display(user: User | None) -> str:
    if user is None:
        return ""
    return f"{user.first_name} {user.last_name}".strip() or (user.email or "")


def readme(user: User, courses: list[dict], created: datetime) -> bytes:
    rows = "".join(f"<li>{html.escape(c['title'])} ({len(c['versions'])} Versionen)</li>" for c in courses)
    return f"""<!doctype html>
<html lang="de"><head><meta charset="utf-8"><title>Scormit-Sicherung</title></head>
<body style="font-family:system-ui,sans-serif;max-width:40rem;margin:2rem auto;line-height:1.5">
<h1>Sicherung deiner Scormit-Kurse</h1>
<p>Erstellt am {created.strftime('%d.%m.%Y um %H:%M')} UTC für {html.escape(_display(user))}.</p>
<p>Diese Datei enthält deine eigenen Kurse mit allen gespeicherten Versionen, Bildern, Videos und H5P-Inhalten.
Kolleg:innen, Freigaben, Passwörter und Zugangsschlüssel sind <strong>nicht</strong> enthalten.</p>
<h2>Einspielen</h2>
<p>In Scormit: <em>Profil → Sicherung → Sicherung einspielen</em>. Das geht auf dieser und auf jeder anderen
Scormit-Instanz mit gleicher oder neuerer Version. Vorher zeigt Scormit, was angelegt wird; bestehende Kurse
werden nie überschrieben.</p>
<h2>Enthaltene Kurse</h2>
<ul>{rows}</ul>
<p>Die Kurse liegen auch als JSON-Dateien im Ordner <code>content/</code>; das Format beschreibt
<code>schema/course.schema.json</code> im Scormit-Quelltext.</p>
</body></html>
""".encode("utf-8")


def build(db: Session, user: User, dest: Path, limit: int) -> Built:
    """Sicherung von ``user`` nach ``dest`` schreiben."""
    courses = owned_courses(db, user.id)
    if not courses:
        raise AppError(422, "BACKUP_EMPTY", "Du besitzt noch keinen Kurs. Es gibt nichts zu sichern.")
    created = _now()
    with zipfile.ZipFile(dest, "w") as zf:
        w = _Writer(zf, limit)
        account_courses = []
        media_done: set[str] = set()
        for course in courses:
            base = f"content/{course.id}"
            versions = db.execute(
                select(CourseVersion, User).outerjoin(User, User.id == CourseVersion.created_by)
                .where(CourseVersion.course_id == course.id).order_by(CourseVersion.number)
            ).all()
            w.add_json(f"{base}/course.json", course.draft)
            docs = [course.draft]
            meta = []
            for version, author in versions:
                w.add_json(f"{base}/versions/{version.number}.json", version.snapshot)
                docs.append(version.snapshot)
                meta.append({"number": version.number, "file": f"{base}/versions/{version.number}.json",
                             "note": version.note, "source": version.source,
                             "createdAt": version.created_at.isoformat(), "author": _display(author)})
            # Medien (ausgeliefert wird die aktuelle Datei, auch nach dem Umwandeln)
            media_refs: dict[str, str] = {}
            for sha in sorted(set().union(*(media_service.refs_in(d) for d in docs))):
                asset = media_service.resolve(db, sha)
                path = media_service.path_for(asset.sha256) if asset else None
                if asset is None or not path.is_file():
                    continue
                name = f"media/{sha}.{package_content.EXTENSIONS.get(asset.mime, 'bin')}"
                media_refs[sha] = name
                if sha not in media_done:
                    w.add(name, path.read_bytes(), compress=asset.mime in ("image/svg+xml", "text/vtt"))
                    media_done.add(sha)
            # H5P als .h5p-Paket
            h5p = []
            for cid in sorted(set().union(*(h5p_service.content_ids(d) for d in docs))):
                try:
                    data = h5p_client.export_package(cid)
                except (h5p_client.H5PUnavailable, h5p_client.H5PError) as exc:
                    raise AppError(503, "BACKUP_H5P_UNAVAILABLE",
                                   f"Ein H5P-Inhalt ließ sich nicht sichern ({exc}). Bitte später noch einmal versuchen.") from exc
                w.add(f"h5p/{cid}.h5p", data, compress=False)
                library = next((b["data"].get("library") for d in docs for lesson in d.get("lessons", [])
                                for b in lesson.get("blocks", []) if b.get("type") == "h5p"
                                and b.get("data", {}).get("contentId") == cid), None)
                h5p.append({"contentId": cid, "library": library, "file": f"h5p/{cid}.h5p"})
            account_courses.append({
                "id": str(course.id), "title": course.title, "path": f"{base}/course.json",
                "createdAt": course.created_at.isoformat(), "versions": meta,
                "media": media_refs, "h5p": h5p,
            })
        w.add_json(ACCOUNT, {
            "profile": {"themePref": user.theme_pref, "backupMode": user.backup_mode,
                        "backupIntervalDays": user.backup_interval_days},
            "courses": account_courses,
        })
        w.add("README.html", readme(user, account_courses, created))
        manifest = {
            "format": FORMAT,
            "backup_format_version": BACKUP_FORMAT_VERSION,
            "app": "Scormit",
            "app_version": APP_VERSION,
            "git_commit": git_commit(),
            "alembic_revision": alembic_revision(db),
            "instance": str(settings_service.get_scalar(db, "share_host", "") or ""),
            "created_at": created.isoformat(),
            "user_display_name": _display(user),
            "files": w.files,
        }
        raw = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
        info = zipfile.ZipInfo(MANIFEST, date_time=(1980, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        info.external_attr = 0o644 << 16
        zf.writestr(info, raw)
    return Built(size=dest.stat().st_size, courses=len(courses))


def _fail(db: Session, row_id: int, message: str) -> None:
    db.rollback()
    row = db.get(UserBackup, row_id)
    if row is not None:
        row.status, row.error = "failed", message[:1000]
        db.commit()


def _claim(db: Session) -> int | None:
    db.execute(
        update(UserBackup).where(UserBackup.status == "running", UserBackup.started_at < _now() - STALE_AFTER)
        .values(status="failed", error="Die Sicherung wurde unterbrochen.")
    )
    row = db.execute(
        select(UserBackup).where(UserBackup.kind == "export", UserBackup.status == "pending")
        .order_by(UserBackup.created_at).limit(1).with_for_update(skip_locked=True)
    ).scalar_one_or_none()
    if row is None:
        db.commit()
        return None
    row.status, row.started_at = "running", _now()
    db.commit()
    return row.id


def process_next(db: Session) -> bool:
    """Einen Export-Auftrag bauen. ``True``, wenn es einen gab."""
    row_id = _claim(db)
    if row_id is None:
        return False
    row = db.get(UserBackup, row_id)
    user = db.get(User, row.user_id)
    dest = file_path(row)
    tmp = dest.with_suffix(".part")
    limit = max_bytes(db)
    free = shutil.disk_usage(backup_dir()).free
    if free < 2 * 1024 * 1024 * 1024 and free < limit * 2:
        _fail(db, row_id, "Auf dem Server ist gerade zu wenig Platz. Bitte wende dich an den Admin.")
        return True
    try:
        built = build(db, user, tmp, limit)
        os.replace(tmp, dest)
    except AppError as exc:
        tmp.unlink(missing_ok=True)
        _fail(db, row_id, exc.message)
        return True
    except Exception as exc:  # pragma: no cover - unerwartet
        log.exception("Sicherung %s fehlgeschlagen", row_id)
        tmp.unlink(missing_ok=True)
        _fail(db, row_id, f"Die Sicherung ist fehlgeschlagen: {type(exc).__name__}")
        return True
    row = db.get(UserBackup, row_id)
    now = _now()
    row.status, row.size_bytes, row.course_count = "ready", built.size, built.courses
    row.ready_at, row.expires_at, row.error = now, now + retention(db), None
    for old in db.execute(select(UserBackup).where(
            UserBackup.user_id == row.user_id, UserBackup.kind == "export",
            UserBackup.status == "ready", UserBackup.id != row.id)).scalars():
        delete_backup(db, old)  # nur die neueste bleibt
    audit.write(db, action="backup.created", actor_user_id=row.user_id, target_type="backup",
                payload={"bytes": built.size, "courses": built.courses, "trigger": row.trigger})
    db.commit()
    if row.trigger == "scheduled":
        notify_ready(db, row)
    return True


def run_jobs() -> int:
    """Scheduler (alle 15 s): offene Sicherungen bauen, eine nach der anderen."""
    from ..db import SessionLocal

    done = 0
    with SessionLocal() as db:
        if not db.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": LOCK_KEY}).scalar():
            return 0
        try:
            while process_next(db):
                done += 1
        finally:
            db.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": LOCK_KEY})
            db.commit()
    return done


# --- Erinnern und automatisch sichern --------------------------------------------------

def last_ready_at(db: Session, user_id: int) -> datetime | None:
    return db.execute(select(func.max(UserBackup.ready_at)).where(
        UserBackup.user_id == user_id, UserBackup.kind == "export", UserBackup.ready_at.is_not(None))).scalar()


def next_due_at(db: Session, user: User) -> datetime | None:
    if user.backup_mode == "off":
        return None
    base = max(filter(None, [last_ready_at(db, user.id), user.backup_notified_at, user.created_at]))
    return base + timedelta(days=user.backup_interval_days)


def _send_mail(db: Session, *, recipient: str, subject: str, body_html: str, body_text: str) -> bool:
    """Mail aus einem Hintergrundjob (eigene Ereignisschleife). ``False`` bei Fehler."""
    from . import mail

    try:
        asyncio.run(mail.send(db, subject=subject, recipients=[recipient], body_html=body_html, body_text=body_text))
        return True
    except Exception as exc:  # noqa: BLE001 — Mail darf den Job nicht abbrechen
        log.warning("Mail an %s nicht gesendet: %s", recipient, exc)
        return False


def _profile_url(db: Session) -> str:
    host = str(settings_service.get_scalar(db, "share_host", "") or "").strip()
    return f"https://{host}/profil#sicherung" if host else "/profil#sicherung"


def _app_name(db: Session) -> str:
    return str(settings_service.get_scalar(db, "app_name", "Scormit") or "Scormit")


def render_reminder(db: Session, user: User) -> tuple[str, str, str]:
    name, url = _app_name(db), _profile_url(db)
    hello = html.escape(user.first_name or "zusammen")
    text_ = (f"Hallo {user.first_name or 'zusammen'},\n\ndu wolltest daran erinnert werden, deine Kurse in {name} zu sichern. "
             f"Das geht unter Profil → Sicherung:\n{url}\n\nDie Sicherung enthält deine eigenen Kurse mit allen Versionen.\n")
    body = (f"<p>Hallo {hello},</p><p>du wolltest daran erinnert werden, deine Kurse in {html.escape(name)} zu sichern. "
            f"Das geht unter <a href=\"{html.escape(url)}\">Profil → Sicherung</a>.</p>"
            "<p>Die Sicherung enthält deine eigenen Kurse mit allen Versionen.</p>")
    return f"Erinnerung: Kurse in {name} sichern", body, text_


def render_ready(db: Session, user: User, row: UserBackup) -> tuple[str, str, str]:
    name, url = _app_name(db), _profile_url(db)
    until = row.expires_at.strftime("%d.%m.%Y") if row.expires_at else ""
    mb = f"{(row.size_bytes or 0) / 1024 / 1024:.1f}".replace(".", ",")
    text_ = (f"Hallo {user.first_name or 'zusammen'},\n\ndeine automatische Sicherung ({row.course_count} Kurse, {mb} MB) "
             f"liegt bis {until} zum Herunterladen bereit: Profil → Sicherung\n{url}\n\n"
             "Aus Sicherheitsgründen steht kein Download-Link in dieser Mail.\n")
    body = (f"<p>Hallo {html.escape(user.first_name or 'zusammen')},</p>"
            f"<p>deine automatische Sicherung ({row.course_count} Kurse, {mb} MB) liegt bis {until} zum Herunterladen bereit: "
            f"<a href=\"{html.escape(url)}\">Profil → Sicherung</a>.</p>"
            "<p>Aus Sicherheitsgründen steht kein Download-Link in dieser Mail.</p>")
    return f"Deine Sicherung in {name} ist fertig", body, text_


def notify_ready(db: Session, row: UserBackup) -> bool:
    user = db.get(User, row.user_id)
    if user is None or not user.email:
        return False
    subject, body, text_ = render_ready(db, user, row)
    return _send_mail(db, recipient=user.email, subject=subject, body_html=body, body_text=text_)


def schedule_due(db: Session, now: datetime | None = None) -> dict:
    """Fällige Erinnerungen schicken bzw. automatische Sicherungen anlegen."""
    now = now or _now()
    counts = {"reminded": 0, "scheduled": 0}
    if not enabled(db):
        return counts
    users = db.execute(select(User).where(User.backup_mode != "off", User.is_active.is_(True),
                                          User.deleted_at.is_(None))).scalars().all()
    for user in users:
        due = next_due_at(db, user)
        if due is None or due > now:
            continue
        if user.backup_mode == "auto" and auto_enabled(db):
            try:
                request_backup(db, user, trigger="scheduled")
            except AppError as exc:
                log.info("Automatische Sicherung für %s übersprungen: %s", user.id, exc.code)
                db.rollback()
                if exc.code == "BACKUP_EMPTY":
                    user.backup_notified_at = now
                    db.commit()
                continue
            user.backup_notified_at = now
            db.commit()
            counts["scheduled"] += 1
        elif user.email:
            subject, body, text_ = render_reminder(db, user)
            if _send_mail(db, recipient=user.email, subject=subject, body_html=body, body_text=text_):
                counts["reminded"] += 1
            user.backup_notified_at = now
            db.commit()
    return counts


def run_schedule() -> dict:
    from ..db import SessionLocal

    with SessionLocal() as db:
        return schedule_due(db)


# --- Aufräumen -------------------------------------------------------------------------

def cleanup(db: Session, now: datetime | None = None) -> int:
    """Abgelaufene Dateien, hängende Aufträge, verwaiste Dateien ohne Zeile."""
    now = now or _now()
    removed = 0
    for row in db.execute(select(UserBackup).where(
            UserBackup.status.in_(("ready", "failed", "applied", "pending")),
            UserBackup.kind.in_(("export", "import")))).scalars():
        expired = (row.expires_at and row.expires_at < now) or \
            (row.status in ("failed", "applied") and row.created_at < now - timedelta(days=1)) or \
            (row.kind == "import" and row.created_at < now - timedelta(days=1))
        if expired:
            delete_backup(db, row)
            removed += 1
    known = {f"{u}.zip" for u in db.execute(select(UserBackup.uuid).where(UserBackup.status != "expired")).scalars()}
    for path in backup_dir().glob("*"):
        if path.name not in known and path.stat().st_mtime < (now - timedelta(hours=6)).timestamp():
            path.unlink(missing_ok=True)
            removed += 1
    db.flush()
    return removed
