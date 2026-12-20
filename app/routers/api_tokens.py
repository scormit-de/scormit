"""API-Tokens (`/api/v1/api-tokens`) — Klartext einmalig, danach SHA-Hash.

Self-Service („Eigentum"): jeder eingeloggte User sieht und
verwaltet **nur seine eigenen** Tokens. Scope-Auswahl wird gegen
``ROLE_SCOPES[user.role]`` validiert; Wildcard ``*`` ist nur
für Legacy-Migrations-Tokens reserviert und wird hier nicht akzeptiert.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import CurrentUser, require_browser_session
from ..exceptions import AppError, NotFound, ValidationError
from ..models import ApiToken
from ..schemas import Envelope, envelope
from ..schemas.api_token import ApiTokenCreate, ApiTokenIssued, ApiTokenOut
from ..services import api_tokens as svc
from ..services import audit
from ..services import role_scopes as role_scopes_service
from ..services import mfa as mfa_service
from ..services import scopes as scope_catalog
from ..services import settings as settings_repo

router = APIRouter(prefix="/api/v1/api-tokens", tags=["api_tokens"])

# Kleinste und größte erlaubte Laufzeit.
TTL_DEFAULT_KEY = "api_token_default_ttl_days"
TTL_DEFAULT_FALLBACK = 365
TTL_MIN = 1
TTL_MAX = 3650


@router.get("", response_model=Envelope[list[ApiTokenOut]])
def list_tokens(
    user: Annotated[CurrentUser, Depends(require_browser_session)],
    db: Annotated[Session, Depends(get_db)],
):
    rows = db.execute(
        select(ApiToken)
        # OAuth-Verbindungen stehen unter „Verbundene Apps“ (routers/oauth.py).
        .where(ApiToken.user_id == user.id, ApiToken.oauth_client_id.is_(None))
        .order_by(ApiToken.created_at.desc())
    ).scalars().all()
    return envelope([ApiTokenOut.model_validate(r) for r in rows])


@router.post("", response_model=Envelope[ApiTokenIssued], status_code=201)
def create_token(
    payload: ApiTokenCreate,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_browser_session)],
    db: Annotated[Session, Depends(get_db)],
):
    """Erzeuge ein neues Token mit konkreten Scopes.

    Scope-Validierung:
    - Jeder gewählte Scope muss laut Role-Matrix dem User zustehen.
    - Wildcard ``*`` ist nur für Legacy-Migration; UI darf ihn nicht
      anbieten (Pydantic-Validator im Schema schließt ihn aus).
    - Instanzweit abgeschaltet (``api_tokens_enabled``) → 403.
    """
    svc.ensure_enabled(db)
    role_grants = role_scopes_service.load_for_role(db, user.user.role)
    requested = set(payload.scopes)
    forbidden = requested - role_grants
    if forbidden:
        raise ValidationError(
            "Diese Scopes stehen deiner Rolle nicht zu: " + ", ".join(sorted(forbidden)),
            field="scopes",
        )

    # Admin-Scopes per Token (F4): nur mit 2FA und höchstens
    # ``admin_token_max_days`` Tage gültig.
    admin_scopes = requested & scope_catalog.admin_only_scopes()
    if admin_scopes:
        if mfa_service.confirmed_totp(db, user.id) is None:
            raise AppError(
                403,
                "MFA_ENROLMENT_REQUIRED",
                "Tokens mit Admin-Rechten setzen eine eingerichtete Zwei-Faktor-"
                "Anmeldung voraus. Bitte zuerst im Profil einrichten.",
            )
        max_days = int(settings_repo.get_scalar(db, "admin_token_max_days", 30) or 30)
        if payload.expires_in_days is None or payload.expires_in_days > max_days:
            raise ValidationError(
                f"Tokens mit Admin-Rechten gelten höchstens {max_days} Tage.",
                field="expires_in_days",
            )

    # expires_in_days -> expires_at (oder NULL für „unbegrenzt").
    expires_at: datetime | None = None
    if payload.expires_in_days is not None:
        expires_at = datetime.now(timezone.utc) + timedelta(days=payload.expires_in_days)

    row, plaintext = svc.create(
        db,
        user_id=user.id,
        name=payload.name.strip(),
        scopes=sorted(requested),
        expires_at=expires_at,
    )
    audit.write(
        db,
        action="token.created",
        actor_user_id=user.id,
        target_type="api_token",
        target_id=row.id,
        payload={
            "name": row.name,
            "scopes": row.scopes,
            "prefix": row.prefix,
            "expires_at": row.expires_at.isoformat() if row.expires_at else None,
        },
        request=request,
    )
    db.commit()
    db.refresh(row)
    return envelope(
        ApiTokenIssued(
            id=row.id,
            name=row.name,
            prefix=row.prefix,
            scopes=row.scopes,
            use_count=row.use_count,
            expires_at=row.expires_at,
            last_used_at=row.last_used_at,
            revoked_at=row.revoked_at,
            created_at=row.created_at,
            token=plaintext,
        )
    )


@router.post("/{tid}/revoke", status_code=204)
def revoke_token(
    tid: int,
    request: Request,
    user: Annotated[CurrentUser, Depends(require_browser_session)],
    db: Annotated[Session, Depends(get_db)],
):
    if not svc.revoke(db, tid, user.id):
        raise NotFound("api_token", "API-Token nicht gefunden.")
    audit.write(
        db,
        action="token.revoked",
        actor_user_id=user.id,
        target_type="api_token",
        target_id=tid,
        payload={"by": "self"},
        request=request,
    )
    db.commit()
    return Response(status_code=204)


@router.get("/defaults", response_model=Envelope[dict])
def get_form_defaults(
    user: Annotated[CurrentUser, Depends(require_browser_session)],
    db: Annotated[Session, Depends(get_db)],
):
    """Default-Werte für die Create-Form (TTL aus app_settings)."""
    default_ttl = int(
        settings_repo.get_scalar(db, TTL_DEFAULT_KEY, TTL_DEFAULT_FALLBACK)
    )
    if default_ttl < TTL_MIN or default_ttl > TTL_MAX:
        default_ttl = TTL_DEFAULT_FALLBACK
    return envelope({"default_ttl_days": default_ttl})
