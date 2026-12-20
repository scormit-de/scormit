"""Role-Scope-Matrix-API.

- ``GET /api/v1/scopes`` — Code-Katalog für die Token-Create-Form
  (rollenbasiert gefiltert).
- ``GET /api/v1/role-scopes`` — Matrix-View für das Admin-UI.
- ``PUT /api/v1/role-scopes`` — Toggle eines (role, scope)-Eintrags.
- ``DELETE /api/v1/role-scopes/orphans/{scope}`` — verwaisten Scope
  entfernen (nur für DB-Scopes ohne Code-Pendant).

Alle Endpoints sind ``cookie_only`` — die Matrix verwaltet
sich der Admin selbst im Browser, nicht per M2M-Token.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import CurrentUser, cookie_only, require_superadmin as require_admin
from ..schemas import Envelope, envelope
from ..schemas.role_scope import (
    MatrixView,
    RoleScopeUpdate,
    RoleScopeUpdateResult,
    ScopeInfo,
)
from ..services import audit
from ..services import role_scopes as svc
from ..services import scopes as scope_catalog

router = APIRouter(prefix="/api/v1", tags=["role_scopes"])


@router.get("/scopes", response_model=Envelope[list[ScopeInfo]])
def list_scopes(
    user: Annotated[CurrentUser, Depends(cookie_only)],
    db: Annotated[Session, Depends(get_db)],
):
    """Code-Katalog, gefiltert auf das, was der aktuellen Rolle laut Matrix zusteht.

    Die Token-Create-Form ruft das hier ab, um Checkboxen nur für
    erlaubte Scopes zu rendern.
    """
    granted = svc.load_for_role(db, user.user.role)
    items = [
        ScopeInfo(key=key, label=info["label"], admin_only=info["admin_only"])
        for key, info in scope_catalog.SCOPES.items()
        if key in granted
    ]
    return envelope(items)


@router.get("/role-scopes", response_model=Envelope[MatrixView])
def get_matrix(
    _admin: Annotated[CurrentUser, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    view = svc.list_matrix(db)
    return envelope(
        MatrixView(
            roles=view.roles,
            scopes=[
                ScopeInfo(
                    key=key,
                    label=scope_catalog.SCOPES[key]["label"],
                    admin_only=scope_catalog.SCOPES[key]["admin_only"],
                )
                for key in sorted(view.scopes_in_code)
            ],
            grants=view.grants,
            new_in_code=view.new_in_code,
            orphans=view.orphans,
        )
    )


@router.put("/role-scopes", response_model=Envelope[RoleScopeUpdateResult])
def toggle_grant(
    payload: RoleScopeUpdate,
    request: Request,
    admin: Annotated[CurrentUser, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    """Setze oder entferne einen (role, scope)-Eintrag.

    Die Garantien (Admin-Lock, admin_only-Lock, bekannte
    Werte) werden im Service-Layer durchgesetzt. Bei Erfolg wird
    ``permission.changed`` ins Audit-Log geschrieben.
    """
    result = svc.set_grant(
        db,
        role=payload.role,
        scope=payload.scope,
        granted=payload.granted,
        actor_user_id=admin.id,
    )
    audit.write(
        db,
        action="permission.changed",
        actor_user_id=admin.id,
        target_type="role_scope",
        target_id=None,
        payload={
            "role": result.role,
            "scope": result.scope,
            "granted": result.granted,
            "affected_active_tokens": result.affected_active_tokens,
        },
        request=request,
    )
    db.commit()
    return envelope(
        RoleScopeUpdateResult(
            role=result.role,
            scope=result.scope,
            granted=result.granted,
            affected_active_tokens=result.affected_active_tokens,
            changed_at=datetime.now(timezone.utc),
        )
    )


@router.delete("/role-scopes/orphans/{scope}", status_code=204)
def remove_orphan(
    scope: str,
    request: Request,
    admin: Annotated[CurrentUser, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    """Löscht alle (role, scope)-Einträge für einen verwaisten Scope."""
    deleted = svc.remove_orphan(db, scope)
    audit.write(
        db,
        action="permission.changed",
        actor_user_id=admin.id,
        target_type="role_scope",
        target_id=None,
        payload={"scope": scope, "removed_orphan": True, "rows_deleted": deleted},
        request=request,
    )
    db.commit()
    return Response(status_code=204)
