"""Proxy ``/h5p/*`` → H5P-Dienst im internen Netz (ADR 0001, ADR 0002, Stufe 5).

Der H5P-Dienst hat keinen Port nach außen. Der Browser spricht ihn über die
App an; die App prüft Sitzung und Kursrecht und setzt Kennwort, Nutzer und
Rolle. Nur Browser-Sitzungen (keine API-Tokens): Der H5P-Editor ist eine
Oberfläche; Skripte und MCP nutzen ``/api/v1/courses/{id}/h5p/…``.

Regeln:

- Inhalte (``params``, ``content``, ``play``, ``download``) nur für Mitglieder
  des Kurses, zu dem der Inhalt gehört.
- Editor-Hülle ``shell/editor`` und ``shell/save`` nur mit ``?course=<id>`` und
  der Rolle editor oder owner. Gespeicherte Inhalte werden dem Kurs zugeordnet.
- Liste der Inhaltstypen nur mit freigegebenen Typen (``h5p_allowed_types``);
  installieren nur der Superadmin und nur freigegebene Typen.
- Interne Wege des Dienstes (``/internal/…``) sind hierüber nicht erreichbar.
- Erlaubt ist nur, was ``_route`` kennt (Allowlist, exakt kleingeschrieben, ohne
  leere, ``.``- oder ``..``-Abschnitte). Alles andere endet hier mit 404 und
  erreicht den Dienst nicht: Express ordnet Wege sonst ohne Rücksicht auf
  Groß-/Kleinschreibung und Schrägstrich am Ende zu, und der Dienst prüft
  Kursrechte nicht selbst.
"""
from __future__ import annotations

import json
import re
import uuid
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..deps import CurrentUser, require_browser_session
from ..exceptions import AppError, NotFound
from ..models import CourseMember
from ..services import audit
from ..services import h5p as h5p_service

router = APIRouter(include_in_schema=False)

# Kopfzeilen, die nicht weitergereicht werden (Hop-by-Hop bzw. eigene Auth).
_HOP = {
    "connection", "keep-alive", "transfer-encoding", "content-encoding", "content-length",
    "host", "cookie", "authorization", "x-h5p-service-token", "x-user-id", "x-user-name", "x-user-role",
}
_TIMEOUT = httpx.Timeout(60.0, connect=5.0)
# Wege des H5P-Dienstes, die der Browser braucht (h5p-express-Router und server.js).
# Nicht dabei: ``contentUserData`` und ``finishedData`` (Lernstände; der Dienst lehnt
# sie ohnehin ab, Scormit speichert keine Schülerdaten).
_EXACT = {"ajax", "shell/editor", "shell/save"}
_CONTENT_EXACT = {"params", "download", "play"}  # <präfix>/<contentId>
_CONTENT_FILES = "content"  # content/<contentId>/<datei…>
_FILES = {"core", "editor", "libraries", "temp-files"}  # <präfix>/<datei…>
_CONTENT_ID = re.compile(r"[0-9]+")
# Zeichen, die beim Weiterreichen eine andere Adresse ergeben könnten (Query,
# Fragment, erneute Prozent-Kodierung, Backslash, Steuerzeichen).
_UNSAFE = re.compile(r"[?#%\\\x00-\x1f\x7f]")
_client: httpx.AsyncClient | None = None


def _get_client() -> httpx.AsyncClient:
    global _client
    if _client is None:
        _client = httpx.AsyncClient(base_url=get_settings().h5p_service_url, timeout=_TIMEOUT)
    return _client


def h5p_available(db: Session) -> bool:
    """H5P ist nutzbar: Kennwort in der .env und Schalter ``h5p_enabled`` an."""
    return h5p_service.available(db)


def _forbidden() -> AppError:
    return NotFound("h5p", "Diesen H5P-Inhalt gibt es nicht, oder du hast keinen Zugriff.")


def _course_role(db: Session, request: Request, user: CurrentUser) -> uuid.UUID:
    """``?course=<id>`` mit Rolle editor/owner (Editor-Hülle)."""
    try:
        course_id = uuid.UUID(request.query_params.get("course", ""))
    except ValueError:
        raise AppError(422, "COURSE_REQUIRED", "Der H5P-Editor braucht einen Kurs.") from None
    member = db.get(CourseMember, (course_id, user.id))
    if member is None:
        raise _forbidden()
    if member.role == "viewer":
        raise AppError(403, "COURSE_READ_ONLY", "Du kannst diesen Kurs nur ansehen, nicht ändern.")
    return course_id


def _unknown() -> AppError:
    return NotFound("h5p", "Diesen H5P-Weg gibt es nicht.")


