"""IServ-Anmeldung: Start, Rückkehr, Verknüpfungs-Bestätigung (HTMLShare ADR 0003).

Hinweis: ``from __future__ import annotations`` ist hier — wie in
``routers/auth.py`` — NICHT aktiv, weil slowapi's ``@limiter.limit``-Wrapper
sonst die Forward-Ref-Auflösung der Pydantic-Schemas bricht.

Die drei Browser-Routen arbeiten mit Weiterleitungen statt JSON: Ein
OIDC-Rundgang ist eine Folge von Top-Level-Navigationen und lässt sich nicht
per fetch() abbilden. Fehler landen deshalb als ``?iserv_error=<code>`` an
der Login- bzw. Profilseite, die daraus einen deutschen Klartext macht.

Die Bestätigung per Passwort ist bewusst ein normaler JSON-Endpunkt unter
``/api/v1/auth/`` — so bleibt sie unter dem CSRF-Schutz, ohne dass die
Ausnahmeliste der Middleware wachsen muss.
"""
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..deps import CurrentUser, get_optional_user
from ..exceptions import AppError, Conflict, Forbidden
from ..models import User
from ..rate_limit import limiter
from ..schemas import Envelope, envelope
from ..schemas.auth import IservLinkConfirmIn
from ..schemas.user import UserOut
from ..services import audit, iserv as iserv_service
from ..services import oidc
from ..services import sessions as session_service
from ..services import settings as settings_repo
from ..services.crypto import verify_password

import logging

router = APIRouter(tags=["auth"], include_in_schema=False)
api_router = APIRouter(prefix="/api/v1/auth/iserv", tags=["auth"])

templates = Jinja2Templates(directory="app/templates")
logger = logging.getLogger(__name__)

# Wohin nach einem Fehler? Der Verknüpfungs-Weg startet im Profil, die
# Anmeldung auf der Startseite — der Fehler soll dort landen, wo die Person
# hergekommen ist.
_FEHLERZIEL = {"link": "/profil", "login": "/"}


def _redirect(ziel: str) -> RedirectResponse:
    """Weiterleitung, die das Flow-Cookie in jedem Fall abräumt.

    Ein liegengebliebenes Flow-Cookie würde beim nächsten Versuch mit einem
    veralteten ``state`` kollidieren — der zweite Anlauf schlüge dann ohne
    erkennbaren Grund fehl.
    """
    response = RedirectResponse(url=ziel, status_code=303)
    response.delete_cookie(
        iserv_service.FLOW_COOKIE, path=iserv_service.FLOW_COOKIE_PATH
    )
    return response


def _fehler(flow: str, code: str) -> RedirectResponse:
    return _redirect(f"{_FEHLERZIEL.get(flow, '/')}?iserv_error={code}")


@router.get("/auth/iserv/start", name="iserv_start")
def iserv_start(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    flow: str = "login",
    user: Annotated[Optional[CurrentUser], Depends(get_optional_user)] = None,
):
    """Rundgang starten: PKCE erzeugen, Zustand ins Cookie, ab zu IServ."""
    flow = "link" if flow == "link" else "login"
    cfg = iserv_service.load_config(db)

    if not cfg.login_available:
        return _fehler(flow, "disabled")
    if flow == "link" and user is None:
        # Sitzung abgelaufen, bevor der Rundgang startete.
        return _fehler("login", "session")

    try:
        url, state, verifier = oidc.authorization_url(
            cfg.issuer, cfg.client_id, iserv_service.redirect_uri(db, request)
        )
    except oidc.OidcError as exc:
        logger.warning("IServ-Anmeldung nicht startbar: %s", exc)
        return _fehler(flow, "unavailable")

    response = RedirectResponse(url=url, status_code=303)
    response.set_cookie(
        iserv_service.FLOW_COOKIE,
        iserv_service.pack(
            {
                "state": state,
                "verifier": verifier,
                "flow": flow,
                "uid": user.id if user is not None else None,
            }
        ),
        httponly=True,
        samesite="lax",
        secure=False,
        path=iserv_service.FLOW_COOKIE_PATH,
        max_age=iserv_service.COOKIE_TTL_SECONDS,
    )
    return response


