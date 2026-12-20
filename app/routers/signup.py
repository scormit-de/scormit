"""Selbstregistrierung per Einladungscode (ADR 0006, Plan §10.4).

- ``public_router``: ``/auth/join`` (Code eintippen) und
  ``/auth/join/{code}`` (Formular + Einlösen). Nur wenn
  ``signup_codes_enabled`` an ist — sonst 404, damit eine Instanz ohne Einladungscodes nichts
  davon zeigt.
- ``admin_router``: Einladungen anlegen, auflisten, widerrufen, QR-Codes.
"""

import io
from typing import Annotated

import qrcode
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import CurrentUser, get_optional_user, require_admin
from ..exceptions import NotFound, ValidationError
from ..models import SignupCode, SignupInvite
from ..rate_limit import limiter
from ..schemas import Envelope, envelope
from ..schemas.signup import (
    SignupAccountOut,
    SignupCodeOut,
    SignupInviteDetail,
    SignupInviteIn,
    SignupInviteOut,
)
from ..services import audit, signup
from ..services import sessions as session_service
from ..services import settings as settings_repo

public_router = APIRouter(include_in_schema=False)
admin_router = APIRouter(prefix="/api/v1/admin", tags=["admin"])
templates = Jinja2Templates(directory="app/templates")


def _require_enabled(db: Session) -> None:
    if not signup.enabled(db):
        raise NotFound("page", "Nicht gefunden.")


def public_base(db: Session, request: Request) -> str:
    share_host = settings_repo.get_scalar(db, "share_host")
    if share_host:
        return f"https://{share_host}"
    return str(request.base_url).rstrip("/")


def join_url(db: Session, request: Request, plain: str) -> str:
    return f"{public_base(db, request)}/auth/join/{plain}"


def _ctx(request: Request, db: Session, **extra) -> dict:
    # Späte Einbindung: web.py importiert diesen Router nicht, wohl aber
    # umgekehrt — so bleibt das Branding (Name, Farbe, Fuß) an einer Stelle.
    from .web import _ctx as web_ctx

    return {**web_ctx(request, db), **extra}


# --- Öffentlich ------------------------------------------------------------

@public_router.get("/auth/join", response_class=HTMLResponse)
def join_enter(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    code: str | None = None,
):
    """Feld zum Eintippen eines Codes; mit ``?code=`` weiter zum Formular."""
    _require_enabled(db)
    if code:
        plain = signup.normalize(code)
        if plain:
            return RedirectResponse(url=f"/auth/join/{plain}", status_code=303)
    return templates.TemplateResponse("auth/join_enter.html", _ctx(request, db))


def _rejected(request: Request, db: Session, reason: str) -> HTMLResponse:
    return templates.TemplateResponse(
        "auth/join_invalid.html",
        _ctx(request, db, reason=reason, reason_text=signup.REASON_TEXT.get(reason, "")),
        status_code=410,
    )


def _form(
    request: Request,
    db: Session,
    code: str,
    invite: SignupInvite,
    *,
    error: str | None = None,
    field: str | None = None,
    values: dict | None = None,
    status_code: int = 200,
) -> HTMLResponse:
    from ..services import legal

    terms = legal.get_current_terms(db)
    db.commit()  # Lazy-Seed der Nutzungsbedingungen
    return templates.TemplateResponse(
        "auth/join.html",
        _ctx(
            request,
            db,
            code=code,
            invite=invite,
            terms_text=terms.text,
            error=error,
            error_field=field,
            values=values or {},
        ),
        status_code=status_code,
    )


@public_router.get("/auth/join/{code}", response_class=HTMLResponse)
def join_form(
    code: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(get_optional_user)] = None,
):
    _require_enabled(db)
    if user is not None:
        return templates.TemplateResponse(
            "auth/join_invalid.html",
            _ctx(request, db, reason="logged_in", reason_text=(
                "Du bist schon angemeldet. Um ein weiteres Konto anzulegen, "
                "melde dich zuerst ab."
            )),
            status_code=409,
        )
    try:
        _code, invite = signup.lookup(db, code)
    except signup.SignupRejected as exc:
        return _rejected(request, db, exc.reason)
    return _form(request, db, code, invite)


@public_router.post("/auth/join/{code}")
@limiter.limit("10/10minutes")
def join_submit(
    code: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    first_name: Annotated[str, Form()] = "",
    last_name: Annotated[str, Form()] = "",
    email: Annotated[str, Form()] = "",
    password: Annotated[str, Form()] = "",
    password_repeat: Annotated[str, Form()] = "",
    accept_terms: Annotated[str, Form()] = "",
):
    _require_enabled(db)
    try:
        _code, invite = signup.lookup(db, code)
    except signup.SignupRejected as exc:
        return _rejected(request, db, exc.reason)

    values = {"first_name": first_name, "last_name": last_name, "email": email}
    try:
        if accept_terms != "1":
            raise ValidationError(
                "Bitte bestätige die Nutzungsbedingungen.", field="accept_terms"
            )
        reg = signup.validate_registration(
            db,
            first_name=first_name,
            last_name=last_name,
            email=email,
            password=password,
            password_repeat=password_repeat,
        )
        user = signup.redeem(db, code, reg)
    except ValidationError as exc:
        db.rollback()
        return _form(
            request, db, code, invite,
            error=exc.detail["message"], field=exc.detail["field"],
            values=values, status_code=422,
        )
    except signup.SignupRejected as exc:
        db.rollback()
        return _rejected(request, db, exc.reason)

    audit.write(
        db,
        action="signup.redeemed",
        actor_user_id=user.id,
        target_type="user",
        target_id=user.id,
        payload={"invite_id": invite.id, "with_credentials": user.has_credentials},
        request=request,
    )
    token = session_service.create(db, user, request)
    audit.write(db, action="login.success", actor_user_id=user.id, request=request)
    db.commit()
    redirect = RedirectResponse(url="/dashboard", status_code=303)
    session_service.set_cookie(redirect, token, user)
    return redirect


