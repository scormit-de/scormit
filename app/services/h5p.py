"""H5P in der App (Stufe 5): Freigabeliste, Zuordnung Inhalt ↔ Kurs, Aufräumen.

``h5p_contents`` führt Buch, welcher H5P-Inhalt zu welchem Kurs gehört. Der
Proxy lässt Inhalte nur für Mitglieder dieses Kurses durch, Blöcke dürfen nur
auf Inhalte des eigenen Kurses zeigen.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from ..models import Course, CourseMember, CourseVersion, H5PContent
from . import h5p_client
from . import settings as settings_service

log = logging.getLogger(__name__)
ORPHAN_DAYS = 7


def available(db: Session) -> bool:
    return h5p_client.configured() and bool(settings_service.get_scalar(db, "h5p_enabled", True))


def allowed_types(db: Session) -> set[str]:
    return set(settings_service.get_scalar(db, "h5p_allowed_types", []) or [])


def machine_name(library: str) -> str:
    """``"H5P.MultiChoice 1.16"`` → ``"H5P.MultiChoice"``."""
    return str(library).split(" ")[0]


def library_allowed(db: Session, library: str) -> bool:
    return machine_name(library) in allowed_types(db)


def caller(user) -> h5p_client.Caller:
    """Aus ``CurrentUser``."""
    return h5p_client.Caller(user.id, user.user.display_name, user.user.role)


def register(db: Session, content_id: str, course_id, library: str, user_id: int | None) -> None:
    db.execute(
        pg_insert(H5PContent)
        .values(content_id=str(content_id), course_id=course_id, library=library[:100], created_by=user_id)
        .on_conflict_do_nothing()
    )


def course_of(db: Session, content_id: str):
    return db.execute(select(H5PContent.course_id).where(H5PContent.content_id == str(content_id))).scalar_one_or_none()


def member_role(db: Session, content_id: str, user_id: int) -> str | None:
    """Rolle der Person im Kurs, zu dem der Inhalt gehört (None = kein Zugriff)."""
    return db.execute(
        select(CourseMember.role)
        .join(H5PContent, H5PContent.course_id == CourseMember.course_id)
        .join(Course, Course.id == CourseMember.course_id)
        .where(H5PContent.content_id == str(content_id), CourseMember.user_id == user_id, Course.deleted_at.is_(None))
    ).scalar_one_or_none()


def content_ids(doc: dict) -> set[str]:
    return {
        str(b["data"]["contentId"])
        for lesson in doc.get("lessons", [])
        for b in lesson.get("blocks", [])
        if b.get("type") == "h5p" and isinstance(b.get("data"), dict) and b["data"].get("contentId")
    }


def cleanup(db: Session, now: datetime) -> int:
    """Verwaiste H5P-Inhalte löschen (5.5): in keinem Arbeitsstand und keiner Version
    ihres Kurses, älter als 7 Tage. Dazu Inhalte im Dienst ohne Kurs (Kurs gelöscht)."""
    if not h5p_client.configured():
        return 0
    cutoff = now - timedelta(days=ORPHAN_DAYS)
    used: dict = {}
    for course in db.execute(select(Course)).scalars():
        ids = content_ids(course.draft)
        for snap in db.execute(select(CourseVersion.snapshot).where(CourseVersion.course_id == course.id)).scalars():
            ids |= content_ids(snap)
        used[course.id] = ids
    removed = 0
    rows = db.execute(select(H5PContent).where(H5PContent.created_at < cutoff)).scalars().all()
    for row in rows:
        if row.content_id in used.get(row.course_id, set()):
            continue
        try:
            h5p_client.delete_content(row.content_id)
        except h5p_client.H5PError as exc:
            if exc.status != 404:
                log.warning("H5P-Inhalt %s nicht gelöscht: %s", row.content_id, exc)
                continue
        except h5p_client.H5PUnavailable:
            return removed
        db.delete(row)
        removed += 1
    db.flush()
    known = set(db.execute(select(H5PContent.content_id)).scalars())
    try:
        for item in h5p_client.list_contents():
            if item["contentId"] in known or not item.get("modified"):
                continue
            if datetime.fromisoformat(item["modified"].replace("Z", "+00:00")) < cutoff:
                h5p_client.delete_content(item["contentId"])
                removed += 1
    except (h5p_client.H5PUnavailable, h5p_client.H5PError) as exc:
        log.warning("H5P-Aufräumen unvollständig: %s", exc)
    return removed


def copy_contents(user, doc: dict) -> list[tuple[str, str]]:
    """H5P-Inhalte eines kopierten Kurses verdoppeln; stellt die Blöcke um und gibt
    die neuen (contentId, Bibliothek) zurück. Zuordnen zum Kurs erst, wenn er
    angelegt ist (``register``). Wirft ``H5PUnavailable``/``H5PError`` weiter."""
    mapping: dict[str, str] = {}
    created: list[tuple[str, str]] = []
    for lesson in doc["lessons"]:
        for block in lesson["blocks"]:
            if block["type"] != "h5p":
                continue
            old = str(block["data"]["contentId"])
            if old not in mapping:
                mapping[old] = h5p_client.copy_content(old, caller(user))
                created.append((mapping[old], block["data"]["library"]))
            block["data"]["contentId"] = mapping[old]
    return created