@router.get("/auth/iserv/callback", name="iserv_callback")
@limiter.limit("10/5minutes")
def iserv_callback(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    code: str = "",
    state: str = "",
    error: str = "",
    user: Annotated[Optional[CurrentUser], Depends(get_optional_user)] = None,
):
    """Rückkehr von IServ — die Entscheidungskette aus HTMLShare ADR 0003 §2.3."""
    daten = iserv_service.unpack(request.cookies.get(iserv_service.FLOW_COOKIE))
    flow = (daten or {}).get("flow", "login")

    if daten is None:
        return _fehler("login", "state")
    if error:
        # Abbruch durch die Person selbst oder Ablehnung durch IServ.
        return _fehler(flow, "denied")
    if not code or not state or state != daten.get("state"):
        return _fehler(flow, "state")

    cfg = iserv_service.load_config(db)
    if not cfg.login_available:
        return _fehler(flow, "disabled")

    try:
        claims = oidc.exchange_code(
            issuer=cfg.issuer,
            client_id=cfg.client_id,
            client_secret=cfg.client_secret,
            redirect_uri=iserv_service.redirect_uri(db, request),
            code=code,
            verifier=daten.get("verifier", ""),
        )
    except oidc.OidcError as exc:
        logger.warning("IServ-Anmeldung fehlgeschlagen: %s", exc)
        audit.write(
            db, action="login.failed", payload={"reason": "iserv_token"}, request=request
        )
        db.commit()
        return _fehler(flow, "token")

    uuid = oidc.subject_of(claims)
    if not uuid:
        logger.warning(
            "IServ liefert keine Kennung. Gelieferte Claims: %s",
            oidc.claim_keys(claims),
        )
        return _fehler(flow, "token")

    if flow == "link":
        return _verknuepfen(request, db, user, uuid)
    return _anmelden(request, db, cfg, claims, uuid)


def _verknuepfen(
    request: Request, db: Session, user: CurrentUser | None, uuid: str
) -> RedirectResponse:
    """Weg 2: Die angemeldete Person bindet ihr IServ-Konto an ihr Konto."""
    if user is None:
        return _fehler("login", "session")

    if iserv_service.uuid_taken_by_other(db, uuid, user.id):
        audit.write(
            db,
            action="user.iserv.link_failed",
            actor_user_id=user.id,
            target_type="user",
            target_id=user.id,
            payload={"reason": "already_linked"},
            request=request,
        )
        db.commit()
        return _fehler("link", "already_linked")

    iserv_service.link(user.user, uuid)
    iserv_service.touch_login(user.user)
    audit.write(
        db,
        action="user.iserv.linked",
        actor_user_id=user.id,
        target_type="user",
        target_id=user.id,
        payload={"via": "profil"},
        request=request,
    )
    db.commit()
    return _redirect("/profil?iserv=ok")


def _anmelden(
    request: Request, db: Session, cfg, claims: dict, uuid: str
) -> RedirectResponse:
    """Wege 3 und 4: anmelden, bestätigen lassen oder Konto anlegen."""
    ergebnis = iserv_service.resolve_login(db, claims, cfg)

    if ergebnis.status == iserv_service.NEEDS_PASSWORD and ergebnis.user is not None:
        # Konto vorhanden, aber noch nicht verknüpft: einmalig das bisherige
        # Passwort bestätigen lassen. Automatisch zu verbinden hieße, dass
        # ein IServ-Konto mit passender E-Mail fremde Konten übernimmt.
        response = _redirect("/auth/iserv/verknuepfen")
        response.set_cookie(
            iserv_service.PENDING_COOKIE,
            iserv_service.pack({"uuid": uuid, "uid": ergebnis.user.id}),
            httponly=True,
            samesite="lax",
            secure=False,
            path=iserv_service.PENDING_COOKIE_PATH,
            max_age=iserv_service.COOKIE_TTL_SECONDS,
        )
        return response

    if ergebnis.status in (iserv_service.OK, iserv_service.PROVISIONED):
        konto = ergebnis.user
        assert konto is not None
        if ergebnis.status == iserv_service.PROVISIONED:
            audit.write(
                db,
                action="user.iserv.self_provisioned",
                actor_user_id=konto.id,
                target_type="user",
                target_id=konto.id,
                payload={"email": konto.email, "role": konto.role},
                request=request,
            )
        iserv_service.touch_login(konto)
        token = session_service.create(db, konto, request)
        audit.write(
            db,
            action="login.success",
            actor_user_id=konto.id,
            payload={"method": "iserv"},
            request=request,
        )
        db.commit()
        response = _redirect("/dashboard")
        session_service.set_cookie(response, token)
        return response

    # Alle verbleibenden Fälle sind Ablehnungen.
    gruende = {
        iserv_service.INACTIVE: ("iserv_inactive", "inactive"),
        iserv_service.NOT_LINKED: ("iserv_not_linked", "not_linked"),
        iserv_service.NO_TEACHER_ROLE: ("iserv_no_teacher_role", "no_teacher_role"),
        iserv_service.NO_EMAIL: ("iserv_no_email", "no_email"),
    }
    grund, code = gruende.get(ergebnis.status, ("iserv_unknown", "token"))
    if ergebnis.status == iserv_service.NO_TEACHER_ROLE:
        # Häufigste Ursache ist ein fehlender Scope, nicht eine fehlende
        # Rolle. Die Claim-*Namen* zeigen das, ohne Personenbezug zu loggen.
        logger.warning(
            "IServ-Anmeldung ohne Lehrkraft-Kennzeichen. Gelieferte Claims: %s",
            oidc.claim_keys(claims),
        )
    audit.write(db, action="login.failed", payload={"reason": grund}, request=request)
    db.commit()
    return _fehler("login", code)


