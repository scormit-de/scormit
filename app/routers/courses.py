"""Kurse, Lektionen, Blöcke, Versionen, Mitglieder (`/api/v1/courses`).

Kursinhalt ändert sich nur über Operationen auf ``courses.draft`` (ADR 0003):
Zeile sperren (``SELECT … FOR UPDATE``), Operation ausführen
(``services/course_ops``), gegen ``schema/`` prüfen, speichern.

- Block-Operationen nehmen ``If-Match: "<rev>"`` (Block-Revision),
  ``PATCH`` am Kurs ``If-Match: "<revision>"``. Veraltet → 409 mit aktuellem
  Stand in ``error.current``. Ohne If-Match gewinnt die Änderung; über ein
  API-Token vermerkt das Audit-Log das.
- Kursrollen: viewer liest, editor ändert Inhalt und Versionen, owner
  verwaltet Mitglieder und löscht. Nicht-Mitglieder bekommen 404.

Vertrag: api/openapi.yaml.
"""
from __future__ import annotations

import copy
import uuid
from datetime import timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Header, Query, Request, Response
from fastapi import Path as PathParam
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import CurrentUser, require_scope
from ..exceptions import AppError, NotFound
from ..models import Course, CourseMember, CourseVersion, User
from ..schemas import ListEnvelope, envelope, page_meta
from ..services import audit, course_check, course_ops, course_schema, git_mirror, h5p, h5p_client, media
from ..services import settings as settings_service
from ..services.course_ops import OpError

router = APIRouter(prefix="/api/v1/courses", tags=["courses"])
types_router = APIRouter(prefix="/api/v1/block-types", tags=["courses"])

ROLE_RANK = {"viewer": 0, "editor": 1, "owner": 2}
TYPE_TITLES = {
    "text": "Text",
    "image": "Bild",
    "choice": "Auswahlfrage",
    "gapfill": "Lückentext",
    "h5p": "H5P-Inhalt",
}

IfMatch = Annotated[str | None, Header(alias="If-Match")]


# --- Hilfen -----------------------------------------------------------------

def _app_error(e: OpError) -> AppError:
    err = AppError(e.status, e.code, e.message, e.field)
    if e.current is not None:
        err.detail["current"] = e.current
    return err


def _load(db: Session, course_id: uuid.UUID, user: CurrentUser, need: str = "viewer",
          lock: bool = False) -> tuple[Course, str]:
    """Kurs + eigene Rolle. Nicht-Mitglied → 404, zu kleine Rolle → 403."""
    q = (
        select(Course, CourseMember.role)
        .join(CourseMember, CourseMember.course_id == Course.id)
        .where(Course.id == course_id, Course.deleted_at.is_(None), CourseMember.user_id == user.id)
    )
    if lock:
        q = q.with_for_update(of=Course)
    row = db.execute(q).first()
    if row is None:
        raise NotFound("course", "Diesen Kurs gibt es nicht, oder du hast keinen Zugriff.")
    course, role = row[0], row[1]
    if ROLE_RANK[role] < ROLE_RANK[need]:
        if need == "owner":
            raise AppError(403, "COURSE_OWNER_REQUIRED", "Das darf nur, wer den Kurs besitzt.")
        raise AppError(403, "COURSE_READ_ONLY", "Du kannst diesen Kurs nur ansehen, nicht ändern.")
    return course, role


def _enabled_types(db: Session) -> list[str]:
    types = course_schema.block_types()
    if not h5p.available(db):
        types = [t for t in types if t != "h5p"]
    return types


def _check_block(db: Session, block_type: str, data: dict, course_id=None) -> None:
    if block_type not in _enabled_types(db):
        raise AppError(422, "BLOCK_TYPE_UNKNOWN", f"Den Blocktyp „{block_type}“ gibt es hier nicht.", "type")
    problems = course_schema.validate_block_data(block_type, data)
    if problems:
        raise AppError(422, "BLOCK_INVALID", course_check._schema_message(problems[0].message), problems[0].path)
    wrong = media.wrong_kind(db, block_type, data)
    if wrong:
        raise AppError(422, "MEDIA_WRONG_KIND", wrong[1], wrong[0])
    if block_type == "h5p":
        # Nur Inhalte dieses Kurses und nur freigegebene Typen (ADR 0002).
        if course_id is not None and h5p.course_of(db, data["contentId"]) != course_id:
            raise AppError(422, "H5P_CONTENT_UNKNOWN", "Diesen H5P-Inhalt gibt es in diesem Kurs nicht.", "data/contentId")
        if not h5p.library_allowed(db, data["library"]):
            raise AppError(422, "H5P_LIBRARY_NOT_ALLOWED",
                           f"Der H5P-Typ {h5p.machine_name(data['library'])} ist hier nicht freigegeben.", "data/library")


