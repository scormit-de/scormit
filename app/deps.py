"""FastAPI-Dependencies: Auth (Cookie + Bearer), Scope, Admin, DB-Session.

Auth-Priorität pro Request:
1. ``Authorization: Bearer sk_…`` — für M2M-Clients
2. Cookie ``session=<token>`` — für Browser-Sessions

Beide ergeben einen ``CurrentUser``. Cookie-Sessions haben implizit alle
Scopes der User-Rolle (``token_scopes=None``); Bearer-Tokens tragen ihre
``scopes`` aus ``api_tokens.scopes`` — die effektiven Rechte ergeben sich
aus ``token_scopes ∩ ROLE_SCOPES[user.role]`` („Bounded by Role").
Wildcard ``["*"]`` in einem Token zählt als Pass-Through, wird aber
ebenfalls durch die Role-Matrix gefiltert.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import Cookie, Depends, Header, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import get_db
from .exceptions import AppError, Forbidden, Unauthorized
from .models import User, UserSession
from .services import api_tokens as api_token_service
from .services import audit as audit_service
from .services import mfa as mfa_service
from .services import role_scopes as role_scopes_service
from .services import sessions as session_service


@dataclass
class CurrentUser:
    """Authentifizierter Caller pro Request."""

    user: User
    auth_method: str                               # 'session' oder 'bearer'
    token_scopes: list[str] | None = None          # Nur für 'bearer' gesetzt
    token_id: int | None = None                    # Für Audit-Events
    session_token: str | None = None               # Nur für 'session' (2FA-Bestätigung)

    @property
    def id(self) -> int:
        return self.user.id

    @property
    def is_admin(self) -> bool:
        """Admin oder Superadmin (Nutzerverwaltung, Audit)."""
        return self.user.role in ("admin", "superadmin")

    @property
    def is_superadmin(self) -> bool:
        """Systemrechte: Einstellungen, IServ, H5P-Bibliotheken, Partner, MCP (F3)."""
        return self.user.role == "superadmin"


def _resource_matches(resource: str, request_path: str) -> bool:
    """Gehört der Request-Pfad zur gebundenen Ressource (RFC 8707)?

    Der Host ist durch ``share_host`` festgelegt; verglichen wird der Pfad
    der Ressourcen-URL, z. B. ``/api/v1/mcp`` (aus HTML-Share,
    ``services/api_tokens.resource_matches``).
    """
    path = urlsplit(resource).path.rstrip("/") or "/"
    return (request_path.rstrip("/") or "/") == path


def _from_bearer(
    db: Session, header_value: str | None, request: Request | None
) -> CurrentUser | None:
    """Löse ein Bearer-Token zu CurrentUser auf, oder ``None``.

    Bei abgelaufenem Token wird ``token.expired`` als Audit-Event geschrieben.
    Bei widerrufenem Token kein eigenes Audit-Event — Revoke
    wurde schon zum Zeitpunkt des Setzens geloggt.
    """
    if not header_value or not header_value.lower().startswith("bearer "):
        return None
    # Instanzweit abgeschaltet: jedes Bearer-Token abweisen, ohne es
    # nachzuschlagen. Die Tokens bleiben in der DB und gelten wieder, sobald
    # der Admin den Schalter einschaltet.
    api_token_service.ensure_enabled(db)
    token = header_value.split(" ", 1)[1].strip()
    api_token, reason = api_token_service.lookup_with_diagnostics(db, token)
    if api_token is not None and api_token.resource is not None:
        # OAuth-Zugriffstoken (Stufe 7, aus HTML-Share): nur für die Ressource,
        # für die es ausgestellt wurde (RFC 8707). Auf der übrigen REST-API
        # zählt es als ungültig — ohne Audit und ohne use_count. Kurzlebige
        # Zugriffstokens laufen stündlich ab; das ist kein Audit-Ereignis.
        if request is None or not _resource_matches(api_token.resource, request.url.path):
            return None
        if reason != "ok":
            return None
    if reason == "expired" and api_token is not None:
        audit_service.write(
            db,
            action="token.expired",
            actor_user_id=api_token.user_id,
            target_type="api_token",
            target_id=api_token.id,
            payload={
                "token_id": api_token.id,
                "expired_at": api_token.expires_at.isoformat()
                if api_token.expires_at
                else None,
            },
            request=request,
        )
        db.commit()
        return None
    if reason != "ok" or api_token is None:
        return None
    user = db.get(User, api_token.user_id)
    if user is None or not user.is_active or user.deleted_at is not None:
        return None
    api_token_service.increment_use(db, api_token)
    # Eigenes Commit: bei reinen Lese-Endpoints (GET /courses etc.) würde
    # der use_count-Update sonst beim Session-Close verloren gehen, weil
    # get_db nicht autocommittet.
    db.commit()
    return CurrentUser(
        user=user,
        auth_method="bearer",
        token_scopes=list(api_token.scopes or []),
        token_id=api_token.id,
    )


def _from_session(db: Session, session_token: str | None) -> CurrentUser | None:
    """Löse einen Session-Cookie zu CurrentUser auf, oder ``None``."""
    if not session_token:
        return None
    now = datetime.now(timezone.utc)
    sess = db.execute(
        select(UserSession).where(UserSession.token == session_token)
    ).scalar_one_or_none()
    if sess is None or sess.expires_at <= now:
        return None
    user = db.get(User, sess.user_id)
    if user is None or not user.is_active or user.deleted_at is not None:
        return None
    if session_service.maybe_extend(sess, user, now):
        db.commit()
    return CurrentUser(
        user=user, auth_method="session", token_scopes=None, session_token=session_token
    )


def get_optional_user(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    authorization: Annotated[str | None, Header()] = None,
    session: Annotated[str | None, Cookie()] = None,
) -> CurrentUser | None:
    """User wenn vorhanden, sonst ``None`` (z. B. für die Startseite)."""
    return _from_bearer(db, authorization, request) or _from_session(db, session)


def get_current_user(
    user: Annotated[CurrentUser | None, Depends(get_optional_user)],
) -> CurrentUser:
    """Pflicht-Auth — wirft 401, wenn nichts greift."""
    if user is None:
        raise Unauthorized()
    return user


def require_admin_role(
    user: Annotated[CurrentUser, Depends(get_current_user)],
) -> CurrentUser:
    """Admin-Rolle per Cookie-Sitzung, **ohne** Zwei-Faktor-Prüfung.

    Nur für die Bestätigungsseite ``/admin/bestaetigen`` — sie muss
    erreichbar sein, solange die Bestätigung fehlt. Alles andere im
    Admin-Bereich nimmt ``require_admin``.
    """
    if user.auth_method != "session":
        raise Forbidden("Admin-Aktionen erfordern Cookie-Authentifizierung.")
    if not user.is_admin:
        raise Forbidden("Diese Aktion ist Administrator:innen vorbehalten.")
    return user


def require_admin(
    user: Annotated[CurrentUser, Depends(require_admin_role)],
    db: Annotated[Session, Depends(get_db)],
) -> CurrentUser:
    """Wirft 403, wenn der User keine Admin-Rolle hat ODER per Bearer kommt.

    Default-Deny: Admin-Aktionen (Userverwaltung, App-Einstellungen,
    Audit-Log) sind sicherheitskritisch und werden NICHT über Bearer-Tokens
    autorisiert — wer das automatisieren will, nutzt spezifische Scopes
    (``users:admin`` / ``settings:admin`` / ``audit:read``) auf den jeweiligen
    Resource-Endpoints und nicht das pauschale Admin-Privileg.

    Zwei-Faktor-Anmeldung (Plan 2026-11-06-admin-2fa, Step-up): Gilt für das
    Konto 2FA, muss die Sitzung bestätigt sein (403 ``MFA_REQUIRED``) bzw.
    2FA erst eingerichtet werden (403 ``MFA_ENROLMENT_REQUIRED``). Bei der
    Richtlinie ``off`` ändert sich nichts.
    """
    mfa_service.enforce(db, user.user, user.session_token)
    return user


def require_superadmin(
    user: Annotated[CurrentUser, Depends(require_admin)],
) -> CurrentUser:
    """Wie ``require_admin``, aber nur für den Superadmin (Systemeinstellungen, F3)."""
    if not user.is_superadmin:
        raise Forbidden("Diese Aktion ist dem Superadmin vorbehalten.")
    return user


def require_browser_session(
    user: Annotated[CurrentUser, Depends(get_current_user)],
) -> CurrentUser:
    """HTML-Routen akzeptieren KEINE Bearer-Tokens.

    Verhindert, dass jemand versehentlich per API-Token im Browser eingeloggt
    wird — und schließt die Tür für CSRF-Angriffe über gestohlene Tokens.
    """
    if user.auth_method != "session":
        raise Forbidden("HTML-Routen erfordern Cookie-Authentifizierung.")
    return user


def cookie_only(
    user: Annotated[CurrentUser, Depends(get_current_user)],
) -> CurrentUser:
    """Marker für Endpoints, die explizit kein Bearer-Token annehmen.

    Identisch zu ``require_browser_session``, aber semantischer Name aus
    Für Endpoints, die keinen ``require_scope`` haben und
    deshalb nicht aus Versehen von Tokens erreicht werden dürfen.
    """
    if user.auth_method != "session":
        raise Forbidden("Diese Aktion ist nur per Browser-Login möglich.")
    return user


def session_or_scope(required: str):
    """Browser-Sitzung wie bisher ohne Scope; Bearer-Token nur mit ``required``.

    Für Endpunkte, die für die angemeldete Person nie an der Rechte-Matrix
    hingen (Konto-Sicherung) und für Tokens nachträglich geöffnet wurden
    (ADR 0007). So ändert sich für die Oberfläche nichts.
    """

    def _dep(
        request: Request,
        user: Annotated[CurrentUser, Depends(get_current_user)],
        db: Annotated[Session, Depends(get_db)],
    ) -> CurrentUser:
        if user.auth_method != "session":
            ensure_scope(db, user, required, request)
        return user

    return _dep


def _effective_scopes(db: Session, user: CurrentUser) -> set[str]:
    """Effektive Scopes pro Request.

    - Cookie-Session: alle Scopes, die der Rolle laut Matrix zustehen
    - Bearer mit konkreten Scopes: ``token.scopes ∩ ROLE_SCOPES[role]``
    - Bearer mit Wildcard ``[*]``: alle Scopes der Rolle (Legacy-Migrations-
      Tokens)
    """
    role_grants = role_scopes_service.load_for_role(db, user.user.role)
    if user.auth_method == "session":
        return role_grants
    token_scopes = set(user.token_scopes or [])
    if "*" in token_scopes:
        return role_grants
    return token_scopes & role_grants


def ensure_scope(
    db: Session, user: CurrentUser, required: str, request: Request | None
) -> None:
    """403 ``SCOPE_DENIED``, wenn der Caller den Scope nicht hat.

    Bei Bearer-Ablehnung wird ``token.scope.denied`` ins Audit-Log
    geschrieben und sofort committet — der Eintrag bleibt auch dann, wenn
    der Caller seine Transaktion danach zurückrollt (MCP-Endpunkt).
    """
    effective = _effective_scopes(db, user)
    if required in effective:
        return
    if user.auth_method == "bearer":
        audit_service.write(
            db,
            action="token.scope.denied",
            actor_user_id=user.user.id,
            target_type="api_token",
            target_id=user.token_id,
            payload={
                "token_id": user.token_id,
                "required": required,
                "had": sorted(effective),
            },
            request=request,
        )
        db.commit()
    raise AppError(
        403,
        "SCOPE_DENIED",
        f"Scope '{required}' erforderlich für diese Aktion.",
    )


def require_scope(required: str):
    """Dependency-Factory: stellt sicher, dass der Caller den Scope hat.

    Cookie-Sessions bekommen die Scopes der Rolle direkt;
    Bearer-Tokens werden durch ``Bounded by Role`` gefiltert. Bei
    Bearer-Ablehnung wird ``token.scope.denied`` ins Audit-Log geschrieben.
    """

    def _dep(
        request: Request,
        user: Annotated[CurrentUser, Depends(get_current_user)],
        db: Annotated[Session, Depends(get_db)],
    ) -> CurrentUser:
        ensure_scope(db, user, required, request)
        return user

    return _dep
