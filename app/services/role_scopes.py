"""Role-Scope-Matrix-Service.

Quelle der Wahrheit:
- **Code-Katalog** (``services/scopes.SCOPES``) — welche Scopes es **gibt**
- **DB-Tabelle ``role_scopes``** — welche Rolle welchen Scope **darf**

Verwendung:
- ``load_for_role(db, role)`` — set der gewährten Scopes (Auth-Layer)
- ``sync_code_to_db(db)`` — beim App-Start: neue Code-Scopes für superadmin
  einseeden, verwaiste DB-Scopes mit Banner-Hinweis stehen lassen
- ``seed_initial(db)`` — Erst-Befüllung wenn die Tabelle leer ist
- ``set_grant(db, role, scope, granted, actor)`` — Admin-UI-Toggle mit
  vier Garantien
- ``list_matrix(db)`` — Tabellen-Sicht für das Admin-UI
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..exceptions import AppError
from ..models import ApiToken, RoleScope, User
from . import scopes as scope_catalog

# In-Process-Cache der Role-Scope-Sets. Wird bei jedem Schreibzugriff via
# ``invalidate_cache()`` geleert; ein einziger uvicorn-Worker reicht im
# Homelab-Maßstab, ein verteilter Setup würde hier auf Pub/Sub umstellen.
_CACHE: dict[str, set[str]] = {}


def invalidate_cache() -> None:
    _CACHE.clear()


def load_for_role(db: Session, role: str) -> set[str]:
    """Set der gewährten Scopes für eine Rolle (mit Cache)."""
    if role in _CACHE:
        return _CACHE[role]
    rows = db.execute(
        select(RoleScope.scope).where(RoleScope.role == role)
    ).scalars().all()
    result = set(rows)
    _CACHE[role] = result
    return result


def _known_roles(db: Session) -> set[str]:
    """Rollen aus dem User-Check-Constraint, auch wenn aktuell keine User existieren."""
    # CHECK constraint listet ('superadmin','admin','teacher') in models.auth.User (F3).
    return {"superadmin", "admin", "teacher"}


def seed_initial(db: Session) -> None:
    """Erst-Befüllung der ``role_scopes``-Tabelle (idempotent).

    Wenn schon Einträge existieren: nichts tun.
    Sonst: Defaults aus ``scopes.default_scopes_for_role`` (F3).
    """
    existing = db.execute(select(RoleScope.role).limit(1)).first()
    if existing is not None:
        return
    for role in _known_roles(db):
        for scope in scope_catalog.default_scopes_for_role(role):
            db.add(RoleScope(role=role, scope=scope, granted_by=None))
    db.flush()
    invalidate_cache()


def sync_code_to_db(db: Session) -> "SyncReport":
    """Synchronisiere Code-Katalog mit ``role_scopes``-Tabelle.

    - **Neue Code-Scopes**, die in der DB fehlen: werden für ``superadmin``
      eingetragen (Superadmin behält Vollzugriff). Für andere Rollen:
      kein automatischer Eintrag — Admin entscheidet in der UI-Matrix.
      Auf nicht-admin-Rollen wird im UI ein „Neu — bitte prüfen"-Hinweis
      ausgegeben (basierend auf ``SyncReport.added_for_admin``).
    - **Verwaiste DB-Scopes**, deren Code-Pendant entfernt wurde: bleiben
      stehen (kein stiller Datenverlust). UI bietet „Entfernen"-Knopf.
      ``SyncReport.orphans`` enthält diese für den Banner.
    """
    code_scopes = scope_catalog.all_scope_keys()
    db_scopes = set(db.execute(select(RoleScope.scope.distinct())).scalars().all())

    added: list[str] = []
    for scope in code_scopes - db_scopes:
        # Für superadmin sicherstellen — Vollzugriff-Garantie.
        db.add(RoleScope(role="superadmin", scope=scope, granted_by=None))
        added.append(scope)

    orphans = sorted(db_scopes - code_scopes)

    if added:
        db.flush()
        invalidate_cache()

    return SyncReport(added_for_admin=sorted(added), orphans=orphans)


@dataclass
class SyncReport:
    added_for_admin: list[str]
    orphans: list[str]


def set_grant(
    db: Session,
    *,
    role: str,
    scope: str,
    granted: bool,
    actor_user_id: int | None,
) -> "GrantResult":
    """Toggle eines (role, scope)-Eintrags mit allen Garantien.

    Garantien (Verstoß -> ``AppError``):
    - **Superadmin-Vollzugriff unverlierbar**: Entzug bei ``role=='superadmin'``
      wird abgelehnt
    - **``admin_only``-Lock**: ``admin_only``-Scopes sind nur für
      Admin-Rollen vergebbar; ``settings:admin`` nur für den Superadmin
    - **Bekannte Rolle/Scope**: unbekannte Werte werden abgelehnt
      (verwaiste DB-Scopes lassen sich trotzdem entziehen — separate
      ``remove_orphan()``-Funktion)
    """
    if role not in _known_roles(db):
        raise AppError(400, "ROLE_UNKNOWN", f"Rolle '{role}' ist nicht bekannt.")
    if not scope_catalog.is_known(scope):
        raise AppError(
            400, "SCOPE_UNKNOWN",
            f"Scope '{scope}' ist nicht im Code-Katalog.",
        )
    if granted is False and role == "superadmin":
        raise AppError(
            409, "ADMIN_SCOPE_LOCKED",
            "Der Vollzugriff des Superadmins kann nicht entzogen werden.",
        )
    if granted and role != "superadmin" and scope in scope_catalog.SUPERADMIN_ONLY:
        raise AppError(
            409, "SCOPE_SUPERADMIN_ONLY",
            f"Scope '{scope}' ist nur für den Superadmin vergebbar.",
        )
    if granted and role == "teacher" and scope in scope_catalog.admin_only_scopes():
        raise AppError(
            409, "SCOPE_ADMIN_ONLY",
            f"Scope '{scope}' ist nur an Admin-Rollen vergebbar.",
        )

    existing = db.execute(
        select(RoleScope).where(RoleScope.role == role, RoleScope.scope == scope)
    ).scalar_one_or_none()
    affected = _count_affected_active_tokens(db, role, scope) if not granted else 0

    if granted and existing is None:
        db.add(RoleScope(role=role, scope=scope, granted_by=actor_user_id))
    elif not granted and existing is not None:
        db.delete(existing)
    # idempotent: granted+existing oder ~granted+~existing -> nichts tun

    db.flush()  # deterministisch sichtbar für nachfolgende load_for_role-Aufrufe
    invalidate_cache()
    return GrantResult(role=role, scope=scope, granted=granted, affected_active_tokens=affected)


@dataclass
class GrantResult:
    role: str
    scope: str
    granted: bool
    affected_active_tokens: int


def remove_orphan(db: Session, scope: str) -> int:
    """Verwaisten Scope (nicht im Code-Katalog) komplett aus der Matrix entfernen.

    Returns die Anzahl der gelöschten (role, scope)-Einträge.
    Wird vom Admin-UI per Klick auf den „Entfernen"-Knopf neben dem Banner
    aufgerufen.
    """
    if scope_catalog.is_known(scope):
        raise AppError(
            400, "SCOPE_STILL_IN_CODE",
            "Dieser Scope existiert noch im Code-Katalog — kann nicht als verwaist entfernt werden.",
        )
    rows = db.execute(
        select(RoleScope).where(RoleScope.scope == scope)
    ).scalars().all()
    for row in rows:
        db.delete(row)
    db.flush()
    invalidate_cache()
    return len(rows)


def _count_affected_active_tokens(db: Session, role: str, scope: str) -> int:
    """Anzahl aktiver Tokens, die diesen Scope verlieren, wenn role den Scope verliert.

    Vereinfachung im Homelab-Maßstab: wir zählen alle aktiven Tokens von
    Usern dieser Rolle, deren ``scopes`` den Scope enthalten — ohne Wildcard-
    Spezialfall, weil Wildcard-Tokens ohnehin alle Scopes der Rolle erben
    und entsprechend von Änderungen mitbetroffen sind.
    """
    now = datetime.now(timezone.utc)
    rows = db.execute(
        select(ApiToken)
        .join(User, User.id == ApiToken.user_id)
        .where(
            User.role == role,
            User.deleted_at.is_(None),
            ApiToken.revoked_at.is_(None),
        )
    ).scalars().all()
    affected = 0
    for token in rows:
        if token.expires_at is not None and token.expires_at <= now:
            continue
        if "*" in token.scopes or scope in token.scopes:
            affected += 1
    return affected


def list_matrix(db: Session) -> "MatrixView":
    """Tabellen-Sicht für das Admin-UI (Rollen, Scopes, Grants, Sync-Status)."""
    roles = sorted(_known_roles(db))
    rows = db.execute(select(RoleScope.role, RoleScope.scope)).all()
    grants: dict[str, set[str]] = {r: set() for r in roles}
    db_scopes: set[str] = set()
    for role, scope in rows:
        grants.setdefault(role, set()).add(scope)
        db_scopes.add(scope)

    code_scopes = scope_catalog.all_scope_keys()
    new_in_code = sorted(code_scopes - db_scopes)
    orphans = sorted(db_scopes - code_scopes)

    return MatrixView(
        roles=roles,
        scopes_in_code=code_scopes,
        grants={r: sorted(s) for r, s in grants.items()},
        new_in_code=new_in_code,
        orphans=orphans,
    )


@dataclass
class MatrixView:
    roles: list[str]
    scopes_in_code: set[str]
    grants: dict[str, list[str]]
    new_in_code: list[str]
    orphans: list[str]