# --- Admin -----------------------------------------------------------------

def _invite_out(invite: SignupInvite) -> dict:
    used = sum(c.used_count for c in invite.codes)
    capacity = sum(c.max_uses for c in invite.codes)
    return dict(
        id=invite.id,
        kind=invite.kind,
        label=invite.label,
        expires_at=invite.expires_at,
        created_at=invite.created_at,
        revoked_at=invite.revoked_at,
        status=signup.invite_status(invite),
        used=used,
        capacity=capacity,
    )


def _load_invite(db: Session, invite_id: int) -> SignupInvite:
    invite = db.get(SignupInvite, invite_id)
    if invite is None:
        raise NotFound("signup_invite", "Einladung nicht gefunden.")
    return invite


def invite_detail(db: Session, request: Request, invite: SignupInvite) -> SignupInviteDetail:
    return SignupInviteDetail(
        **_invite_out(invite),
        codes=[
            SignupCodeOut(
                id=c.id,
                prefix=c.prefix,
                max_uses=c.max_uses,
                used_count=c.used_count,
                status=signup.code_status(c, invite),
                url=join_url(db, request, signup.plain_of(c)),
            )
            for c in invite.codes
        ],
        accounts=[
            SignupAccountOut(
                id=u.id,
                display_name=u.display_name,
                has_credentials=u.has_credentials,
                is_active=u.is_active,
                created_at=u.created_at,
            )
            for u in signup.accounts_of(db, invite.id)
        ],
    )


@admin_router.post("/signup-invites", response_model=Envelope[SignupInviteDetail], status_code=201)
def create_invite(
    payload: SignupInviteIn,
    request: Request,
    admin_user: Annotated[CurrentUser, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    invite, _issued = signup.create_invite(
        db,
        kind=payload.kind,
        label=payload.label,
        count=payload.count,
        expires_at=payload.expires_at,
        created_by=admin_user.id,
    )
    audit.write(
        db,
        action="signup.invite.created",
        actor_user_id=admin_user.id,
        target_type="signup_invite",
        target_id=invite.id,
        payload={"kind": invite.kind, "count": payload.count, "label": invite.label},
        request=request,
    )
    db.commit()
    db.refresh(invite)
    return envelope(invite_detail(db, request, invite))


@admin_router.get("/signup-invites", response_model=Envelope[list[SignupInviteOut]])
def list_invites(
    _admin: Annotated[CurrentUser, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    invites = db.execute(
        select(SignupInvite).order_by(SignupInvite.created_at.desc(), SignupInvite.id.desc())
    ).scalars().all()
    return envelope([SignupInviteOut(**_invite_out(i)) for i in invites])


@admin_router.get("/signup-invites/{invite_id}", response_model=Envelope[SignupInviteDetail])
def get_invite(
    invite_id: int,
    request: Request,
    _admin: Annotated[CurrentUser, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    return envelope(invite_detail(db, request, _load_invite(db, invite_id)))


@admin_router.post("/signup-invites/{invite_id}/revoke", response_model=Envelope[SignupInviteOut])
def revoke_invite(
    invite_id: int,
    request: Request,
    admin_user: Annotated[CurrentUser, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    invite = _load_invite(db, invite_id)
    signup.revoke_invite(db, invite)
    audit.write(
        db,
        action="signup.invite.revoked",
        actor_user_id=admin_user.id,
        target_type="signup_invite",
        target_id=invite.id,
        request=request,
    )
    db.commit()
    return envelope(SignupInviteOut(**_invite_out(invite)))


@admin_router.post("/signup-codes/{code_id}/revoke", response_model=Envelope[SignupCodeOut])
def revoke_code(
    code_id: int,
    request: Request,
    admin_user: Annotated[CurrentUser, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    code = db.get(SignupCode, code_id)
    if code is None:
        raise NotFound("signup_code", "Code nicht gefunden.")
    signup.revoke_code(db, code)
    audit.write(
        db,
        action="signup.code.revoked",
        actor_user_id=admin_user.id,
        target_type="signup_code",
        target_id=code.id,
        request=request,
    )
    db.commit()
    return envelope(
        SignupCodeOut(
            id=code.id,
            prefix=code.prefix,
            max_uses=code.max_uses,
            used_count=code.used_count,
            status=signup.code_status(code, code.invite),
        )
    )


@admin_router.get("/signup-codes/{code_id}/qr.png")
def code_qr(
    code_id: int,
    request: Request,
    _admin: Annotated[CurrentUser, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    code = db.get(SignupCode, code_id)
    if code is None:
        raise NotFound("signup_code", "Code nicht gefunden.")
    img = qrcode.make(join_url(db, request, signup.plain_of(code)), border=2)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return StreamingResponse(
        buf, media_type="image/png", headers={"Cache-Control": "private, no-store"}
    )