def _save(db: Session, course: Course, doc: dict, user: CurrentUser) -> None:
    """Revision erhöhen, ganz prüfen, Medien verknüpfen, speichern (ohne Commit)."""
    course_ops.bump(doc)
    problems = course_schema.validate_course(doc)
    if problems:
        raise AppError(422, "COURSE_INVALID", course_check._schema_message(problems[0].message), problems[0].path)
    new_refs = media.refs_in(doc) - media.refs_in(course.draft)
    bad = media.unusable_refs(db, user.id, new_refs)
    if bad:
        raise AppError(422, "MEDIA_NOT_FOUND", "Diese Datei gibt es nicht. Lade sie zuerst hoch.", "data/media")
    course.draft = doc
    course.revision = doc["revision"]
    course.title = doc["title"]
    course.updated_at = func.now()
    media.link(db, course.id, media.refs_in(doc))


def _course_response(response: Response, course: Course, role: str):
    response.headers["ETag"] = f'"{course.revision}"'
    return envelope({"role": role, "course": course.draft})


def _block_response(response: Response, doc: dict, place: course_ops.BlockPlace):
    block = place.block(doc)
    response.headers["ETag"] = f'"{block["rev"]}"'
    return envelope({
        "lessonId": place.lesson(doc)["id"],
        "position": place.block_index,
        "block": block,
        "courseRevision": doc["revision"],
    })


def _note_blind_write(db: Session, request: Request, user: CurrentUser, course: Course,
                      block_id: str, expected: int | None, action: str) -> None:
    """ADR 0003: Über Tokens darf If-Match fehlen; das Audit-Log vermerkt es."""
    if expected is None and user.auth_method == "bearer":
        audit.write(db, action=f"block.{action}_without_if_match", actor_user_id=user.id,
                    target_type="course",
                    payload={"course_id": str(course.id), "block_id": block_id, "token_id": user.token_id},
                    request=request)


# --- Kurse ------------------------------------------------------------------

class CourseCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=1, max_length=200)
    description: str = Field(default="", max_length=2000)
    language: str = Field(default="de", pattern=r"^[a-z]{2}(-[A-Z]{2})?$")


class CoursePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    language: str | None = Field(default=None, pattern=r"^[a-z]{2}(-[A-Z]{2})?$")
    settings: dict | None = None
    theme: dict | None = None


class CourseSummary(BaseModel):
    id: uuid.UUID
    title: str
    role: str
    revision: int
    lessonCount: int
    updatedAt: str
    latestVersion: int | None


