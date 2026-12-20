"""CSRF und Terms-Enforcement-Middleware (übernommen aus HTML-Share).

Scormit hat nur einen Host; den Host-Dispatch von HTML-Share gibt es hier nicht.
Fremdcode (H5P) läuft in der Vorschau im undurchsichtigen Origin (ADR 0005).

**CSRF:**
``starlette-csrf`` schützt POST/PUT/PATCH/DELETE auf Cookie-Sessions.
Bearer-Auth-Routen werden ausgenommen — ein gestohlener
``sk_``-Token-User ist nicht über einen Cookie-CSRF-Vektor erreichbar.

**Terms-Enforcement:**
Blockt schreibende Requests von Cookie-eingeloggten Usern, die den
Nutzungsbedingungen noch nicht (oder nicht aktuell) zugestimmt haben.
Bearer-Tokens sind ausgenommen — Acceptance ist an die Browser-Sitzung
gebunden, nicht an M2M-Tokens.
"""
from __future__ import annotations

import os
import re
import secrets
from datetime import datetime, timezone

from fastapi.responses import JSONResponse
from sqlalchemy import select
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp, Receive, Scope, Send

from .db import SessionLocal
from .models import User, UserSession
from .services import legal as legal_svc
from .services import settings as settings_repo

class DoubleSubmitCSRFMiddleware:
    """Synchronizer-Token-Pattern mit Double-Submit-Cookie.

    Verhalten:
    - Sichere Methoden (GET/HEAD/OPTIONS): lässt durch, generiert das
      CSRF-Cookie, falls noch nicht vorhanden.
    - Unsichere Methoden (POST/PUT/PATCH/DELETE):
        * Bearer-Auth-Request (``Authorization: Bearer …``) → CSRF-frei
          (kein Cookie, keine CSRF-Angriffsoberfläche).
        * Pfad in ``exempt_patterns`` (Regex) → durchlassen.
        * Sonst Cookie ``csrftoken`` und Header ``X-CSRF-Token`` müssen
          existieren UND übereinstimmen.
    """

    SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
    COOKIE_NAME = "csrftoken"
    HEADER_NAME = "x-csrf-token"

    def __init__(
        self,
        app: ASGIApp,
        exempt_patterns: list[str] | None = None,
    ) -> None:
        self.app = app
        self.exempt = [re.compile(p) for p in (exempt_patterns or [])]

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request = Request(scope, receive)
        method = request.method.upper()
        path = request.url.path

        if method in self.SAFE_METHODS:
            if path.startswith("/preview/"):
                # Vorschau läuft ohne Cookies (ADR 0005): auch kein CSRF-Cookie setzen.
                await self.app(scope, receive, send)
                return
            await self._ensure_cookie(scope, receive, send, request)
            return

        if any(p.match(path) for p in self.exempt):
            await self.app(scope, receive, send)
            return

        auth = request.headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            await self.app(scope, receive, send)
            return

        cookie_token = request.cookies.get(self.COOKIE_NAME)
        header_token = request.headers.get(self.HEADER_NAME)
        if not cookie_token or not header_token or not secrets.compare_digest(
            cookie_token, header_token
        ):
            response = JSONResponse(
                {
                    "error": {
                        "code": "CSRF_INVALID",
                        "message": "Sicherheits-Token fehlt oder ist falsch. Bitte Seite neu laden.",
                        "field": None,
                    }
                },
                status_code=403,
            )
            await response(scope, receive, send)
            return

        await self.app(scope, receive, send)

    async def _ensure_cookie(
        self, scope: Scope, receive: Receive, send: Send, request: Request
    ) -> None:
        """Bei GET ohne CSRF-Cookie: Cookie auf der Response setzen."""
        existing = request.cookies.get(self.COOKIE_NAME)
        new_token = existing or secrets.token_urlsafe(32)

        async def _send(message):
            if message["type"] == "http.response.start" and not existing:
                headers = list(message.get("headers", []))
                # Kein HttpOnly: JS (htmx/Alpine) muss das Cookie lesen,
                # um den X-CSRF-Token-Header zu setzen (Double-Submit).
                cookie = f"{self.COOKIE_NAME}={new_token}; Path=/; SameSite=Lax"
                headers.append((b"set-cookie", cookie.encode("latin-1")))
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, _send)


