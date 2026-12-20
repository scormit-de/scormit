"""Role-Scope-Matrix-Schemata."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class ScopeInfo(BaseModel):
    """Ein Eintrag aus dem Code-Katalog (``services/scopes.SCOPES``)."""

    key: str           # z. B. "pages:read"
    label: str         # User-lesbar
    admin_only: bool   # darf nur an Admin-Rollen vergeben werden


class MatrixView(BaseModel):
    """Vollständige Sicht für das ``/admin/permissions``-UI."""

    roles: list[str]                                  # Rollen aus User.role-Constraint
    scopes: list[ScopeInfo]                           # Code-Katalog
    grants: dict[str, list[str]]                      # role -> [scope-keys]
    new_in_code: list[str]                            # Code-Scopes ohne DB-Eintrag
    orphans: list[str]                                # DB-Scopes ohne Code-Pendant


class RoleScopeUpdate(BaseModel):
    """Ein Toggle-Update aus dem Matrix-UI."""

    role: str = Field(..., min_length=1, max_length=40)
    scope: str = Field(..., min_length=1, max_length=80)
    granted: bool


class RoleScopeUpdateResult(BaseModel):
    """Antwort auf ein erfolgreiches Toggle."""

    role: str
    scope: str
    granted: bool
    affected_active_tokens: int                       # Für Confirm-Dialog
    changed_at: datetime