@router.get("", response_model=ListEnvelope[list[CourseSummary]])
def list_courses(
    user: Annotated[CurrentUser, Depends(require_scope("courses:read"))],
    db: Annotated[Session, Depends(get_db)],
    search: Annotated[str | None, Query(max_length=100)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """Kurse, in denen ich Mitglied bin."""
    latest = (
        select(CourseVersion.course_id, func.max(CourseVersion.number).label("n"))
        .group_by(CourseVersion.course_id)
        .subquery()
    )
    q = (
        select(Course, CourseMember.role, latest.c.n)
        .join(CourseMember, CourseMember.course_id == Course.id)
        .outerjoin(latest, latest.c.course_id == Course.id)
        .where(CourseMember.user_id == user.id, Course.deleted_at.is_(None))
    )
    if search:
        escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        q = q.where(Course.title.ilike(f"%{escaped}%", escape="\\"))
    total = db.execute(select(func.count()).select_from(q.subquery())).scalar_one()
    rows = db.execute(q.order_by(Course.updated_at.desc()).limit(limit).offset(offset)).all()
    return ListEnvelope(
        data=[
            CourseSummary(
                id=c.id, title=c.title, role=role, revision=c.revision,
                lessonCount=len(c.draft.get("lessons", [])), updatedAt=c.updated_at.isoformat(),
                latestVersion=n,
            )
            for c, role, n in rows
        ],
        meta=page_meta(total=total, limit=limit, offset=offset),
    )


def _create(db: Session, user: CurrentUser, doc: dict, request: Request, action: str, extra: dict) -> Course:
    problems = course_schema.validate_course(doc)
    if problems:
        raise AppError(422, "COURSE_INVALID", course_check._schema_message(problems[0].message), problems[0].path)
    course = Course(id=uuid.UUID(doc["id"]), title=doc["title"], draft=doc, revision=doc["revision"],
                    created_by=user.id)
    db.add(course)
    db.flush()
    db.add(CourseMember(course_id=course.id, user_id=user.id, role="owner", added_by=user.id))
    media.link(db, course.id, media.refs_in(doc))
    audit.write(db, action=action, actor_user_id=user.id, target_type="course",
                payload={"course_id": str(course.id), "via": user.auth_method, **extra}, request=request)
    db.commit()
    return course


@router.post("", status_code=201)
def create_course(
    payload: CourseCreate,
    request: Request,
    response: Response,
    user: Annotated[CurrentUser, Depends(require_scope("courses:write"))],
    db: Annotated[Session, Depends(get_db)],
):
    """Kurs mit einer leeren Lektion anlegen; ich werde Besitzer:in."""
    doc = course_schema.new_course_document(
        uuid.uuid4(), payload.title.strip(), payload.language, payload.description.strip()
    )
    course = _create(db, user, doc, request, "course.created", {})
    return _course_response(response, course, "owner")


# --- Papierkorb (vor ``/{course_id}``, damit „trash“ nicht als ID gelesen wird) ----

def _trash_days(db: Session) -> int:
    return int(settings_service.get_scalar(db, "cleanup_soft_delete_days", 30) or 30)


@router.get("/trash")
def list_trash(
    user: Annotated[CurrentUser, Depends(require_scope("courses:read"))],
    db: Annotated[Session, Depends(get_db)],
):
    """Gelöschte Kurse, die ich besitze, mit dem Tag der endgültigen Löschung."""
    days = timedelta(days=_trash_days(db))
    rows = db.execute(
        select(Course)
        .join(CourseMember, CourseMember.course_id == Course.id)
        .where(CourseMember.user_id == user.id, CourseMember.role == "owner", Course.deleted_at.is_not(None))
        .order_by(Course.deleted_at.desc())
    ).scalars().all()
    return envelope([
        {"id": str(c.id), "title": c.title, "lessonCount": len(c.draft.get("lessons", [])),
         "deletedAt": c.deleted_at.isoformat(), "purgeAt": (c.deleted_at + days).isoformat()}
        for c in rows
    ])


@router.post("/{course_id}/restore")
def restore_course(
    course_id: uuid.UUID,
    request: Request,
    response: Response,
    user: Annotated[CurrentUser, Depends(require_scope("courses:write"))],
    db: Annotated[Session, Depends(get_db)],
):
    """Kurs aus dem Papierkorb zurückholen (nur Besitzer:in). Inhalt, Versionen und Mitglieder bleiben."""
    row = db.execute(
        select(Course, CourseMember.role)
        .join(CourseMember, CourseMember.course_id == Course.id)
        .where(Course.id == course_id, Course.deleted_at.is_not(None), CourseMember.user_id == user.id)
        .with_for_update(of=Course)
    ).first()
    if row is None:
        raise NotFound("course", "Diesen Kurs gibt es im Papierkorb nicht, oder du hast keinen Zugriff.")
    course, role = row[0], row[1]
    if role != "owner":
        raise AppError(403, "COURSE_OWNER_REQUIRED", "Das darf nur, wer den Kurs besitzt.")
    course.deleted_at = None
    audit.write(db, action="course.restored", actor_user_id=user.id, target_type="course",
                payload={"course_id": str(course.id), "via": user.auth_method}, request=request)
    db.commit()
    return _course_response(response, course, role)


@router.get("/{course_id}")
def get_course(
    course_id: uuid.UUID,
    response: Response,
    user: Annotated[CurrentUser, Depends(require_scope("courses:read"))],
    db: Annotated[Session, Depends(get_db)],
):
    """Kurs mit Arbeitsstand."""
    course, role = _load(db, course_id, user)
    return _course_response(response, course, role)


@router.patch("/{course_id}")
def patch_course(
    course_id: uuid.UUID,
    payload: CoursePatch,
    response: Response,
    user: Annotated[CurrentUser, Depends(require_scope("courses:write"))],
    db: Annotated[Session, Depends(get_db)],
    if_match: IfMatch = None,
):
    """Titel, Beschreibung, Sprache, Einstellungen oder Theme."""
    changes = payload.model_dump(exclude_unset=True)
    if not changes or any(v is None for v in changes.values()):
        raise AppError(422, "FIELD_INVALID", "Gib mindestens ein Feld mit Wert an.")
    course, role = _load(db, course_id, user, "editor", lock=True)
    doc = copy.deepcopy(course.draft)
    try:
        course_ops.check_course_revision(doc, course_ops.parse_if_match(if_match))
        if "title" in changes:
            changes["title"] = changes["title"].strip()
        course_ops.patch_course(doc, changes)
    except OpError as e:
        raise _app_error(e) from None
    _save(db, course, doc, user)
    db.commit()
    return _course_response(response, course, role)


@router.delete("/{course_id}", status_code=204)
def delete_course(
    course_id: uuid.UUID,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_scope("courses:write"))],
    db: Annotated[Session, Depends(get_db)],
):
    """In den Papierkorb (Soft-Delete); das Aufräumen löscht nach der TTL."""
    course, _ = _load(db, course_id, user, "owner", lock=True)
    course.deleted_at = func.now()
    audit.write(db, action="course.deleted", actor_user_id=user.id, target_type="course",
                payload={"course_id": str(course.id)}, request=request)
    db.commit()
    return Response(status_code=204)