CSRF_EXEMPT_PATTERNS = [
    r"^/healthz$",
    r"^/auth/invite/[^/]+$",         # Token-basierte Auth (kein Cookie)
    r"^/auth/reset/[^/]+$",
    r"^/auth/join/[^/]+$",           # Einladungscode (ADR 0006), kein Cookie
    # MCP-Endpunkt (routers/mcp.py, aus HTML-Share): nimmt nur Bearer-Tokens an und
    # weist Cookie-Sitzungen selbst mit 403 ab — kein CSRF-Vektor. Ohne die
    # Ausnahme bekäme ein Aufruf ganz ohne Token 403 statt 401.
    r"^/api/v1/mcp$",
    # OAuth-Maschinen-Endpunkte (routers/oauth.py, Stufe 7; aus HTML-Share):
    # Aufrufer sind Server von claude.ai/ChatGPT ohne Cookie; sie authentisieren
    # sich mit Code + PKCE-Verifier, Refresh-Token oder Client-Secret. Die
    # Einwilligung (POST /oauth/authorize) bleibt CSRF-geschützt.
    r"^/oauth/token$",
    r"^/oauth/register$",
    r"^/oauth/revoke$",
]


class TermsEnforcementMiddleware(BaseHTTPMiddleware):
    """Blockiert schreibende Cookie-Requests ohne aktuelle Nutzungsbedingungs-
    Zustimmung.

    Verhalten:
    - GET/HEAD/OPTIONS laufen immer durch (Modal selbst muss ladbar bleiben).
    - Bearer-Tokens sind ausgenommen — Acceptance ist Browser-gebunden.
    - Carve-outs: Auth-, Setup-, Self-Service-Terms-, Legal-Admin-,
      Health-, Static-, Branding-, Webhook- und Docs-Pfade.
    - Sonst: User per Session-Cookie auflösen, Acceptance-Check, bei
      fehlender Zustimmung 403 ``TERMS_NOT_ACCEPTED``.

    Eigene DB-Session, weil Middleware vor der Route-DB-Dep läuft. Bei
    Lazy-Seed wird die Session committet.
    """

    SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

    EXEMPT_PATTERNS = [
        re.compile(r"^/healthz$"),
        re.compile(r"^/auth/.*"),                          # Token-Redeem
        re.compile(r"^/setup(?:/.*)?$"),
        re.compile(r"^/api/v1/auth/.*"),
        re.compile(r"^/api/v1/setup/.*"),
        re.compile(r"^/api/v1/me/terms$"),
        re.compile(r"^/api/v1/me/accept-terms$"),
        re.compile(r"^/api/v1/me/reject-terms$"),
        re.compile(r"^/api/v1/admin/legal/.*"),            # Admin editiert eigene ToS
        re.compile(r"^/static/.*"),
        re.compile(r"^/branding/.*"),
        re.compile(r"^/manifest\.webmanifest$"),
        re.compile(r"^/docs.*"),
        re.compile(r"^/redoc.*"),
        re.compile(r"^/openapi\.json$"),
    ]

    async def dispatch(self, request: Request, call_next):
        # Test-Bypass analog zu DISABLE_RATE_LIMIT / DISABLE_SCHEDULER.
        # Bestands-Tests legen User per API an und erwarten direkte
        # Mutationen ohne separate ToS-Acceptance — ohne diesen Schalter
        # wären 87 Bestandstests anzupassen. Produktion setzt die Var
        # nicht.
        if os.environ.get("DISABLE_TERMS_ENFORCEMENT", "").lower() in (
            "1",
            "true",
            "yes",
        ):
            return await call_next(request)

        if request.method.upper() in self.SAFE_METHODS:
            return await call_next(request)

        path = request.url.path
        if any(p.match(path) for p in self.EXEMPT_PATTERNS):
            return await call_next(request)

        auth = request.headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            return await call_next(request)

        session_token = request.cookies.get("session")
        if not session_token:
            return await call_next(request)

        with SessionLocal() as db:
            # Vor Setup-Abschluss greifen die Bedingungen noch nicht — der
            # Wizard schließt den Admin gerade erst an.
            if not settings_repo.is_setup_complete(db):
                return await call_next(request)
            sess = db.execute(
                select(UserSession).where(UserSession.token == session_token)
            ).scalar_one_or_none()
            now = datetime.now(timezone.utc)
            if sess is None or sess.expires_at <= now:
                return await call_next(request)
            user = db.get(User, sess.user_id)
            if user is None or not user.is_active or user.deleted_at is not None:
                return await call_next(request)
            state = legal_svc.get_current_terms(db)
            db.commit()  # Lazy-Seed-Persistenz
            if legal_svc.needs_acceptance(user, state):
                return JSONResponse(
                    {
                        "error": {
                            "code": "TERMS_NOT_ACCEPTED",
                            "message": (
                                "Bitte stimme zuerst den aktuellen "
                                "Nutzungsbedingungen zu, bevor du Änderungen "
                                "vornimmst."
                            ),
                            "field": None,
                        }
                    },
                    status_code=403,
                )

        return await call_next(request)


