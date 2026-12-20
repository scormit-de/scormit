"""Browser-Routen (Jinja2-SSR): Anmeldung, Einrichtung, Profil, Admin.

Übernommen aus HTML-Share (docs/herkunft.md), ohne Seiten, Freigaben,
Postkorb, Sicherungen und Rundgang. Der Kurs-Editor kommt in Stufe 2 als
React-PWA (``editor/``); ``/dashboard`` zeigt die Kursliste, ``/editor/kurs/<id>`` den Editor.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from .. import version as version_info
from ..config import get_settings
from ..db import get_db
from ..deps import CurrentUser, get_optional_user, require_admin, require_admin_role, require_superadmin
from ..models import User
from ..services import api_tokens as api_tokens_svc
from ..services import branding as branding_svc
from ..services import editor_assets
from ..services import hosts as hosts_svc
from ..services import iserv as iserv_svc
from ..services import legal
from ..services import localtime
from ..services import mfa as mfa_svc
from ..services import oauth as oauth_svc
from ..services import sessions as session_svc
from ..services import settings as settings_repo
from ..services import signup as signup_svc

router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory="app/templates")


def legal_text(db: Session, key: str) -> str:
    """``imprint_text`` bzw. ``privacy_text``; leer = keine Seite."""
    return str(settings_repo.get_scalar(db, key, "") or "").strip()


def _banner(db: Session) -> str | None:
    """Text des Wartungs-Banners, wenn ``start <= jetzt <= ende``."""
    text = (settings_repo.get_scalar(db, "maintenance_banner_text", "") or "").strip()
    if not text:
        return None
    try:
        start = datetime.fromisoformat(settings_repo.get_scalar(db, "maintenance_banner_start", "") or "")
        end = datetime.fromisoformat(settings_repo.get_scalar(db, "maintenance_banner_end", "") or "")
    except ValueError:
        return None
    start = start if start.tzinfo else start.replace(tzinfo=timezone.utc)
    end = end if end.tzinfo else end.replace(tzinfo=timezone.utc)
    return text if start <= datetime.now(timezone.utc) <= end else None


def _ctx(
    request: Request,
    db: Session,
    user: User | None = None,
    *,
    suppress_terms_modal: bool = False,
) -> dict:
    """Gemeinsame Template-Kontext-Variablen — Branding, Schalter, CSRF-Token."""
    ctx: dict = {
        "request": request,
        "settings": get_settings(),
        "app_name": settings_repo.get_scalar(db, "app_name", "Scormit"),
        "theme_color": settings_repo.get_scalar(db, "theme_color", "#0d6efd"),
        "share_host": settings_repo.get_scalar(db, "share_host", ""),
        "setup_complete": settings_repo.is_setup_complete(db),
        "csrf_token": request.cookies.get("csrftoken", ""),
        "api_tokens_enabled": api_tokens_svc.is_enabled(db),
        "mcp_enabled": bool(settings_repo.get_scalar(db, "mcp_enabled", False)),
        "has_imprint": bool(legal_text(db, "imprint_text")),
        "has_privacy": bool(legal_text(db, "privacy_text")),
        "is_admin": user is not None and user.role in ("admin", "superadmin"),
        "is_superadmin": user is not None and user.role == "superadmin",
    }
    banner = _banner(db)
    if banner:
        ctx["maintenance_banner_active"] = True
        ctx["maintenance_banner_text"] = banner
    if user is not None and not suppress_terms_modal:
        state = legal.get_current_terms(db)
        db.commit()  # Lazy-Seed-Persistenz
        if legal.needs_acceptance(user, state):
            ctx["terms_modal_required"] = True
            ctx["terms_modal_text"] = state.text
            ctx["terms_modal_version"] = state.version
    return ctx


# --- öffentlich --------------------------------------------------------------

@router.get("/", response_class=HTMLResponse)
def index(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(get_optional_user)] = None,
):
    """Login-Seite oder Redirect zum Wizard/Dashboard."""
    if not settings_repo.is_setup_complete(db):
        return RedirectResponse(url="/setup", status_code=303)
    if user is not None:
        return RedirectResponse(url="/dashboard", status_code=303)
    return _login_page(request, db)


@router.get("/anmelden", response_class=HTMLResponse)
def anmelden(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(get_optional_user)] = None,
):
    return index(request, db, user)


def _legal_page(request: Request, db: Session, key: str, title: str):
    text = legal_text(db, key)
    if not text:
        return HTMLResponse("Nicht gefunden.", status_code=404)
    return templates.TemplateResponse(
        "legal_page.html", {**_ctx(request, db), "legal_title": title, "legal_text": text}
    )


@router.get("/impressum", response_class=HTMLResponse)
def impressum(request: Request, db: Annotated[Session, Depends(get_db)]):
    return _legal_page(request, db, "imprint_text", "Impressum")


@router.get("/datenschutz", response_class=HTMLResponse)
def datenschutz(request: Request, db: Annotated[Session, Depends(get_db)]):
    return _legal_page(request, db, "privacy_text", "Datenschutz")


def _login_page(request: Request, db: Session) -> HTMLResponse:
    return templates.TemplateResponse(
        "auth/login.html",
        {
            **_ctx(request, db),
            "reset_ok": "reset" in request.query_params,
            "logged_out_reason": request.query_params.get("logged_out"),
            # Der IServ-Knopf erscheint nur, wenn die Anbindung eingeschaltet
            # UND vollständig konfiguriert ist (ADR 0003 in HTML-Share).
            "iserv_available": iserv_svc.load_config(db).login_available,
            "iserv_error": request.query_params.get("iserv_error"),
            "signup_enabled": signup_svc.enabled(db),
            # Anmeldung, um danach eine App zu verbinden (routers/oauth.py)
            "oauth_pending": "oauth" in request.query_params,
        },
    )


@router.get("/setup", response_class=HTMLResponse)
def setup_page(request: Request, db: Annotated[Session, Depends(get_db)]):
    """Wizard-Hauptseite. JS/Alpine steuert die Schritte."""
    if settings_repo.is_setup_complete(db):
        return RedirectResponse(url="/dashboard", status_code=303)
    ctx = _ctx(request, db)
    ctx["wizard_share_host"] = ctx["share_host"] or hosts_svc.suggested_share_host(request)
    return templates.TemplateResponse("setup/wizard.html", ctx)


# --- angemeldet --------------------------------------------------------------

def _editor_page(request: Request, db: Session, user: CurrentUser):
    """Seite mit Navigation und dem React-Editor (Stufe 2b)."""
    response = templates.TemplateResponse(
        "editor.html",
        {**_ctx(request, db, user.user), "user": user.user, "editor": editor_assets.entry()},
    )
    # Konten ohne Zugangsdaten: Cookie-Laufzeit mit der gleitend verlängerten
    # Sitzung mitziehen (ADR 0006 in HTML-Share).
    if user.user.is_credentialless and user.auth_method == "session":
        token = request.cookies.get(session_svc.COOKIE_NAME)
        if token:
            session_svc.set_cookie(response, token, user.user)
    return response


@router.get("/dashboard", response_class=HTMLResponse)
def dashboard(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(get_optional_user)] = None,
):
    """Kursliste (React-PWA)."""
    if user is None:
        return RedirectResponse(url="/", status_code=303)
    # OAuth (Stufe 7, aus HTML-Share): Wer zum Verbinden einer App angemeldet
    # wurde, landet nach jedem Anmeldeweg (Passwort, IServ, Verknüpfung)
    # hier — und geht zurück zur Einwilligung.
    resume = oauth_svc.unpack(request.cookies.get(oauth_svc.RESUME_COOKIE))
    if resume and isinstance(resume.get("q"), str) and user.auth_method == "session":
        back = RedirectResponse(url="/oauth/authorize?" + resume["q"], status_code=303)
        back.delete_cookie(oauth_svc.RESUME_COOKIE, path="/")
        return back
    return _editor_page(request, db, user)


@router.get("/editor/kurs/{course_id}", response_class=HTMLResponse)
def editor_course(
    course_id: uuid.UUID,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(get_optional_user)] = None,
):
    """Kurs-Editor. Zugriff prüft die API; ohne Recht zeigt der Editor die 404-Meldung."""
    if user is None:
        return RedirectResponse(url="/", status_code=303)
    return _editor_page(request, db, user)


@router.get("/editor", include_in_schema=False)
@router.get("/editor/", include_in_schema=False)
def editor_root():
    return RedirectResponse(url="/dashboard", status_code=303)


@router.get("/profil", response_class=HTMLResponse)
def profil(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(get_optional_user)] = None,
):
    """Self-Service: Stammdaten, Passwort, IServ, Zwei-Faktor."""
    if user is None:
        return RedirectResponse(url="/", status_code=303)
    return templates.TemplateResponse(
        "profil.html",
        {
            **_ctx(request, db, user.user),
            "user": user.user,
            "iserv_available": iserv_svc.load_config(db).login_available,
            "iserv_ok": "iserv" in request.query_params,
            "iserv_error": request.query_params.get("iserv_error"),
            "mfa_card": mfa_svc.available_for(db, user.user),
        },
    )


@router.get("/einstellungen", response_class=HTMLResponse)
def einstellungen(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(get_optional_user)] = None,
):
    """API-Tokens der eigenen Person."""
    if user is None:
        return RedirectResponse(url="/", status_code=303)
    return templates.TemplateResponse("einstellungen.html", {**_ctx(request, db, user.user), "user": user.user})


# --- Admin -------------------------------------------------------------------

@router.get("/admin/bestaetigen", response_class=HTMLResponse)
def admin_confirm(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(require_admin_role)],
):
    """Step-up für den Admin-Bereich: Code aus der Authenticator-App."""
    weiter = mfa_svc.safe_next(request.query_params.get("weiter"))
    state = mfa_svc.applies_to(db, user.user)
    if state == "enrol":
        return RedirectResponse(url="/profil#zwei-faktor", status_code=303)
    if state is None or mfa_svc.session_verified(mfa_svc.load_session(db, user.session_token)):
        return RedirectResponse(url=weiter, status_code=303)
    return templates.TemplateResponse(
        "admin/bestaetigen.html",
        {
            **_ctx(request, db, user.user, suppress_terms_modal=True),
            "user": user.user,
            "weiter": weiter,
            "window_minutes": mfa_svc.window_minutes(db),
        },
    )


@router.get("/admin/users", response_class=HTMLResponse)
def admin_users(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(require_admin)],
):
    return templates.TemplateResponse(
        "admin/users.html",
        {**_ctx(request, db, user.user), "user": user.user, "admin_2fa_policy": mfa_svc.policy(db)},
    )


@router.get("/admin/einladungen", response_class=HTMLResponse)
def admin_invites(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(require_admin)],
):
    """Einladungscodes anlegen und verwalten (Gäste-Instanz)."""
    return templates.TemplateResponse(
        "admin/invites.html",
        {**_ctx(request, db, user.user), "user": user.user, "signup_enabled": signup_svc.enabled(db)},
    )


@router.get("/admin/einladungen/{invite_id}/druck", response_class=HTMLResponse)
def admin_invite_print(
    invite_id: int,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(require_admin)],
):
    """Druckbogen (Stapel) bzw. Beamerbild (Kontingent-Code) mit QR-Codes."""
    import base64
    import io

    import qrcode

    from ..models import SignupInvite
    from .signup import join_url

    invite = db.get(SignupInvite, invite_id)
    if invite is None:
        return HTMLResponse("Einladung nicht gefunden.", status_code=404)
    items = []
    for code in invite.codes:
        if signup_svc.code_status(code, invite) != "active":
            continue
        plain = signup_svc.plain_of(code)
        url = join_url(db, request, plain)
        buf = io.BytesIO()
        qrcode.make(url, border=2).save(buf, format="PNG")
        items.append(
            {
                "url": url,
                "short": plain.removeprefix(signup_svc.TOKEN_PREFIX),
                "qr": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode(),
                "remaining": code.max_uses - code.used_count,
            }
        )
    share_host = settings_repo.get_scalar(db, "share_host", "") or request.url.hostname
    expires_local = invite.expires_at.astimezone(localtime.TZ) if invite.expires_at else None
    return templates.TemplateResponse(
        "admin/invite_print.html",
        {
            **_ctx(request, db, user.user, suppress_terms_modal=True),
            "invite": invite,
            "items": items,
            "join_hint": f"{share_host}/auth/join",
            "expires_date": expires_local.strftime("%d.%m.%Y") if expires_local else "",
            "expires_datetime": expires_local.strftime("%d.%m.%Y %H:%M") if expires_local else "unbegrenzt",
        },
    )


@router.get("/admin/audit", response_class=HTMLResponse)
def admin_audit(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(require_admin)],
):
    return templates.TemplateResponse("admin/audit.html", {**_ctx(request, db, user.user), "user": user.user})


@router.get("/admin/settings", response_class=HTMLResponse)
def admin_settings(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(require_superadmin)],
):
    return templates.TemplateResponse("admin/settings.html", {**_ctx(request, db, user.user), "user": user.user})


@router.get("/admin/permissions", response_class=HTMLResponse)
def admin_permissions(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(require_superadmin)],
):
    """Role-Scope-Matrix. Alpine ruft GET/PUT /role-scopes."""
    return templates.TemplateResponse("admin/permissions.html", {**_ctx(request, db, user.user), "user": user.user})


@router.get("/admin/nutzungsbedingungen", response_class=HTMLResponse)
def admin_terms(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(require_superadmin)],
):
    """Editor für die Nutzungsbedingungen (ohne eigenes Zustimmungs-Modal)."""
    return templates.TemplateResponse(
        "admin/nutzungsbedingungen.html",
        {**_ctx(request, db, user.user, suppress_terms_modal=True), "user": user.user},
    )


@router.get("/admin/wartung", response_class=HTMLResponse)
def admin_wartung(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(require_superadmin)],
):
    """Banner-Editor und Build-Stand."""
    return templates.TemplateResponse(
        "admin/wartung.html",
        {**_ctx(request, db, user.user), "user": user.user, "build_info": version_info.info(db)},
    )


@router.get("/admin/updates", response_class=HTMLResponse)
def admin_updates(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(require_superadmin)],
):
    """Laufende Version, mögliche Versionen, Update starten (routers/updates.py)."""
    return templates.TemplateResponse(
        "admin/updates.html",
        {**_ctx(request, db, user.user), "user": user.user},
    )


@router.get("/admin/htmlshare", response_class=HTMLResponse)
def admin_htmlshare(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(require_admin)],
):
    """Kontenzuordnung zu HTML-Share (Stufe 6.2)."""
    return templates.TemplateResponse("admin/htmlshare.html", {**_ctx(request, db, user.user), "user": user.user})


@router.get("/admin/h5p", response_class=HTMLResponse)
def admin_h5p(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(require_superadmin)],
):
    """H5P-Inhaltstypen aus dem Hub installieren (Stufe 5.1)."""
    return templates.TemplateResponse("admin/h5p.html", {**_ctx(request, db, user.user), "user": user.user})


# --- PWA ---------------------------------------------------------------------

@router.get("/manifest.webmanifest", include_in_schema=False)
def manifest(db: Annotated[Session, Depends(get_db)]):
    """Dynamisches PWA-Manifest."""
    app_name = settings_repo.get_scalar(db, "app_name", "Scormit")
    theme_color = settings_repo.get_scalar(db, "theme_color", "#0d6efd")
    return JSONResponse(
        {
            "name": app_name,
            "short_name": app_name[:12],
            "start_url": "/dashboard",
            "scope": "/",
            "display": "standalone",
            "background_color": "#ffffff",
            "theme_color": theme_color,
            "lang": "de",
            "icons": [
                {"src": "/branding/icon-192.png", "sizes": "192x192", "type": "image/png"},
                {"src": "/branding/icon-512.png", "sizes": "512x512", "type": "image/png"},
                {"src": "/branding/icon-512-maskable.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
            ],
        },
        media_type="application/manifest+json",
    )


_BRANDING_ALLOWED = {"icon-192.png", "icon-512.png", "icon-512-maskable.png", "apple-touch-icon.png"}


@router.get("/branding/{filename}", include_in_schema=False)
def branding_asset(filename: str):
    """Liefert PWA-Icon aus dem persistenten Daten-Volume, sonst Build-Default."""
    if filename not in _BRANDING_ALLOWED:
        return JSONResponse(
            {"error": {"code": "NOT_FOUND", "message": "Asset nicht gefunden.", "field": None}},
            status_code=404,
        )
    return FileResponse(branding_svc.icon_path(filename), media_type="image/png")