@router.post("/{course_id}/duplicate", status_code=201)
def duplicate_course(
    course_id: uuid.UUID,
    request: Request,
    response: Response,
    user: Annotated[CurrentUser, Depends(require_scope("courses:write"))],
    db: Annotated[Session, Depends(get_db)],
):
    """Kopie mit neuen IDs; ich werde Besitzer:in. Versionen kommen nicht mit."""
    source, _ = _load(db, course_id, user)
    doc = copy.deepcopy(source.draft)
    doc["id"] = str(uuid.uuid4())
    doc["revision"] = 1
    doc["title"] = f"Kopie von {doc['title']}"[:200]
    course_ops.renew_ids(doc)
    copied: list[tuple[str, str]] = []
    if h5p.content_ids(doc):
        try:
            copied = h5p.copy_contents(user, doc)
        except h5p_client.H5PUnavailable:
            raise AppError(502, "H5P_UNAVAILABLE",
                           "Der H5P-Dienst antwortet gerade nicht; die H5P-Inhalte ließen sich nicht mitkopieren. "
                           "Bitte später erneut versuchen. Es wurde nichts angelegt.") from None
        except h5p_client.H5PError:
            # Der Dienst antwortet, lehnt das Kopieren aber ab: Wiederholen hilft nicht.
            raise AppError(502, "H5P_COPY_FAILED",
                           "Ein H5P-Inhalt dieses Kurses ließ sich nicht kopieren. Es wurde nichts angelegt. "
                           "Bitte wende dich an die Administration.") from None
    course = _create(db, user, doc, request, "course.duplicated", {"source_id": str(source.id)})
    if copied:
        for content_id, library in copied:
            h5p.register(db, content_id, course.id, library, user.id)
        db.commit()
    return _course_response(response, course, "owner")


@router.post("/{course_id}/validate")
def validate_course(
    course_id: uuid.UUID,
    user: Annotated[CurrentUser, Depends(require_scope("courses:read"))],
    db: Annotated[Session, Depends(get_db)],
):
    """Fehler und Hinweise zum Arbeitsstand, mit Lektion und Block."""
    course, _ = _load(db, course_id, user)
    problems = course_check.check(db, course.draft, course.id)
    return envelope({"valid": not any(p["severity"] == "error" for p in problems), "problems": problems})


# --- Lektionen --------------------------------------------------------------

class LessonCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=1, max_length=200)
    gateAfter: bool = False
    position: int | None = Field(default=None, ge=0)


class LessonPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=200)
    gateAfter: bool | None = None


class MoveTo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    position: int = Field(..., ge=0)


def _lesson_op(db, course_id, user, response, op, if_match: str | None = None):
    course, role = _load(db, course_id, user, "editor", lock=True)
    doc = copy.deepcopy(course.draft)
    try:
        # Optional: Revision des Kurses (If-Match). Fehlt sie, gilt wie bisher „letzter gewinnt“.
        course_ops.check_course_revision(doc, course_ops.parse_if_match(if_match))
        op(doc)
    except OpError as e:
        raise _app_error(e) from None
    _save(db, course, doc, user)
    db.commit()
    return _course_response(response, course, role)