def _route(path: str) -> tuple[str, str | None]:
    """Ordnet den (von Starlette bereits einmal dekodierten) Pfad hinter ``/h5p/``
    einem erlaubten Weg zu: ``(Art, contentId)``; alles andere ist 404.

    Der Pfad wird nicht umgeschrieben: Was hier durchkommt, geht unverändert an
    den Dienst. Prüfung und Weiterleitung sehen also denselben Text.
    """
    if _UNSAFE.search(path):
        raise _unknown()
    parts = path.split("/")
    if any(p in ("", ".", "..") for p in parts):
        raise _unknown()
    if path in _EXACT:
        return path, None
    head = parts[0]
    if head in _CONTENT_EXACT or head == _CONTENT_FILES:
        exact = head in _CONTENT_EXACT
        if (len(parts) != 2 if exact else len(parts) < 3) or not _CONTENT_ID.fullmatch(parts[1]):
            raise _unknown()
        return head, parts[1]
    if head in _FILES and len(parts) >= 2:
        return head, None
    raise _unknown()


def _check(path: str, request: Request, user: CurrentUser, db: Session) -> uuid.UUID | None:
    """Rechte je Pfad; gibt bei der Editor-Hülle den Kurs zurück."""
    kind, content_id = _route(path)
    if kind.startswith("shell/"):
        course_id = _course_role(db, request, user)
        edited = request.query_params.get("contentId")
        if edited and h5p_service.course_of(db, edited) != course_id:
            raise _forbidden()
        return course_id
    if content_id is not None and h5p_service.member_role(db, content_id, user.id) is None:
        raise _forbidden()
    if kind == "ajax":
        action = request.query_params.get("action", "")
        if action in ("library-install", "library-upload"):
            if user.user.role != "superadmin":
                raise AppError(403, "H5P_INSTALL_FORBIDDEN", "Nur der Superadmin installiert H5P-Inhaltstypen.")
            name = request.query_params.get("id", "")
            if action == "library-install" and name not in h5p_service.allowed_types(db):
                raise AppError(403, "H5P_LIBRARY_NOT_ALLOWED", f"{name} ist nicht freigegeben.")
    return None


def _filter_content_types(body: bytes, allowed: set[str]) -> bytes:
    """Nur freigegebene Typen in der Auswahl des H5P-Editors (V6)."""
    try:
        data = json.loads(body)
    except ValueError:
        return body
    holder = data.get("data", data) if isinstance(data, dict) else data
    if isinstance(holder, dict) and isinstance(holder.get("libraries"), list):
        holder["libraries"] = [lib for lib in holder["libraries"] if lib.get("machineName") in allowed]
    return json.dumps(data).encode()


@router.api_route("/h5p/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
async def h5p_proxy(
    path: str,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_browser_session)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    if not h5p_available(db):
        raise AppError(404, "H5P_DISABLED", "H5P ist auf dieser Instanz ausgeschaltet.")
    course_id = _check(path, request, user, db)
    headers = {k: v for k, v in request.headers.items() if k.lower() not in _HOP}
    headers.update(
        {
            "x-h5p-service-token": get_settings().h5p_service_token,
            "x-user-id": str(user.id),
            "x-user-name": user.user.display_name,
            "x-user-role": user.user.role,
        }
    )
    try:
        upstream = await _get_client().request(
            request.method,
            "/h5p/" + path,
            params=request.query_params,
            headers=headers,
            content=await request.body(),
        )
    except httpx.HTTPError as exc:
        raise AppError(
            502, "H5P_UNAVAILABLE", "Der H5P-Dienst antwortet gerade nicht. Bitte später erneut versuchen."
        ) from exc
    body = upstream.content
    if path == "ajax" and request.query_params.get("action") == "content-type-cache" and upstream.status_code == 200:
        body = _filter_content_types(body, h5p_service.allowed_types(db))
    if path == "shell/save" and upstream.status_code == 200 and course_id is not None:
        saved = json.loads(body)
        library = saved.get("library", "")
        if not h5p_service.library_allowed(db, library):
            raise AppError(422, "H5P_LIBRARY_NOT_ALLOWED",
                           f"Der H5P-Typ {h5p_service.machine_name(library)} ist hier nicht freigegeben.")
        h5p_service.register(db, saved["contentId"], course_id, library, user.id)
        audit.write(db, action="h5p.content_saved", actor_user_id=user.id, target_type="course",
                    payload={"course_id": str(course_id), "content_id": saved["contentId"], "library": library},
                    request=request)
        db.commit()
    out_headers = {k: v for k, v in upstream.headers.items() if k.lower() not in _HOP}
    return Response(body, status_code=upstream.status_code, headers=out_headers)