HSTS_VALUE = "max-age=31536000"


def _cookie_has_secure(value: bytes) -> bool:
    return any(part.strip().lower() == b"secure" for part in value.split(b";")[1:])


class SecurityHeadersMiddleware:
    """Sicherheitsköpfe aus der App, als zweite Schicht hinter dem Proxy.

    - Für alle Antworten: ``nosniff``, Referrer-Policy, Permissions-Policy und,
      außer der Vorschau, ``X-Frame-Options: SAMEORIGIN``.
    - Für HTML-Seiten der App eine CSP, sofern die Antwort keine eigene trägt
      (Vorschau, Medien und Pakete setzen ihre strengere selbst). Die H5P-Hülle
      (``/h5p/…``) braucht H5Ps eigene Skripte und bleibt ausgenommen.
    - Nur wenn die Anfrage über https kam (``--proxy-headers`` und
      ``TRUSTED_PROXIES``): HSTS, und jedes ``Set-Cookie`` bekommt ``Secure``.
      Über http (Einrichtung per IP, Tests) bleibt alles wie zuvor.
    - ``form-action`` fehlt bewusst: Die OAuth-Zustimmung leitet nach dem Absenden
      zu claude.ai weiter, und Chrome prüft form-action auch für Weiterleitungen.
    """

    CSP = (
        "default-src 'self'; script-src 'self' 'unsafe-inline' 'unsafe-eval'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob:; media-src 'self' blob:; font-src 'self' data:; connect-src 'self'; frame-src 'self'; "
        "frame-ancestors 'self'; object-src 'none'; base-uri 'self'"
    )

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = scope.get("path", "")
        https = scope.get("scheme") == "https"

        async def _send(message):
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                present = {k.lower() for k, _ in headers}

                def add(name: bytes, value: str) -> None:
                    if name not in present:
                        headers.append((name, value.encode("latin-1")))

                add(b"x-content-type-options", "nosniff")
                add(b"referrer-policy", "strict-origin-when-cross-origin")
                add(b"permissions-policy", "camera=(self), microphone=(), geolocation=(), payment=()")
                if not path.startswith("/preview/"):
                    add(b"x-frame-options", "SAMEORIGIN")
                ctype = next((v for k, v in headers if k.lower() == b"content-type"), b"")
                if ctype.startswith(b"text/html") and not path.startswith(("/h5p/", "/preview/")):
                    add(b"content-security-policy", self.CSP)
                if https:
                    add(b"strict-transport-security", HSTS_VALUE)
                    headers = [
                        (k, v + b"; Secure")
                        if k.lower() == b"set-cookie" and not _cookie_has_secure(v)
                        else (k, v)
                        for k, v in headers
                    ]
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, _send)