@router.post("/{course_id}/lessons", status_code=201)
def create_lesson(
    course_id: uuid.UUID,
    payload: LessonCreate,
    response: Response,
    user: Annotated[CurrentUser, Depends(require_scope("courses:write"))],
    db: Annotated[Session, Depends(get_db)],
):
    return _lesson_op(db, course_id, user, response,
                      lambda doc: course_ops.add_lesson(doc, payload.title.strip(), payload.gateAfter,
                                                        payload.position))


@router.patch("/{course_id}/lessons/{lesson_id}")
def patch_lesson(
    course_id: uuid.UUID,
    lesson_id: uuid.UUID,
    payload: LessonPatch,
    response: Response,
    user: Annotated[CurrentUser, Depends(require_scope("courses:write"))],
    db: Annotated[Session, Depends(get_db)],
    if_match: IfMatch = None,
):
    changes = payload.model_dump(exclude_unset=True, exclude_none=True)
    if not changes:
        raise AppError(422, "FIELD_INVALID", "Gib mindestens ein Feld mit Wert an.")
    if "title" in changes:
        changes["title"] = changes["title"].strip()
    return _lesson_op(db, course_id, user, response,
                      lambda doc: course_ops.update_lesson(doc, str(lesson_id), changes), if_match)


@router.delete("/{course_id}/lessons/{lesson_id}")
def delete_lesson(
    course_id: uuid.UUID,
    lesson_id: uuid.UUID,
    response: Response,
    user: Annotated[CurrentUser, Depends(require_scope("courses:write"))],
    db: Annotated[Session, Depends(get_db)],
    if_match: IfMatch = None,
):
    """Lektion samt Blöcken löschen. ``If-Match`` (Revision des Kurses) ist optional."""
    return _lesson_op(db, course_id, user, response, lambda doc: course_ops.delete_lesson(doc, str(lesson_id)),
                      if_match)


@router.post("/{course_id}/lessons/{lesson_id}/move")
def move_lesson(
    course_id: uuid.UUID,
    lesson_id: uuid.UUID,
    payload: MoveTo,
    response: Response,
    user: Annotated[CurrentUser, Depends(require_scope("courses:write"))],
    db: Annotated[Session, Depends(get_db)],
    if_match: IfMatch = None,
):
    return _lesson_op(db, course_id, user, response,
                      lambda doc: course_ops.move_lesson(doc, str(lesson_id), payload.position), if_match)


# --- Blöcke -----------------------------------------------------------------

class BlockCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: str = Field(..., max_length=32)
    data: dict
    hidden: bool = False
    requiresCompletion: bool = False
    position: int | None = Field(default=None, ge=0)


class BlockPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    data: dict | None = None
    hidden: bool | None = None
    requiresCompletion: bool | None = None