@router.get("/auth/iserv/verknuepfen", response_class=HTMLResponse)
def iserv_link_form(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    """Zwischenseite: bisheriges Passwort bestätigen, dann verknüpfen."""
    daten = iserv_service.unpack(request.cookies.get(iserv_service.PENDING_COOKIE))
    if daten is None:
        return RedirectResponse(url="/?iserv_error=state", status_code=303)

    konto = db.get(User, int(daten.get("uid", 0)))
    if konto is None or konto.deleted_at is not None:
        return RedirectResponse(url="/?iserv_error=not_linked", status_code=303)

    return templates.TemplateResponse(
        "auth/iserv_link.html",
        {
            "request": request,
            "settings": get_settings(),
            "app_name": settings_repo.get_scalar(db, "app_name", "Scormit"),
            "theme_color": settings_repo.get_scalar(db, "theme_color", "#0d6efd"),
            "csrf_token": request.cookies.get("csrftoken", ""),
            "konto": konto,
        },
    )


@api_router.post("/link-confirm", response_model=Envelope[UserOut])
@limiter.limit("5/5minutes")
def iserv_link_confirm(
    request: Request,
    payload: IservLinkConfirmIn,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
):
    """Verknüpfung bestätigen und in einem Zug anmelden.

    Doppelt autorisiert wie der Weg über das Profil: Wer hier ankommt, hat
    sich gerade bei IServ ausgewiesen **und** kennt das bisherige Passwort.
    """
    daten = iserv_service.unpack(request.cookies.get(iserv_service.PENDING_COOKIE))
    if daten is None:
        raise AppError(
            410,
            "ISERV_STATE_INVALID",
            "Die Bestätigung ist abgelaufen. Bitte die Anmeldung über IServ "
            "neu starten.",
        )

    konto = db.get(User, int(daten.get("uid", 0)))
    uuid = str(daten.get("uuid", ""))
    if konto is None or konto.deleted_at is not None or not uuid:
        raise AppError(
            410, "ISERV_STATE_INVALID", "Das Konto ist nicht mehr verfügbar."
        )
    if not konto.is_active:
        raise Forbidden("Dieses Konto ist deaktiviert. Bitte an die Administration wenden.")
    if konto.password_hash is None:
        raise Conflict(
            "ISERV_LINK_NO_PASSWORD",
            "Für dieses Konto ist noch kein Passwort gesetzt. Bitte zuerst die "
            "Einladung per E-Mail annehmen.",
        )
    if not verify_password(payload.password, konto.password_hash):
        audit.write(
            db,
            action="login.failed",
            payload={"reason": "iserv_link_password"},
            request=request,
        )
        db.commit()
        raise AppError(
            401, "ISERV_LINK_PASSWORD_WRONG", "Das Passwort ist falsch."
        )
    if iserv_service.uuid_taken_by_other(db, uuid, konto.id):
        raise Conflict(
            "ISERV_ALREADY_LINKED",
            "Dieses IServ-Konto ist bereits mit einem anderen Konto verknüpft. "
            "Bitte dort zuerst die Verknüpfung lösen.",
        )

    iserv_service.link(konto, uuid)
    iserv_service.touch_login(konto)
    token = session_service.create(db, konto, request)
    audit.write(
        db,
        action="user.iserv.linked",
        actor_user_id=konto.id,
        target_type="user",
        target_id=konto.id,
        payload={"via": "email_match"},
        request=request,
    )
    audit.write(
        db,
        action="login.success",
        actor_user_id=konto.id,
        payload={"method": "iserv"},
        request=request,
    )
    db.commit()

    session_service.set_cookie(response, token)
    response.delete_cookie(
        iserv_service.PENDING_COOKIE, path=iserv_service.PENDING_COOKIE_PATH
    )
    return envelope(UserOut.model_validate(konto))
