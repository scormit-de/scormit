"""Admin-API (`/api/v1/admin/...`) — Nutzerverwaltung, Audit, Einstellungen.

Übernommen aus HTML-Share (docs/herkunft.md) und auf Scormit zugeschnitten.

Rollen (F3): ``admin`` verwaltet Nutzer:innen und liest das Audit-Log;
Systemeinstellungen, IServ, H5P-Bibliotheken, MCP und Partner gehören dem
``superadmin``. Admin-Aktionen per API-Token sind erlaubt (F4), wenn der
Scope passt und das Konto 2FA hat; die Laufzeit-Grenze des Tokens (höchstens
``admin_token_max_days``) erzwingt das Anlegen des Tokens.

Pflicht-Garantien (Service-Layer-Checks, kein UI-Disable):
- Mindestens 1 aktiver Superadmin (Break-Glass)
- Admins können Superadmin-Konten weder ändern noch anlegen
- Self-Aktion-Schutz (eigenes Konto nicht deaktivieren/löschen)
- System-User (``is_system=True``) werden in Listen ausgefiltert
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated, Literal, Optional

from fastapi import APIRouter, Depends, File, Query, Request, Response, UploadFile
from sqlalchemy import and_, func, not_, or_, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..deps import CurrentUser, ensure_scope, get_current_user
from ..exceptions import AppError, Conflict, Forbidden, NotFound, ValidationError
from ..models import AuditLog, Course, CourseVersion, SignupCode, User
from ..schemas import Envelope, ListEnvelope, envelope, page_meta
from ..schemas.admin import (
    AdminStats,
    AppSettingsOut,
    AppSettingsUpdate,
    AuditLogOut,
    IservTestResult,
)
from ..schemas.legal import TermsAdminOut, TermsAdminUpdate
from ..schemas.maintenance import MaintenanceBannerIn, MaintenanceBannerOut
from ..schemas.setup import MailTestResult
from ..schemas.user import (
    AdminUserCreate,
    AdminUserOut,
    AdminUserUpdate,
    InviteIssued,
    ResetIssued,
    UserOut,
)
from ..services import (
    audit,
    branding,
    hosts,
    iserv as iserv_service,
    legal,
    mail,
    mfa,
    oidc,
    settings as settings_repo,
    tokens as user_tokens,
)
from ..services.crypto import hash_password

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


# --- Zugriff ---------------------------------------------------------------

def _admin_access(scope: str, *, superadmin: bool = False):
    """Dependency: Admin-Rolle + Scope; Browser mit 2FA-Prüfung, Token nach F4.

    - Browser-Sitzung: Rolle admin/superadmin, Step-up-2FA nach Richtlinie
      (``mfa.enforce``).
    - API-Token: Scope muss wirksam sein (Bounded by Role), und das Konto
      braucht eine bestätigte Zwei-Faktor-Anmeldung.
    """

    def _dep(
        request: Request,
        user: Annotated[CurrentUser, Depends(get_current_user)],
        db: Annotated[Session, Depends(get_db)],
    ) -> CurrentUser:
        if not user.is_admin:
            raise Forbidden("Diese Aktion ist Administrator:innen vorbehalten.")
        if superadmin and not user.is_superadmin:
            raise Forbidden("Diese Aktion ist dem Superadmin vorbehalten.")
        if user.auth_method == "session":
            mfa.enforce(db, user.user, user.session_token)
        elif mfa.confirmed_totp(db, user.id) is None:
            raise AppError(
                403,
                "MFA_ENROLMENT_REQUIRED",
                "Admin-Aktionen per API-Token setzen eine eingerichtete "
                "Zwei-Faktor-Anmeldung voraus. Bitte im Profil einrichten.",
            )
        ensure_scope(db, user, scope, request)
        return user

    return _dep


require_users_admin = _admin_access("users:admin")
require_audit_read = _admin_access("audit:read")
require_settings_admin = _admin_access("settings:admin", superadmin=True)
# Name aus dem übernommenen Code: Nutzerverwaltung.
require_admin = require_users_admin


# --- helpers ---------------------------------------------------------------

def _active_superadmin_count(db: Session, exclude_id: int | None = None) -> int:
    q = select(func.count(User.id)).where(
        User.role == "superadmin",
        User.is_active.is_(True),
        User.deleted_at.is_(None),
    )
    if exclude_id is not None:
        q = q.where(User.id != exclude_id)
    return int(db.execute(q).scalar_one())


def _ensure_admin_safety(db: Session, target: User, change: dict) -> None:
    """Es bleibt immer mindestens ein aktiver Superadmin (Break-Glass)."""
    if target.role != "superadmin":
        return
    leaves = (
        (change.get("role") and change["role"] != "superadmin")
        or change.get("is_active") is False
        or change.get("delete")
    )
    if leaves and _active_superadmin_count(db, exclude_id=target.id) < 1:
        raise Conflict(
            "LAST_ADMIN",
            "Mindestens ein aktiver Superadmin muss erhalten bleiben.",
        )


def _ensure_may_manage(actor: CurrentUser, target: User | None, new_role: str | None = None) -> None:
    """Admins dürfen Superadmin-Konten nicht ändern und niemanden dazu machen."""
    if actor.is_superadmin:
        return
    if (target is not None and target.role == "superadmin") or new_role == "superadmin":
        raise Forbidden("Superadmin-Konten verwaltet nur der Superadmin.")


def _ensure_not_self(actor: CurrentUser, target_id: int, action: str) -> None:
    if actor.id == target_id:
        raise Conflict(
            "SELF_ACTION_BLOCKED",
            f"Du kannst dein eigenes Konto nicht {action}.",
        )


def _load_user(db: Session, uid: int) -> User:
    user = db.get(User, uid)
    if user is None:
        raise NotFound("user", "User nicht gefunden.")
    return user


def _admin_user_out(db: Session, users: list[User]) -> list[AdminUserOut]:
    """Listenelemente mit Zwei-Faktor-Stand (eine Abfrage für alle)."""
    enabled = mfa.enabled_user_ids(db, [u.id for u in users])
    out = []
    for u in users:
        item = AdminUserOut.model_validate(u)
        item.mfa_enabled = u.id in enabled
        item.mfa_required = bool(u.mfa_required)
        out.append(item)
    return out


def _public_base(db: Session, request: Request) -> str:
    share_host = settings_repo.get_scalar(db, "share_host")
    if share_host:
        return f"https://{share_host}"
    return str(request.base_url).rstrip("/")


# --- users -----------------------------------------------------------------

@router.get("/users", response_model=ListEnvelope[list[AdminUserOut]])
def list_users(
    _admin: Annotated[CurrentUser, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    status: Annotated[
        Literal["all", "active", "inactive", "pending", "credentialless", "deleted"], Query()
    ] = "all",
    signup_invite_id: Annotated[int | None, Query()] = None,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    clauses = [User.is_system.is_(False)]
    no_credentials = and_(User.password_hash.is_(None), User.iserv_uuid.is_(None))
    if status == "active":
        clauses += [
            User.is_active.is_(True),
            User.deleted_at.is_(None),
            or_(not_(no_credentials), User.signup_code_id.is_not(None)),
        ]
    elif status == "inactive":
        clauses += [User.is_active.is_(False), User.deleted_at.is_(None)]
    elif status == "pending":
        clauses += [no_credentials, User.signup_code_id.is_(None), User.deleted_at.is_(None)]
    elif status == "credentialless":
        clauses += [no_credentials, User.signup_code_id.is_not(None), User.deleted_at.is_(None)]
    elif status == "deleted":
        clauses += [User.deleted_at.is_not(None)]
    if signup_invite_id is not None:
        clauses.append(
            User.signup_code_id.in_(
                select(SignupCode.id).where(SignupCode.invite_id == signup_invite_id)
            )
        )

    total = db.execute(
        select(func.count()).select_from(
            select(User.id).where(and_(*clauses)).subquery()
        )
    ).scalar_one()
    rows = db.execute(
        select(User).where(and_(*clauses)).order_by(User.created_at.desc()).limit(limit).offset(offset)
    ).scalars().all()
    return ListEnvelope(
        data=_admin_user_out(db, list(rows)),
        meta=page_meta(total=total, limit=limit, offset=offset),
    )


@router.post("/users", response_model=Envelope[InviteIssued], status_code=201)
async def create_user(
    payload: AdminUserCreate,
    request: Request,
    admin_user: Annotated[CurrentUser, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    """Lege einen neuen User an. Zwei Modi."""
    _ensure_may_manage(admin_user, None, payload.role)
    email_lc = payload.email.lower()
    first_name = payload.first_name.strip()
    last_name = payload.last_name.strip()

    # Email darf unter aktiven Usern noch nicht vergeben sein.
    existing = db.execute(
        select(User.id).where(
            func.lower(User.email) == email_lc,
            User.deleted_at.is_(None),
        )
    ).first()
    if existing:
        raise Conflict("USER_TAKEN", "E-Mail bereits vergeben.")

    if payload.mode == "initial" and not payload.initial_password:
        raise ValidationError(
            "Initial-Passwort erforderlich.", field="initial_password"
        )

    user = User(
        email=payload.email,
        first_name=first_name,
        last_name=last_name,
        password_hash=hash_password(payload.initial_password) if payload.mode == "initial" else None,
        role=payload.role,
        is_active=True,
        must_change_pw=payload.mode == "initial",
        invited_by=admin_user.id,
    )
    db.add(user)
    db.flush()

    audit.write(
        db,
        action="user.created",
        actor_user_id=admin_user.id,
        target_type="user",
        target_id=user.id,
        payload={"email": user.email, "role": user.role, "mode": payload.mode},
        request=request,
    )

    invite_link: str | None = None
    mail_sent = False
    expires_at = datetime.now(timezone.utc)

    if payload.mode == "invite":
        plain, expires_at = user_tokens.issue(
            db, user_id=user.id, kind="invite", created_by=admin_user.id
        )
        base = _public_base(db, request)
        url = f"{base}/auth/invite/{plain}"
        audit.write(
            db,
            action="token.invite.issued",
            actor_user_id=admin_user.id,
            target_type="user",
            target_id=user.id,
            request=request,
        )
        # Mailversand mit Fallback — bei Fehlern Link im UI anzeigen.
        try:
            await mail.send_invite(
                db, recipient=user.email, first_name=user.first_name, invite_url=url
            )
            mail_sent = True
        except mail.MailNotConfigured:
            invite_link = url
        except Exception:
            invite_link = url

    db.commit()
    db.refresh(user)
    return envelope(
        InviteIssued(
            user=UserOut.model_validate(user),
            mail_sent=mail_sent,
            invite_link=invite_link,
            expires_at=expires_at,
        )
    )


@router.put("/users/{uid}", response_model=Envelope[AdminUserOut])
def update_user(
    uid: int,
    payload: AdminUserUpdate,
    request: Request,
    admin_user: Annotated[CurrentUser, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    target = _load_user(db, uid)
    _ensure_may_manage(admin_user, target, payload.role)
    changes: dict = {}
    profile_fields_changed: list[str] = []

    if payload.first_name is not None:
        new_first = payload.first_name.strip()
        if new_first != target.first_name:
            target.first_name = new_first
            profile_fields_changed.append("first_name")
    if payload.last_name is not None:
        new_last = payload.last_name.strip()
        if new_last != target.last_name:
            target.last_name = new_last
            profile_fields_changed.append("last_name")
    if payload.email is not None:
        new_email_lc = payload.email.lower()
        if new_email_lc != (target.email or "").lower():
            # Duplikat-Check unter aktiven Usern (case-insensitive)
            conflict = db.execute(
                select(User.id).where(
                    func.lower(User.email) == new_email_lc,
                    User.deleted_at.is_(None),
                    User.id != target.id,
                )
            ).first()
            if conflict:
                raise Conflict(
                    "EMAIL_TAKEN", "Diese E-Mail ist bereits vergeben.", field="email"
                )
            changes["email"] = (target.email, payload.email)
            target.email = payload.email
    if payload.role is not None and payload.role != target.role:
        _ensure_admin_safety(db, target, {"role": payload.role})
        changes["role"] = (target.role, payload.role)
        target.role = payload.role
    if payload.is_active is not None and payload.is_active != target.is_active:
        if not payload.is_active:
            _ensure_not_self(admin_user, target.id, "deaktivieren")
            _ensure_admin_safety(db, target, {"is_active": False})
        changes["is_active"] = (target.is_active, payload.is_active)
        target.is_active = payload.is_active
    if payload.must_change_pw is not None:
        target.must_change_pw = payload.must_change_pw
        changes["must_change_pw"] = payload.must_change_pw
    if payload.mfa_required is not None and payload.mfa_required != target.mfa_required:
        # Pflicht fürs eigene Konto nur, wenn man selbst eingerichtet und
        # bestätigt hat — sonst sperrt man sich mit dem nächsten Klick aus.
        if payload.mfa_required:
            mfa.ensure_policy_on(db)
        if payload.mfa_required and target.id == admin_user.id:
            mfa.ensure_self_ready(db, admin_user.user, admin_user.session_token)
        changes["mfa_required"] = payload.mfa_required
        target.mfa_required = payload.mfa_required

    if profile_fields_changed:
        audit.write(
            db,
            action="user.profile_updated",
            actor_user_id=admin_user.id,
            target_type="user",
            target_id=target.id,
            payload={"by_admin": True, "changes": profile_fields_changed},
            request=request,
        )
    if "email" in changes:
        audit.write(
            db,
            action="user.email_changed",
            actor_user_id=admin_user.id,
            target_type="user",
            target_id=target.id,
            payload={
                "old": changes["email"][0].lower(),
                "new": changes["email"][1].lower(),
            },
            request=request,
        )
    if "role" in changes:
        audit.write(
            db,
            action="user.role_changed",
            actor_user_id=admin_user.id,
            target_type="user",
            target_id=target.id,
            payload={"old": changes["role"][0], "new": changes["role"][1]},
            request=request,
        )
    if "is_active" in changes:
        action = "user.deactivated" if not changes["is_active"][1] else "user.activated"
        audit.write(
            db,
            action=action,
            actor_user_id=admin_user.id,
            target_type="user",
            target_id=target.id,
            request=request,
        )
    if "mfa_required" in changes:
        audit.write(
            db,
            action="user.2fa.required_changed",
            actor_user_id=admin_user.id,
            target_type="user",
            target_id=target.id,
            payload={"required": changes["mfa_required"]},
            request=request,
        )
    db.commit()
    db.refresh(target)
    return envelope(_admin_user_out(db, [target])[0])


@router.delete("/users/{uid}/2fa", status_code=204)
def reset_user_2fa(
    uid: int,
    request: Request,
    admin_user: Annotated[CurrentUser, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    """Zwei-Faktor-Anmeldung eines anderen Kontos zurücksetzen.

    Löscht Secret und Wiederherstellungscodes und hebt die Bestätigung
    aller Sitzungen des Kontos auf. Fürs eigene Konto gesperrt (409) — dafür
    gibt es „Abschalten“ im Profil bzw. den Notzugang per CLI.
    """
    if admin_user.id == uid:
        raise Conflict(
            "SELF_ACTION_BLOCKED",
            "Die eigene Zwei-Faktor-Anmeldung lässt sich hier nicht zurücksetzen. "
            "Abschalten geht im Profil.",
        )
    target = _load_user(db, uid)
    _ensure_may_manage(admin_user, target)
    if mfa.remove(db, target.id):
        audit.write(
            db,
            action="user.2fa.reset",
            actor_user_id=admin_user.id,
            target_type="user",
            target_id=target.id,
            payload={"via": "admin"},
            request=request,
        )
    db.commit()
    return Response(status_code=204)


@router.post("/users/{uid}/reset", response_model=Envelope[ResetIssued])
async def reset_password(
    uid: int,
    request: Request,
    admin_user: Annotated[CurrentUser, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    target = _load_user(db, uid)
    _ensure_may_manage(admin_user, target)
    if target.deleted_at is not None:
        raise NotFound("user", "User nicht gefunden.")
    plain, expires_at = user_tokens.issue(
        db, user_id=target.id, kind="password_reset", created_by=admin_user.id
    )
    audit.write(
        db,
        action="token.reset.issued",
        actor_user_id=admin_user.id,
        target_type="user",
        target_id=target.id,
        request=request,
    )

    base = _public_base(db, request)
    url = f"{base}/auth/reset/{plain}"
    mail_sent = False
    reset_link: str | None = None
    reset_qr: str | None = None
    if not target.email:
        # Konto ohne Zugangsdaten (ADR 0006): Link nur zum Weitergeben, als
        # Anzeige/QR im Admin-UI — es gibt keine Adresse für eine Mail.
        import base64
        import io

        import qrcode

        reset_link = url
        buf = io.BytesIO()
        qrcode.make(url, border=2).save(buf, format="PNG")
        reset_qr = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    else:
        try:
            await mail.send_reset(
                db, recipient=target.email, first_name=target.first_name, reset_url=url
            )
            mail_sent = True
        except mail.MailNotConfigured:
            reset_link = url
        except Exception:
            reset_link = url

    db.commit()
    return envelope(
        ResetIssued(
            mail_sent=mail_sent, reset_link=reset_link, reset_qr=reset_qr, expires_at=expires_at
        )
    )


@router.post("/users/{uid}/invite/resend", response_model=Envelope[InviteIssued])
async def resend_invite(
    uid: int,
    request: Request,
    admin_user: Annotated[CurrentUser, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    target = _load_user(db, uid)
    if target.password_hash is not None or target.signup_code_id is not None:
        raise Conflict(
            "ALREADY_ACTIVATED",
            "Dieser User hat sein Konto bereits aktiviert.",
        )
    plain, expires_at = user_tokens.issue(
        db, user_id=target.id, kind="invite", created_by=admin_user.id
    )
    audit.write(
        db,
        action="token.invite.issued",
        actor_user_id=admin_user.id,
        target_type="user",
        target_id=target.id,
        payload={"resent": True},
        request=request,
    )
    base = _public_base(db, request)
    url = f"{base}/auth/invite/{plain}"
    mail_sent = False
    invite_link: str | None = None
    try:
        await mail.send_invite(
            db, recipient=target.email, first_name=target.first_name, invite_url=url
        )
        mail_sent = True
    except mail.MailNotConfigured:
        invite_link = url
    except Exception:
        invite_link = url

    db.commit()
    return envelope(
        InviteIssued(
            user=UserOut.model_validate(target),
            mail_sent=mail_sent,
            invite_link=invite_link,
            expires_at=expires_at,
        )
    )


@router.delete("/users/{uid}", status_code=204)
def delete_user(
    uid: int,
    request: Request,
    admin_user: Annotated[CurrentUser, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    target = _load_user(db, uid)
    _ensure_may_manage(admin_user, target)
    _ensure_not_self(admin_user, target.id, "löschen")
    _ensure_admin_safety(db, target, {"delete": True})
    target.deleted_at = datetime.now(timezone.utc)
    target.is_active = False
    audit.write(
        db,
        action="user.deleted",
        actor_user_id=admin_user.id,
        target_type="user",
        target_id=target.id,
        request=request,
    )
    db.commit()
    return Response(status_code=204)


@router.delete("/users/{uid}/iserv", status_code=204)
def unlink_user_iserv(
    uid: int,
    request: Request,
    admin_user: Annotated[CurrentUser, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    """Fremde IServ-Verknüpfung lösen (HTMLShare ADR 0003).

    Gedacht für den Fall, dass eine Verknüpfung am falschen Konto hängt.
    Die Aussperr-Prüfung gilt auch hier: Ein Konto ohne Passwort verliert
    mit der Verknüpfung seinen einzigen Zugang — dann erst einen
    Passwort-Reset auslösen.
    """
    target = _load_user(db, uid)
    _ensure_may_manage(admin_user, target)
    if not target.is_iserv_linked:
        return Response(status_code=204)
    if not iserv_service.can_unlink(target):
        raise Conflict(
            "ISERV_UNLINK_LOCKOUT",
            "Dieses Konto hat kein Passwort — ohne die IServ-Verknüpfung "
            "käme niemand mehr hinein. Bitte zuerst einen Passwort-Reset "
            "auslösen.",
        )
    iserv_service.unlink(target)
    audit.write(
        db,
        action="user.iserv.unlinked",
        actor_user_id=admin_user.id,
        target_type="user",
        target_id=target.id,
        payload={"by_admin": True},
        request=request,
    )
    db.commit()
    return Response(status_code=204)


# --- audit + stats ---------------------------------------------------------

@router.get("/users/{uid}/audit", response_model=Envelope[list[AuditLogOut]])
def user_audit(
    uid: int,
    _admin: Annotated[CurrentUser, Depends(require_audit_read)],
    db: Annotated[Session, Depends(get_db)],
    limit: int = Query(20, ge=1, le=200),
):
    rows = db.execute(
        select(AuditLog).where(
            or_(AuditLog.actor_user_id == uid, AuditLog.target_id == uid)
        ).order_by(AuditLog.occurred_at.desc()).limit(limit)
    ).scalars().all()
    return envelope([AuditLogOut.model_validate(r) for r in rows])


@router.get("/audit-log", response_model=ListEnvelope[list[AuditLogOut]])
def audit_log(
    _admin: Annotated[CurrentUser, Depends(require_audit_read)],
    db: Annotated[Session, Depends(get_db)],
    action: Optional[str] = Query(None),
    actor: Optional[int] = Query(None),
    target_type: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    clauses = []
    if action:
        clauses.append(AuditLog.action == action)
    if actor:
        clauses.append(AuditLog.actor_user_id == actor)
    if target_type:
        clauses.append(AuditLog.target_type == target_type)
    base = select(AuditLog)
    if clauses:
        base = base.where(and_(*clauses))
    total = db.execute(
        select(func.count()).select_from(base.subquery())
    ).scalar_one()
    rows = db.execute(
        base.order_by(AuditLog.occurred_at.desc()).limit(limit).offset(offset)
    ).scalars().all()
    return ListEnvelope(
        data=[AuditLogOut.model_validate(r) for r in rows],
        meta=page_meta(total=total, limit=limit, offset=offset),
    )


@router.get("/stats", response_model=Envelope[AdminStats])
def stats(
    _admin: Annotated[CurrentUser, Depends(require_users_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    user_count = db.execute(
        select(func.count(User.id)).where(User.deleted_at.is_(None), User.is_system.is_(False))
    ).scalar_one()
    course_count = db.execute(
        select(func.count(Course.id)).where(Course.deleted_at.is_(None))
    ).scalar_one()
    version_count = db.execute(select(func.count(CourseVersion.id))).scalar_one()
    return envelope(
        AdminStats(user_count=user_count, course_count=course_count, version_count=version_count)
    )


# --- settings ---------------------------------------------------------------
# Logik aus HTML-Share übernommen (leere Felder = unverändert, Mail- und
# IServ-Prüfungen, Audit), um die Scormit-Schalter erweitert.

def _settings_out(db: Session, request: Request, user: CurrentUser) -> AppSettingsOut:
    keys = [
        "share_host", "app_name", "theme_color", "mail_host", "mail_port", "mail_user",
        "mail_from", "mail_starttls", "user_token_invite_ttl_hours", "user_token_reset_ttl_hours",
        "api_token_default_ttl_days", "setup_complete", "iserv_enabled", "iserv_issuer",
        "iserv_client_id", "iserv_autocreate", "iserv_teacher_markers", "local_login_enabled",
        "signup_codes_enabled", "imprint_text", "privacy_text", "audit_retention_days",
        "api_tokens_enabled", "admin_token_max_days", "mcp_enabled", "h5p_enabled",
        "h5p_allowed_types", "export_formats", "media_max_mb", "media_av_max_mb", "media_convert_enabled", "backups_enabled", "backup_auto_enabled", "backup_max_mb",
        "backup_max_per_day", "backup_retention_days", "git_mirror_enabled",
        "git_remote_url", "htmlshare_url",
    ]
    v = {k: settings_repo.get_scalar(db, k) for k in keys}
    iserv_cfg = iserv_service.load_config(db)
    mail_values = mail.load_settings(db)
    return AppSettingsOut(
        share_host=v["share_host"] or "",
        app_name=v["app_name"] or "Scormit",
        theme_color=v["theme_color"] or "#0d6efd",
        mail_configured=mail.is_configured(mail_values),
        mail_host=v["mail_host"],
        mail_port=int(v["mail_port"]) if v["mail_port"] else None,
        mail_user=v["mail_user"],
        mail_from=v["mail_from"],
        mail_starttls=bool(v["mail_starttls"]) if v["mail_starttls"] is not None else True,
        mail_security=mail_values["security"],
        mail_auth=bool(mail_values["user"] and mail_values["password"]),
        user_token_invite_ttl_hours=int(v["user_token_invite_ttl_hours"] or 168),
        user_token_reset_ttl_hours=int(v["user_token_reset_ttl_hours"] or 168),
        api_token_default_ttl_days=int(v["api_token_default_ttl_days"] or 365),
        setup_complete=bool(v["setup_complete"]),
        iserv_enabled=bool(v["iserv_enabled"]),
        iserv_issuer=v["iserv_issuer"] or "",
        iserv_client_id=v["iserv_client_id"] or "",
        iserv_client_secret_set=bool(iserv_cfg.client_secret),
        iserv_autocreate=bool(v["iserv_autocreate"]),
        iserv_teacher_markers=v["iserv_teacher_markers"] or "lehrer,teacher,kollegium",
        iserv_configured=iserv_cfg.configured,
        iserv_redirect_uri=iserv_service.redirect_uri(db, request),
        iserv_scopes=oidc.SCOPE_STRING,
        local_login_enabled=bool(v["local_login_enabled"]),
        signup_codes_enabled=bool(v["signup_codes_enabled"]),
        admin_2fa_policy=mfa.policy(db),
        admin_2fa_window_minutes=mfa.window_minutes(db),
        admin_2fa_self_ready=mfa.is_self_verified(db, user.user, user.session_token),
        imprint_text=v["imprint_text"] or "",
        privacy_text=v["privacy_text"] or "",
        audit_retention_days=int(v["audit_retention_days"] or 0),
        api_tokens_enabled=bool(v["api_tokens_enabled"]),
        admin_token_max_days=int(v["admin_token_max_days"] or 30),
        mcp_enabled=bool(v["mcp_enabled"]),
        h5p_enabled=bool(v["h5p_enabled"]),
        h5p_available=bool(get_settings().h5p_service_token),
        h5p_allowed_types=list(v["h5p_allowed_types"] or []),
        export_formats=list(v["export_formats"] or []),
        media_max_mb=int(v["media_max_mb"] or 10),
        media_av_max_mb=int(v["media_av_max_mb"] or 100),
        media_convert_enabled=bool(v["media_convert_enabled"]),
        backups_enabled=bool(v["backups_enabled"]),
        backup_auto_enabled=bool(v["backup_auto_enabled"]),
        backup_max_mb=int(v["backup_max_mb"] or 500),
        backup_max_per_day=int(v["backup_max_per_day"] or 3),
        backup_retention_days=int(v["backup_retention_days"] or 7),
        git_mirror_enabled=bool(v["git_mirror_enabled"]),
        git_remote_url=v["git_remote_url"] or "",
        git_remote_token_set=bool(settings_repo.get_scalar(db, "git_remote_token")),
        git_push_status=settings_repo.get(db, "git_push_status", None) or None,
        htmlshare_url=v["htmlshare_url"] or "",
        htmlshare_partner_key_set=bool(settings_repo.get_scalar(db, "htmlshare_partner_key")),
    )


@router.get("/settings", response_model=Envelope[AppSettingsOut])
def get_settings_view(
    request: Request,
    admin_user: Annotated[CurrentUser, Depends(require_settings_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    """Alle Instanz-Einstellungen, Geheimnisse nur als „hinterlegt ja/nein“."""
    return envelope(_settings_out(db, request, admin_user))


# Felder, bei denen ein leerer String „unverändert lassen“ bedeutet.
_KEEP_IF_EMPTY = {
    "mail_host", "mail_user", "mail_from", "mail_password", "iserv_issuer", "iserv_client_id",
    "iserv_client_secret", "iserv_teacher_markers", "app_name", "git_remote_token",
    "htmlshare_partner_key",
}
_RANGES = {
    "user_token_invite_ttl_hours": (1, 24 * 30, "Invite-TTL muss zwischen 1 und 720 Stunden liegen."),
    "user_token_reset_ttl_hours": (1, 24 * 30, "Reset-TTL muss zwischen 1 und 720 Stunden liegen."),
    "api_token_default_ttl_days": (1, 3650, "API-Token-Default-TTL muss zwischen 1 und 3650 Tagen liegen."),
}


def _apply_settings(db: Session, request: Request, admin_user: CurrentUser, payload: AppSettingsUpdate) -> None:
    data = payload.model_dump(exclude_unset=True)
    confirm_host_mismatch = bool(data.pop("confirm_host_mismatch", None))
    mfa_changed = {
        k: data[k] for k in ("admin_2fa_policy", "admin_2fa_window_minutes") if data.get(k) is not None
    }
    if data.get("admin_2fa_policy") == "required" and mfa.policy(db) != "required":
        mfa.ensure_self_ready(db, admin_user.user, admin_user.session_token)
    if "share_host" in data:
        value = data["share_host"]
        if value is None or not str(value).strip():
            data.pop("share_host")
        else:
            data["share_host"] = hosts.normalize_host(str(value), "share_host")
            current = str(settings_repo.get_scalar(db, "share_host", "") or "").lower()
            if data["share_host"] != current:
                hosts.ensure_matches_request(request, data["share_host"], confirmed=confirm_host_mismatch)
    mail_auth = data.pop("mail_auth", None)
    if data.get("mail_security") is None and data.get("mail_starttls") is not None:
        data["mail_security"] = "starttls" if data["mail_starttls"] else "ssl"
    if data.get("mail_security") is not None:
        data["mail_starttls"] = data["mail_security"] == "starttls"
    if mail_auth is False:
        data.pop("mail_user", None)
        data.pop("mail_password", None)
    if data.get("h5p_allowed_types") is not None:
        bad = [t for t in data["h5p_allowed_types"] if not str(t).startswith("H5P.")]
        if bad:
            raise ValidationError(f"Unbekannter H5P-Typ: {bad[0]}", field="h5p_allowed_types")

    changed: list[str] = []
    for field, value in data.items():
        if value is None:
            continue
        if field in _KEEP_IF_EMPTY and isinstance(value, str) and value.strip() == "":
            continue
        if field in _RANGES:
            low, high, msg = _RANGES[field]
            if not (low <= int(value) <= high):
                raise ValidationError(msg, field=field)
        if field == "iserv_issuer":
            adresse = str(value).strip().rstrip("/")
            if not (adresse.startswith("https://") or adresse.startswith("http://localhost")):
                raise ValidationError(
                    "Die IServ-Adresse muss mit https:// beginnen, z. B. https://schule.example.org.",
                    field=field,
                )
            value = adresse
        if field == "audit_retention_days" and not (0 <= int(value) <= audit.RETENTION_MAX_DAYS):
            raise ValidationError(
                "Die Löschfrist muss zwischen 0 (nie löschen) und "
                f"{audit.RETENTION_MAX_DAYS} Tagen liegen.",
                field=field,
            )
        if field == "admin_2fa_window_minutes" and not (mfa.WINDOW_MIN <= int(value) <= mfa.WINDOW_MAX):
            raise ValidationError(
                f"Die Gültigkeit der Bestätigung muss zwischen {mfa.WINDOW_MIN} "
                f"und {mfa.WINDOW_MAX} Minuten liegen.",
                field=field,
            )
        if field in {"imprint_text", "privacy_text"}:
            value = str(value).strip()
        if field in {"iserv_client_id", "iserv_client_secret", "git_remote_url", "htmlshare_url"}:
            value = str(value).strip()
        settings_repo.set_value(db, field, value, actor_user_id=admin_user.id)
        changed.append(field)

    if mail_auth is False:
        settings_repo.delete(db, "mail_user")
        settings_repo.delete(db, "mail_password")
    if mail_auth is not None or any(k.startswith("mail_") for k in data):
        mail_values = mail.load_settings(db)
        if not mail.credentials_complete(mail_values["user"], mail_values["password"]):
            db.rollback()
            missing = "mail_password" if mail_values["user"] else "mail_user"
            raise ValidationError(
                "Benutzer und Passwort bitte entweder beide angeben oder „ohne Anmeldung“ wählen.",
                field=missing,
            )
        settings_repo.set_value(db, "mail_configured", mail.is_configured(mail_values), actor_user_id=admin_user.id)

    if mfa_changed:
        audit.write(db, action="settings.2fa.updated", actor_user_id=admin_user.id,
                    target_type="app", payload=mfa_changed, request=request)
    iserv_fields = [k for k in data if k.startswith("iserv_")]
    if iserv_fields:
        cfg = iserv_service.load_config(db)
        if cfg.enabled and not cfg.configured:
            db.rollback()
            raise ValidationError(
                "Die IServ-Anmeldung lässt sich erst einschalten, wenn die Zugangsdaten "
                "vollständig sind. Es fehlt noch: " + ", ".join(cfg.missing) + ".",
                field="iserv_enabled",
            )
        oidc.reset_cache()
        audit.write(db, action="settings.iserv.updated", actor_user_id=admin_user.id,
                    payload={"fields": iserv_fields}, request=None)
    if "local_login_enabled" in data or iserv_fields:
        # Ohne Passwort-Anmeldung bleibt Lehrkräften nur IServ: nicht abschalten,
        # solange die IServ-Anmeldung nicht eingeschaltet und vollständig ist.
        if not settings_repo.get_scalar(db, "local_login_enabled", True) and not iserv_service.load_config(db).login_available:
            db.rollback()
            raise ValidationError(
                "Die Anmeldung mit E-Mail und Passwort lässt sich für Lehrkräfte erst abschalten, "
                "wenn die Anmeldung über IServ eingeschaltet und vollständig eingerichtet ist.",
                field="local_login_enabled",
            )
    if changed:
        # Nur Schlüssel, nie Werte (Geheimnisse!).
        audit.write(db, action="settings.changed", actor_user_id=admin_user.id, target_type="app",
                    payload={"keys": sorted(changed), "via": admin_user.auth_method}, request=request)
    db.commit()


@router.patch("/settings", response_model=Envelope[AppSettingsOut])
def patch_settings(
    payload: AppSettingsUpdate,
    request: Request,
    admin_user: Annotated[CurrentUser, Depends(require_settings_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    """Teil-Update (Vertrag aus api/openapi.yaml); liefert die neuen Werte zurück."""
    _apply_settings(db, request, admin_user, payload)
    return envelope(_settings_out(db, request, admin_user))


@router.put("/settings", status_code=204, include_in_schema=False)
def put_settings(
    payload: AppSettingsUpdate,
    request: Request,
    admin_user: Annotated[CurrentUser, Depends(require_settings_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    """Wie ``PATCH``, Antwort 204 – so erwartet es die aus HTML-Share übernommene Oberfläche."""
    _apply_settings(db, request, admin_user, payload)
    return Response(status_code=204)


@router.post("/settings/icon", response_model=Envelope[dict])
async def upload_icon(
    request: Request,
    admin_user: Annotated[CurrentUser, Depends(require_settings_admin)],
    db: Annotated[Session, Depends(get_db)],
    file: UploadFile = File(...),
):
    """Lade ein eigenes Quell-PNG hoch; daraus werden die 4 PWA-Größen
    generiert und überleben Container-Rebuilds (im uploads-Volume)."""
    content = await file.read()
    if not content:
        raise ValidationError("Leere Datei.", field="file")
    written = branding.save_custom_icons(content)
    audit.write(
        db,
        action="branding.icon_uploaded",
        actor_user_id=admin_user.id,
        target_type="app",
        payload={"files": list(written.keys())},
        request=request,
    )
    db.commit()
    return envelope({"sizes": list(written.keys()), "has_custom": True})


@router.delete("/settings/icon", status_code=204)
def delete_custom_icon(
    request: Request,
    admin_user: Annotated[CurrentUser, Depends(require_settings_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    """Entfernt Custom-Icons; danach greifen die Build-Defaults wieder."""
    count = branding.clear_custom_icons()
    audit.write(
        db,
        action="branding.icon_removed",
        actor_user_id=admin_user.id,
        target_type="app",
        payload={"removed_count": count},
        request=request,
    )
    db.commit()
    return Response(status_code=204)


@router.post("/settings/mail-test", response_model=Envelope[MailTestResult])
async def mail_test(
    payload: dict,
    _admin: Annotated[CurrentUser, Depends(require_settings_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    """Sende eine Test-Mail mit den AKTUELL GESPEICHERTEN SMTP-Werten.

    Erfordert, dass die Settings vorher per PATCH gespeichert wurden — wir
    verwenden bewusst den DB-Stand und nicht die im Browser eingetippten
    aber noch nicht gespeicherten Werte (sonst könnte ein Test-Erfolg
    irreführen).
    """
    test_to = (payload.get("test_to") or "").strip()
    if not test_to or "@" not in test_to:
        raise ValidationError(
            "Bitte eine gültige Empfängeradresse eingeben.", field="test_to"
        )
    try:
        await mail.send_test(db, recipient=test_to)
        return envelope(MailTestResult(sent=True))
    except mail.MailNotConfigured:
        return envelope(
            MailTestResult(
                sent=False,
                error="SMTP-Daten unvollständig. Bitte erst alle Felder ausfüllen und speichern.",
            )
        )
    except mail.MailSendFailed as exc:
        return envelope(MailTestResult(sent=False, error=str(exc)))
    except Exception as exc:  # pragma: no cover — Fallback
        return envelope(MailTestResult(sent=False, error=f"Unerwarteter Fehler: {exc}"))


@router.post("/settings/iserv-test", response_model=Envelope[IservTestResult])
def iserv_test(
    _admin: Annotated[CurrentUser, Depends(require_settings_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    """Erreichbarkeit von IServ prüfen — ohne Anmeldeversuch.

    Geholt wird nur die Discovery. Ein echter Token-Austausch bräuchte einen
    Browser-Login, und den kann eine Prüfschaltfläche nicht leisten. Geprüft
    werden damit: Adresse erreichbar, Antwort ist eine gültige Discovery,
    JWKS-Endpunkt vorhanden, kritischer Scope angeboten.
    """
    cfg = iserv_service.load_config(db)
    oidc.reset_cache()
    ok, message, details = oidc.test_connection(cfg.issuer, cfg.missing)
    return envelope(
        IservTestResult(
            ok=ok,
            message=message,
            authorization_endpoint=details.get("authorization_endpoint"),
            userinfo_endpoint=details.get("userinfo_endpoint"),
            jwks_ok=bool(details.get("jwks_ok")),
            scope_warning=details.get("scope_warning"),
        )
    )




# --- legal / Nutzungsbedingungen -------------------------------------------

@router.get("/legal/terms", response_model=Envelope[TermsAdminOut])
def get_terms_admin(
    _admin: Annotated[CurrentUser, Depends(require_settings_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    """Aktuelle Nutzungsbedingungen für die Admin-Edit-Seite."""
    state = legal.get_current_terms(db)
    db.commit()  # falls Lazy-Seed gelaufen ist
    return envelope(
        TermsAdminOut(
            text=state.text,
            version=state.version,
            interval_days=state.interval_days,
            last_updated_at=state.last_updated_at,
            default_text=legal.default_terms_text(str(settings_repo.get_scalar(db, "app_name", "Scormit") or "Scormit")),
        )
    )


@router.put("/legal/terms", status_code=204)
def update_terms_admin(
    payload: TermsAdminUpdate,
    request: Request,
    admin_user: Annotated[CurrentUser, Depends(require_settings_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    """Setze Text und/oder Intervall.

    Bei ``trivial=True`` bleibt die Version unverändert — der Audit-Eintrag
    bekommt ``terms.updated_trivial``. Sonst wird die Version aus dem neuen
    Text berechnet; gleicht der neuen Hash dem alten (z. B. weil nur das
    Intervall geändert wurde), ist es ebenfalls eine Trivial-Aktion.
    """
    state = legal.get_current_terms(db)
    new_text = payload.text
    new_interval = payload.interval_days
    new_version = legal.compute_version(new_text)
    text_changed = new_text != state.text
    interval_changed = new_interval != state.interval_days

    if not text_changed and not interval_changed:
        # Idempotent — nichts zu tun, aber kein Fehler.
        db.commit()
        return Response(status_code=204)

    now = datetime.now(timezone.utc)
    settings_repo.set_value(
        db, "terms_interval_days", new_interval, actor_user_id=admin_user.id
    )
    if text_changed:
        settings_repo.set_value(
            db, "terms_text", new_text, actor_user_id=admin_user.id
        )
        settings_repo.set_value(
            db, "terms_last_updated_at", now.isoformat(), actor_user_id=admin_user.id
        )

    if payload.trivial and text_changed:
        # Version bleibt, kein Re-Trigger für User.
        audit.write(
            db,
            action="terms.updated_trivial",
            actor_user_id=admin_user.id,
            payload={
                "version": state.version,
                "old_text_length": len(state.text),
                "new_text_length": len(new_text),
                "interval_changed": interval_changed,
            },
            request=request,
        )
    elif text_changed and new_version != state.version:
        settings_repo.set_value(
            db, "terms_version", new_version, actor_user_id=admin_user.id
        )
        audit.write(
            db,
            action="terms.updated",
            actor_user_id=admin_user.id,
            payload={
                "old_version": state.version,
                "new_version": new_version,
                "interval_days": new_interval,
            },
            request=request,
        )
    else:
        # Nur Intervall geändert (oder Text wurde geändert, Hash blieb).
        audit.write(
            db,
            action="terms.updated_trivial",
            actor_user_id=admin_user.id,
            payload={
                "version": state.version,
                "old_text_length": len(state.text),
                "new_text_length": len(new_text),
                "interval_changed": interval_changed,
            },
            request=request,
        )

    db.commit()
    return Response(status_code=204)


# --- maintenance / Banner + Mail-Broadcast ---------------------------------

def _banner_active(start_at, end_at, now) -> bool:
    """Banner ist aktiv, wenn ``start_at <= now <= end_at``."""
    if start_at is None or end_at is None:
        return False
    return start_at <= now <= end_at


def _load_banner(db: Session) -> tuple[str, datetime | None, datetime | None]:
    """Lade Banner-Settings; gibt (text, start_at, end_at) zurück."""
    rows = settings_repo.get_many(
        db,
        [
            "maintenance_banner_text",
            "maintenance_banner_start",
            "maintenance_banner_end",
        ],
    )

    def _scalar(v):
        return v.get("v") if isinstance(v, dict) and "v" in v else v

    text = _scalar(rows.get("maintenance_banner_text")) or ""
    start_raw = _scalar(rows.get("maintenance_banner_start"))
    end_raw = _scalar(rows.get("maintenance_banner_end"))

    def _parse(raw):
        if not raw or not isinstance(raw, str):
            return None
        try:
            dt = datetime.fromisoformat(raw)
        except ValueError:
            return None
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt

    return text, _parse(start_raw), _parse(end_raw)


@router.get("/maintenance/banner", response_model=Envelope[MaintenanceBannerOut])
def get_banner(
    _admin: Annotated[CurrentUser, Depends(require_settings_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    text, start_at, end_at = _load_banner(db)
    now = datetime.now(timezone.utc)
    active = bool(text.strip()) and _banner_active(start_at, end_at, now)
    return envelope(
        MaintenanceBannerOut(
            text=text,
            start_at=start_at,
            end_at=end_at,
            active_now=active,
        )
    )


@router.put("/maintenance/banner", status_code=204)
def update_banner(
    payload: MaintenanceBannerIn,
    request: Request,
    admin_user: Annotated[CurrentUser, Depends(require_settings_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    """Setze oder lösche den Wartungs-Banner."""
    is_clear = not payload.text.strip()
    settings_repo.set_value(
        db, "maintenance_banner_text", payload.text.strip(),
        actor_user_id=admin_user.id,
    )
    settings_repo.set_value(
        db,
        "maintenance_banner_start",
        payload.start_at.isoformat() if payload.start_at else "",
        actor_user_id=admin_user.id,
    )
    settings_repo.set_value(
        db,
        "maintenance_banner_end",
        payload.end_at.isoformat() if payload.end_at else "",
        actor_user_id=admin_user.id,
    )
    audit.write(
        db,
        action="maintenance.banner_cleared" if is_clear else "maintenance.banner_updated",
        actor_user_id=admin_user.id,
        payload={
            "start_at": payload.start_at.isoformat() if payload.start_at else None,
            "end_at": payload.end_at.isoformat() if payload.end_at else None,
            "text_length": len(payload.text.strip()),
        },
        request=request,
    )
    db.commit()
    return Response(status_code=204)