class BlockMove(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lessonId: uuid.UUID
    position: int = Field(..., ge=0)


@router.post("/{course_id}/lessons/{lesson_id}/blocks", status_code=201)
def create_block(
    course_id: uuid.UUID,
    lesson_id: uuid.UUID,
    payload: BlockCreate,
    response: Response,
    user: Annotated[CurrentUser, Depends(require_scope("courses:write"))],
    db: Annotated[Session, Depends(get_db)],
):
    _check_block(db, payload.type, payload.data, course_id)
    course, _ = _load(db, course_id, user, "editor", lock=True)
    doc = copy.deepcopy(course.draft)
    try:
        place = course_ops.add_block(
            doc, str(lesson_id), payload.type, payload.data,
            {"hidden": payload.hidden, "requiresCompletion": payload.requiresCompletion}, payload.position,
        )
    except OpError as e:
        raise _app_error(e) from None
    _save(db, course, doc, user)
    db.commit()
    return _block_response(response, doc, place)


@router.get("/{course_id}/blocks/{block_id}")
def get_block(
    course_id: uuid.UUID,
    block_id: uuid.UUID,
    response: Response,
    user: Annotated[CurrentUser, Depends(require_scope("courses:read"))],
    db: Annotated[Session, Depends(get_db)],
):
    course, _ = _load(db, course_id, user)
    try:
        place = course_ops.find_block(course.draft, str(block_id))
    except OpError as e:
        raise _app_error(e) from None
    return _block_response(response, course.draft, place)


@router.patch("/{course_id}/blocks/{block_id}")
def patch_block(
    course_id: uuid.UUID,
    block_id: uuid.UUID,
    payload: BlockPatch,
    request: Request,
    response: Response,
    user: Annotated[CurrentUser, Depends(require_scope("courses:write"))],
    db: Annotated[Session, Depends(get_db)],
    if_match: IfMatch = None,
):
    """Block ändern; ``data`` ersetzt die Blockdaten vollständig."""
    changes = payload.model_dump(exclude_unset=True, exclude_none=True)
    if not changes:
        raise AppError(422, "FIELD_INVALID", "Gib mindestens ein Feld mit Wert an.")
    course, _ = _load(db, course_id, user, "editor", lock=True)
    doc = copy.deepcopy(course.draft)
    try:
        expected = course_ops.parse_if_match(if_match)
        place = course_ops.find_block(doc, str(block_id))
        course_ops.check_block_rev(doc, place, expected)
        if "data" in changes:
            _check_block(db, place.block(doc)["type"], changes["data"], course.id)
        place = course_ops.update_block(doc, str(block_id), changes, expected)
    except OpError as e:
        raise _app_error(e) from None
    _note_blind_write(db, request, user, course, str(block_id), expected, "changed")
    _save(db, course, doc, user)
    db.commit()
    return _block_response(response, doc, place)


@router.delete("/{course_id}/blocks/{block_id}")
def delete_block(
    course_id: uuid.UUID,
    block_id: uuid.UUID,
    request: Request,
    response: Response,
    user: Annotated[CurrentUser, Depends(require_scope("courses:write"))],
    db: Annotated[Session, Depends(get_db)],
    if_match: IfMatch = None,
):
    course, role = _load(db, course_id, user, "editor", lock=True)
    doc = copy.deepcopy(course.draft)
    try:
        expected = course_ops.parse_if_match(if_match)
        course_ops.delete_block(doc, str(block_id), expected)
    except OpError as e:
        raise _app_error(e) from None
    _note_blind_write(db, request, user, course, str(block_id), expected, "deleted")
    _save(db, course, doc, user)
    db.commit()
    return _course_response(response, course, role)


@router.post("/{course_id}/blocks/{block_id}/move")
def move_block(
    course_id: uuid.UUID,
    block_id: uuid.UUID,
    payload: BlockMove,
    response: Response,
    user: Annotated[CurrentUser, Depends(require_scope("courses:write"))],
    db: Annotated[Session, Depends(get_db)],
):
    """Block verschieben, auch in eine andere Lektion. Die Block-Revision bleibt."""
    return _lesson_op(db, course_id, user, response,
                      lambda doc: course_ops.move_block(doc, str(block_id), str(payload.lessonId),
                                                        payload.position))


@router.post("/{course_id}/blocks/{block_id}/duplicate", status_code=201)
def duplicate_block(
    course_id: uuid.UUID,
    block_id: uuid.UUID,
    response: Response,
    user: Annotated[CurrentUser, Depends(require_scope("courses:write"))],
    db: Annotated[Session, Depends(get_db)],
):
    course, _ = _load(db, course_id, user, "editor", lock=True)
    doc = copy.deepcopy(course.draft)
    try:
        place = course_ops.duplicate_block(doc, str(block_id))
    except OpError as e:
        raise _app_error(e) from None
    _save(db, course, doc, user)
    db.commit()
    return _block_response(response, doc, place)


@types_router.get("")
def list_block_types(
    user: Annotated[CurrentUser, Depends(require_scope("courses:read"))],
    db: Annotated[Session, Depends(get_db)],
):
    """Verfügbare Blocktypen mit JSON Schema; ausgeschaltete fehlen."""
    validators = course_schema.block_validators()
    return envelope([
        {
            "type": t,
            "title": TYPE_TITLES.get(t, t),
            "tracking": validators[t].schema.get("x-tracking", "seen"),
            "schema": validators[t].schema,
        }
        for t in _enabled_types(db)
    ])


# --- Versionen --------------------------------------------------------------

class VersionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str | None = Field(default=None, max_length=500)


def _version_meta(v: CourseVersion, author: User | None) -> dict:
    return {
        "number": v.number,
        "note": v.note,
        "createdBy": f"{author.first_name} {author.last_name}".strip() if author else "",
        "createdAt": v.created_at.isoformat() if v.created_at else None,
        "source": v.source,
        "gitCommit": v.git_commit,
    }


def _add_version(db: Session, course: Course, user: CurrentUser, note: str | None, source: str) -> CourseVersion:
    """Schnappschuss des Arbeitsstands; Aufrufer hält die Zeilensperre."""
    number = (db.execute(
        select(func.max(CourseVersion.number)).where(CourseVersion.course_id == course.id)
    ).scalar() or 0) + 1
    version = CourseVersion(course_id=course.id, number=number, snapshot=copy.deepcopy(course.draft),
                            note=(note or "").strip() or None, source=source, created_by=user.id)
    db.add(version)
    db.flush()
    db.refresh(version)
    return version


@router.get("/{course_id}/versions")
def list_versions(
    course_id: uuid.UUID,
    user: Annotated[CurrentUser, Depends(require_scope("courses:read"))],
    db: Annotated[Session, Depends(get_db)],
):
    """Neueste zuerst, ohne Schnappschuss."""
    course, _ = _load(db, course_id, user)
    rows = db.execute(
        select(CourseVersion, User)
        .outerjoin(User, User.id == CourseVersion.created_by)
        .where(CourseVersion.course_id == course.id)
        .order_by(CourseVersion.number.desc())
    ).all()
    return envelope([_version_meta(v, u) for v, u in rows])


@router.post("/{course_id}/versions", status_code=201)
def create_version(
    course_id: uuid.UUID,
    request: Request,
    background: BackgroundTasks,
    user: Annotated[CurrentUser, Depends(require_scope("courses:write"))],
    db: Annotated[Session, Depends(get_db)],
    payload: VersionCreate | None = None,
):
    """Version speichern; der Git-Commit läuft danach im Hintergrund."""
    course, _ = _load(db, course_id, user, "editor", lock=True)
    version = _add_version(db, course, user, payload.note if payload else None, "manual")
    audit.write(db, action="course.version_created", actor_user_id=user.id, target_type="course",
                payload={"course_id": str(course.id), "number": version.number}, request=request)
    db.commit()
    background.add_task(git_mirror.run_sync)
    return envelope(_version_meta(version, user.user))


@router.get("/{course_id}/versions/{number}")
def get_version(
    course_id: uuid.UUID,
    number: Annotated[int, PathParam(ge=1)],
    user: Annotated[CurrentUser, Depends(require_scope("courses:read"))],
    db: Annotated[Session, Depends(get_db)],
):
    course, _ = _load(db, course_id, user)
    row = db.execute(
        select(CourseVersion, User)
        .outerjoin(User, User.id == CourseVersion.created_by)
        .where(CourseVersion.course_id == course.id, CourseVersion.number == number)
    ).first()
    if row is None:
        raise NotFound("version", "Diese Version gibt es nicht.")
    return envelope({**_version_meta(row[0], row[1]), "snapshot": row[0].snapshot})


@router.post("/{course_id}/versions/{number}/restore")
def restore_version(
    course_id: uuid.UUID,
    number: Annotated[int, PathParam(ge=1)],
    request: Request,
    response: Response,
    background: BackgroundTasks,
    user: Annotated[CurrentUser, Depends(require_scope("courses:write"))],
    db: Annotated[Session, Depends(get_db)],
):
    """Sichert erst den Arbeitsstand als Version, dann Schnappschuss → Arbeitsstand."""
    course, role = _load(db, course_id, user, "editor", lock=True)
    old = db.execute(
        select(CourseVersion).where(CourseVersion.course_id == course.id, CourseVersion.number == number)
    ).scalar_one_or_none()
    if old is None:
        raise NotFound("version", "Diese Version gibt es nicht.")
    backup = _add_version(db, course, user, f"Vor Wiederherstellung von Version {number}", "restore")
    doc = course_ops.restored_document(course.draft, old.snapshot)
    doc["revision"] -= 1  # _save erhöht wieder
    _save(db, course, doc, user)
    audit.write(db, action="course.version_restored", actor_user_id=user.id, target_type="course",
                payload={"course_id": str(course.id), "number": number, "backup": backup.number},
                request=request)
    db.commit()
    background.add_task(git_mirror.run_sync)
    return _course_response(response, course, role)


# --- Mitglieder -------------------------------------------------------------

class MemberAdd(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    role: Literal["owner", "editor", "viewer"]


class MemberRole(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["owner", "editor", "viewer"]


def _member_dict(m: CourseMember, u: User) -> dict:
    return {"userId": u.id, "name": f"{u.first_name} {u.last_name}".strip(), "email": u.email, "role": m.role}


def _owner_count(db: Session, course_id) -> int:
    return db.execute(
        select(func.count()).select_from(CourseMember)
        .where(CourseMember.course_id == course_id, CourseMember.role == "owner")
    ).scalar_one()


def _guard_last_owner(db: Session, course_id, member: CourseMember, new_role: str | None) -> None:
    if member.role == "owner" and new_role != "owner" and _owner_count(db, course_id) <= 1:
        raise AppError(409, "LAST_OWNER",
                       "Ein Kurs braucht mindestens eine Person mit der Rolle Besitzer:in. "
                       "Gib die Rolle erst jemand anderem.")


def _active_user(db: Session, *, user_id: int | None = None, email: str | None = None) -> User:
    q = select(User).where(User.deleted_at.is_(None), User.is_active.is_(True))
    q = q.where(User.id == user_id) if user_id is not None else q.where(func.lower(User.email) == email.lower())
    target = db.execute(q).scalar_one_or_none()
    if target is None:
        raise NotFound("user", "Diese Person gibt es hier nicht. Prüfe die E-Mail-Adresse.")
    return target


@router.get("/{course_id}/members")
def list_members(
    course_id: uuid.UUID,
    user: Annotated[CurrentUser, Depends(require_scope("courses:read"))],
    db: Annotated[Session, Depends(get_db)],
):
    course, _ = _load(db, course_id, user)
    rows = db.execute(
        select(CourseMember, User).join(User, User.id == CourseMember.user_id)
        .where(CourseMember.course_id == course.id)
        .order_by(CourseMember.created_at)
    ).all()
    return envelope([_member_dict(m, u) for m, u in rows])


def _set_member(db: Session, request: Request, course: Course, user: CurrentUser, target: User, role: str):
    member = db.get(CourseMember, (course.id, target.id))
    if member is None:
        member = CourseMember(course_id=course.id, user_id=target.id, role=role, added_by=user.id)
        db.add(member)
        action = "course.member_added"
    else:
        _guard_last_owner(db, course.id, member, role)
        member.role = role
        action = "course.member_changed"
    audit.write(db, action=action, actor_user_id=user.id, target_type="user", target_id=target.id,
                payload={"course_id": str(course.id), "role": role}, request=request)
    db.commit()
    return envelope(_member_dict(member, target))


@router.post("/{course_id}/members", status_code=201)
def add_member(
    course_id: uuid.UUID,
    payload: MemberAdd,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_scope("courses:write"))],
    db: Annotated[Session, Depends(get_db)],
):
    """Person per E-Mail einladen (sie muss ein Konto auf dieser Instanz haben)."""
    course, _ = _load(db, course_id, user, "owner", lock=True)
    target = _active_user(db, email=str(payload.email))
    if db.get(CourseMember, (course.id, target.id)) is not None:
        raise AppError(409, "ALREADY_MEMBER", "Diese Person arbeitet schon an diesem Kurs mit.")
    return _set_member(db, request, course, user, target, payload.role)


@router.put("/{course_id}/members/{user_id}")
def put_member(
    course_id: uuid.UUID,
    user_id: int,
    payload: MemberRole,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_scope("courses:write"))],
    db: Annotated[Session, Depends(get_db)],
):
    """Mitglied hinzufügen oder Rolle ändern (nur owner)."""
    course, _ = _load(db, course_id, user, "owner", lock=True)
    target = _active_user(db, user_id=user_id)
    return _set_member(db, request, course, user, target, payload.role)


@router.delete("/{course_id}/members/{user_id}", status_code=204)
def delete_member(
    course_id: uuid.UUID,
    user_id: int,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_scope("courses:write"))],
    db: Annotated[Session, Depends(get_db)],
):
    """Mitglied entfernen (owner) oder selbst austreten; letzter owner nie."""
    course, _ = _load(db, course_id, user, "viewer" if user_id == user.id else "owner", lock=True)
    member = db.get(CourseMember, (course.id, user_id))
    if member is None:
        raise NotFound("member", "Diese Person arbeitet nicht an diesem Kurs mit.")
    _guard_last_owner(db, course.id, member, None)
    db.delete(member)
    audit.write(db, action="course.member_removed", actor_user_id=user.id, target_type="user", target_id=user_id,
                payload={"course_id": str(course.id)}, request=request)
    db.commit()
    return Response(status_code=204)
