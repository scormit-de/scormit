"""FastAPI-Bootstrap.

Reihenfolge:
1. Logging + App-Konstruktion
2. Static-Files (/static) + Templates
3. Globale Exception-Handler
4. Middleware: CSRF + Nutzungsbedingungen
5. Router-Einbindung
"""
from __future__ import annotations

import logging
import mimetypes
import os
from contextlib import asynccontextmanager
from urllib.parse import urlencode

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from slowapi.errors import RateLimitExceeded
from starlette.types import Scope


class CacheAwareStaticFiles(StaticFiles):
    """StaticFiles mit Cache-Control-Header.

    - Vendor-Bundle (`/static/vendor/*`) und Icons: 1 Stunde Browser-Cache.
    - Eigene CSS/JS (`/static/css/*`, `/static/js/*`): no-cache → muss vor
      jedem Render mit dem Server revalidieren. Das verhindert die
      wiederkehrenden Stale-JS-Bugs nach Container-Update.
    """

    async def get_response(self, path: str, scope: Scope):
        response = await super().get_response(path, scope)
        if path.startswith(("css/", "js/")):
            response.headers["Cache-Control"] = "no-cache, must-revalidate"
        else:
            response.headers["Cache-Control"] = "public, max-age=3600"
        return response

# StaticFiles muss .webmanifest / .woff2 korrekt typisieren.
mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("font/woff2", ".woff2")

from .config import get_settings
from .middleware import (
    CSRF_EXEMPT_PATTERNS,
    DoubleSubmitCSRFMiddleware,
    SecurityHeadersMiddleware,
    TermsEnforcementMiddleware,
)
from .rate_limit import limiter
from .routers import (
    admin as admin_router,
    backups as backups_router,
    api_tokens as api_tokens_router,
    auth as auth_router,
    auth_iserv as auth_iserv_router,
    courses as courses_router,
    h5p as h5p_router,
    h5p_proxy as h5p_proxy_router,
    help as help_router,
    htmlshare as htmlshare_router,
    mcp as mcp_router,
    exports as exports_router,
    media as media_router,
    me as me_router,
    mfa as mfa_router,
    oauth as oauth_router,
    role_scopes as role_scopes_router,
    setup as setup_router,
    signup as signup_router,
    updates as updates_router,
    web as web_router,
)

settings = get_settings()
logging.basicConfig(level=settings.log_level)


# --- Scheduler -----------------------------------------------------------

# Morgenjobs (03:15, 06:30, 06:35) in deutscher Zeit, nicht in Container-UTC.
from .services.localtime import TZ as _LOCAL_TZ  # noqa: E402

scheduler = AsyncIOScheduler(timezone=_LOCAL_TZ)


def _scheduler_enabled() -> bool:
    """Disable APScheduler in pytest, sonst könnte der Job die Test-DB anfassen."""
    return os.environ.get("DISABLE_SCHEDULER", "").lower() not in ("1", "true", "yes")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Startet/stoppt APScheduler und initialisiert die Role-Scope-Matrix."""
    log = logging.getLogger(__name__)

    # Role-Scope-Matrix beim Start synchronisieren.
    # Erstlauf: seed_initial füllt admin/teacher mit Defaults.
    # Folgelauf: sync_code_to_db ergänzt neue Code-Scopes für admin und
    # listet verwaiste DB-Scopes für die UI auf.
    from .db import SessionLocal
    from .services import role_scopes as role_scopes_service

    with SessionLocal() as db:
        role_scopes_service.seed_initial(db)
        report = role_scopes_service.sync_code_to_db(db)
        db.commit()
    if report.added_for_admin:
        log.info(
            "Role-Scope-Sync: %d neue Code-Scopes für admin eingetragen: %s",
            len(report.added_for_admin), report.added_for_admin,
        )
    if report.orphans:
        log.warning(
            "Role-Scope-Sync: %d verwaiste DB-Scopes (kein Code-Pendant): %s",
            len(report.orphans), report.orphans,
        )

    if _scheduler_enabled():
        from .services.cleanup import run_cleanup

        # Cleanup-Job: jeden Tag um 03:15 lokale Zeit
        scheduler.add_job(
            run_cleanup,
            trigger=CronTrigger(hour=3, minute=15),
            id="cleanup_soft_deleted",
            replace_existing=True,
            misfire_grace_time=3600,
        )
        # Git-Spiegel: Versionen nachholen, deren Commit fehlgeschlagen ist (ADR 0003).
        from apscheduler.triggers.interval import IntervalTrigger

        from .services.git_mirror import run_sync

        scheduler.add_job(
            run_sync,
            trigger=IntervalTrigger(minutes=10),
            id="git_mirror_sync",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        # Video/Audio umwandeln (Stufe 9a): ein Auftrag nach dem anderen.
        from .services.av import run_jobs

        scheduler.add_job(
            run_jobs,
            trigger=IntervalTrigger(seconds=10),
            id="media_convert",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        # Konto-Sicherung (Stufe 9c): bauen alle 15 s, Erinnerungen stündlich.
        from .services import backups as backups_service

        scheduler.add_job(
            backups_service.run_jobs,
            trigger=IntervalTrigger(seconds=15),
            id="backups_build",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        scheduler.add_job(
            backups_service.run_schedule,
            trigger=IntervalTrigger(hours=1),
            id="backups_schedule",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        scheduler.start()
        log.info("APScheduler gestartet (Cleanup, Git-Spiegel, Umwandeln, Sicherungen)")
    try:
        yield
    finally:
        if _scheduler_enabled() and scheduler.running:
            scheduler.shutdown(wait=False)


app = FastAPI(
    title=settings.app_name,
    version=__import__("app.version", fromlist=["APP_VERSION"]).APP_VERSION,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    lifespan=lifespan,
)

# Static-Files (Vendor-Bundle + eigene CSS/JS) unter /static.
# Eigene CSS/JS bekommen no-cache, Vendor und Icons 1h public.
app.mount("/static", CacheAwareStaticFiles(directory="app/static"), name="static")


# --- globale Fehler-Handler -----------------------------------

def _error_body(code: str, message: str, field: str | None = None) -> dict:
    return {"error": {"code": code, "message": message, "field": field}}


# Zwei-Faktor-Anmeldung (services/mfa.py): HTML-Seiten unter /admin/*
# leiten statt einer JSON-Fehlermeldung auf Bestätigung bzw. Einrichtung um.
_MFA_PAGE_REDIRECT_CODES = {"MFA_REQUIRED", "MFA_ENROLMENT_REQUIRED"}


def _mfa_page_redirect(request: Request, code: str) -> RedirectResponse | None:
    if code not in _MFA_PAGE_REDIRECT_CODES:
        return None
    if request.method.upper() not in ("GET", "HEAD"):
        return None
    path = request.url.path
    if not (path == "/admin" or path.startswith("/admin/")):
        return None
    if code == "MFA_ENROLMENT_REQUIRED":
        return RedirectResponse("/profil#zwei-faktor", status_code=303)
    target = path + (f"?{request.url.query}" if request.url.query else "")
    return RedirectResponse(
        "/admin/bestaetigen?" + urlencode({"weiter": target}), status_code=303
    )


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    """``AppError`` (detail=dict) und klassische ``HTTPException`` ins einheitliche Antwortformat."""
    if isinstance(exc.detail, dict) and "code" in exc.detail:
        redirect = _mfa_page_redirect(request, str(exc.detail["code"]))
        if redirect is not None:
            return redirect
        return JSONResponse({"error": exc.detail}, status_code=exc.status_code)
    return JSONResponse(
        _error_body("HTTP_ERROR", str(exc.detail)),
        status_code=exc.status_code,
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    _: Request, exc: RequestValidationError
) -> JSONResponse:
    """Pydantic-Validation → ``FIELD_INVALID`` mit erstem fehlerhaften Feld."""
    errors = exc.errors()
    field = ".".join(str(p) for p in errors[0]["loc"][1:]) if errors else None
    message = errors[0]["msg"] if errors else "Eingabe ungültig."
    return JSONResponse(_error_body("FIELD_INVALID", message, field), status_code=422)


@app.exception_handler(RateLimitExceeded)
async def rate_limit_handler(_: Request, exc: RateLimitExceeded) -> JSONResponse:
    """Rate-Limit-Treffer → 429 mit einheitlicher Antworthülle."""
    return JSONResponse(
        _error_body(
            "RATE_LIMITED",
            "Zu viele Versuche. Bitte einen Moment warten und erneut probieren.",
        ),
        status_code=429,
    )


# Slowapi binden, damit die @limiter.limit-Decorators wirken
app.state.limiter = limiter


# --- Middleware (Starlette: last added = outermost = runs first) --------
# Reihenfolge im Request: CSRF -> TermsEnforcement -> Route
app.add_middleware(TermsEnforcementMiddleware)
app.add_middleware(DoubleSubmitCSRFMiddleware, exempt_patterns=CSRF_EXEMPT_PATTERNS)
app.add_middleware(SecurityHeadersMiddleware)


# --- Router --------------------------------------------------------------

app.include_router(setup_router.router)
app.include_router(auth_router.router)
app.include_router(auth_router.public_router)
app.include_router(auth_iserv_router.router)
app.include_router(auth_iserv_router.api_router)
app.include_router(me_router.router)
app.include_router(mfa_router.router)
app.include_router(api_tokens_router.router)
app.include_router(courses_router.router)
app.include_router(courses_router.types_router)
app.include_router(media_router.router)
app.include_router(exports_router.router)
app.include_router(exports_router.preview_router)
app.include_router(h5p_router.router)
app.include_router(htmlshare_router.router)
app.include_router(backups_router.router)
app.include_router(mcp_router.router)
app.include_router(role_scopes_router.router)
app.include_router(admin_router.router)
app.include_router(updates_router.router)
app.include_router(signup_router.admin_router)
app.include_router(signup_router.public_router)
app.include_router(h5p_proxy_router.router)
app.include_router(oauth_router.router)
app.include_router(oauth_router.api_router)
app.include_router(help_router.router)
app.include_router(web_router.router)


# --- Healthcheck ---------------------------------------------------------

@app.get("/healthz", include_in_schema=False)
def healthcheck() -> dict:
    """Liveness-Probe für Docker und Reverse Proxy, mit Version und Commit.

    Keine Datenbankabfrage: Der Healthcheck soll auch bei langsamer DB
    schnell antworten. Die Alembic-Revision steht unter Admin → Wartung.
    """
    from .version import APP_VERSION, git_commit

    return {"status": "ok", "version": APP_VERSION, "commit": git_commit()}
