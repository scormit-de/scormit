"""Tests für Etappe A des Token-v2-Refactors.

Prüfbar:
- ``seed_initial``: superadmin alle, admin ohne settings:admin, teacher alle Nicht-``admin_only``
- ``sync_code_to_db``: neue Code-Scopes landen bei superadmin, verwaiste bleiben
- ``set_grant``: 4 Garantien
- ``remove_orphan``: nur für wirklich verwaiste Scopes
- ``list_matrix``: Tabellen-View mit Sync-Status
- Migration: Legacy-Mapping ``scope`` -> ``scopes`` durch den Test-Setup-Pfad
"""
from __future__ import annotations

import pytest
from sqlalchemy import select

from app.models import ApiToken, RoleScope, User
from app.services import role_scopes, scopes as scope_catalog


# --- Helpers ------------------------------------------------------------------

def _make_user(db, *, role: str, suffix: str) -> User:
    u = User(
        email=f"u-{suffix}@example.com",
        first_name=f"User-{suffix}",
        last_name="Test",
        password_hash="x",
        role=role,
    )
    db.add(u)
    db.flush()
    return u


# --- seed_initial -------------------------------------------------------------

def test_seed_initial_superadmin_gets_all_scopes(db):
    role_scopes.seed_initial(db)
    granted = role_scopes.load_for_role(db, "superadmin")
    assert granted == scope_catalog.all_scope_keys()


def test_seed_initial_admin_lacks_system_settings(db):
    """F3: Admin verwaltet Nutzer, Systemeinstellungen nur der Superadmin."""
    role_scopes.seed_initial(db)
    granted = role_scopes.load_for_role(db, "admin")
    assert granted == scope_catalog.all_scope_keys() - {"settings:admin"}
    assert "users:admin" in granted


def test_seed_initial_teacher_gets_non_admin_only(db):
    role_scopes.seed_initial(db)
    granted = role_scopes.load_for_role(db, "teacher")
    assert granted == scope_catalog.all_scope_keys() - scope_catalog.admin_only_scopes()
    # spot-checks
    assert "courses:write" in granted
    assert "users:admin" not in granted


def test_seed_initial_is_idempotent(db):
    role_scopes.seed_initial(db)
    before = db.execute(select(RoleScope)).scalars().all()
    role_scopes.seed_initial(db)
    after = db.execute(select(RoleScope)).scalars().all()
    assert len(before) == len(after)


# --- sync_code_to_db ----------------------------------------------------------

def test_sync_adds_new_code_scopes_for_admin(db, monkeypatch):
    role_scopes.seed_initial(db)
    # Neuen Scope simulieren, der nur im Code-Katalog existiert.
    fake = dict(scope_catalog.SCOPES, **{
        "calendars:read": {"label": "Kalender lesen", "admin_only": False},
    })
    monkeypatch.setattr(scope_catalog, "SCOPES", fake)
    role_scopes.invalidate_cache()

    report = role_scopes.sync_code_to_db(db)
    assert "calendars:read" in report.added_for_admin
    assert "calendars:read" in role_scopes.load_for_role(db, "superadmin")
    # Nicht-Admin bekommt ihn NICHT automatisch — Admin entscheidet.
    assert "calendars:read" not in role_scopes.load_for_role(db, "teacher")


def test_sync_keeps_orphans(db):
    db.add(RoleScope(role="admin", scope="ancient:scope"))
    db.flush()
    report = role_scopes.sync_code_to_db(db)
    assert "ancient:scope" in report.orphans
    # Eintrag ist nicht gelöscht
    assert db.get(RoleScope, ("admin", "ancient:scope")) is not None


# --- set_grant Garantien ------------------------------------------------------

def test_set_grant_admin_lock_prevents_removal(db):
    role_scopes.seed_initial(db)
    with pytest.raises(Exception) as exc:
        role_scopes.set_grant(
            db, role="superadmin", scope="courses:read", granted=False, actor_user_id=None,
        )
    # AppError ist HTTPException-basiert; Code im detail-dict
    assert getattr(exc.value, "status_code", None) == 409


def test_set_grant_admin_only_scope_rejected_for_teacher(db):
    role_scopes.seed_initial(db)
    # admin_only=True -> users:admin
    with pytest.raises(Exception) as exc:
        role_scopes.set_grant(
            db, role="teacher", scope="users:admin", granted=True, actor_user_id=None,
        )
    assert getattr(exc.value, "status_code", None) == 409


def test_set_grant_unknown_scope_rejected(db):
    role_scopes.seed_initial(db)
    with pytest.raises(Exception) as exc:
        role_scopes.set_grant(
            db, role="teacher", scope="phantom:scope", granted=True, actor_user_id=None,
        )
    assert getattr(exc.value, "status_code", None) == 400


def test_set_grant_unknown_role_rejected(db):
    with pytest.raises(Exception):
        role_scopes.set_grant(
            db, role="ghost", scope="courses:read", granted=True, actor_user_id=None,
        )


def test_set_grant_idempotent_when_already_granted(db):
    role_scopes.seed_initial(db)
    role_scopes.set_grant(
        db, role="teacher", scope="courses:read", granted=True, actor_user_id=None,
    )
    # vorher: einmaliger Eintrag — zweiter Grant verdoppelt nicht
    count = db.execute(
        select(RoleScope).where(
            RoleScope.role == "teacher", RoleScope.scope == "courses:read"
        )
    ).scalars().all()
    assert len(count) == 1


def test_set_grant_revoke_then_grant_again(db):
    role_scopes.seed_initial(db)
    role_scopes.set_grant(
        db, role="teacher", scope="courses:write", granted=False, actor_user_id=None,
    )
    assert "courses:write" not in role_scopes.load_for_role(db, "teacher")
    role_scopes.set_grant(
        db, role="teacher", scope="courses:write", granted=True, actor_user_id=None,
    )
    assert "courses:write" in role_scopes.load_for_role(db, "teacher")


# --- Affected-Tokens-Counter --------------------------------------------------

def test_set_grant_counts_affected_active_tokens(db):
    role_scopes.seed_initial(db)
    teacher = _make_user(db, role="teacher", suffix="t1")

    # Aktiver Token mit courses:write
    active = ApiToken(
        user_id=teacher.id, name="active",
        token_hash="h1", prefix="p1",
        scopes=["courses:write"],
    )
    # Widerrufener Token soll nicht zählen
    revoked = ApiToken(
        user_id=teacher.id, name="revoked",
        token_hash="h2", prefix="p2",
        scopes=["courses:write"],
        revoked_at=__import__("datetime").datetime(2026, 1, 1, tzinfo=__import__("datetime").timezone.utc),
    )
    # Wildcard-Token zählt mit (erbt alle Scopes der Rolle)
    wildcard = ApiToken(
        user_id=teacher.id, name="wild",
        token_hash="h3", prefix="p3",
        scopes=["*"],
    )
    db.add_all([active, revoked, wildcard])
    db.flush()

    result = role_scopes.set_grant(
        db, role="teacher", scope="courses:write", granted=False, actor_user_id=None,
    )
    assert result.affected_active_tokens == 2  # active + wildcard


# --- remove_orphan ------------------------------------------------------------

def test_remove_orphan_only_for_truly_orphaned(db):
    role_scopes.seed_initial(db)
    db.add(RoleScope(role="admin", scope="old:scope"))
    db.flush()
    deleted = role_scopes.remove_orphan(db, "old:scope")
    assert deleted == 1
    # via Query statt db.get — composite-PK + Identity-Map zeigen sonst den
    # gelöschten Row noch im Cache (deleted_at-Pattern kennt SQLAlchemy hier nicht).
    still_there = db.execute(
        select(RoleScope).where(
            RoleScope.role == "admin", RoleScope.scope == "old:scope"
        )
    ).scalar_one_or_none()
    assert still_there is None


def test_remove_orphan_rejects_known_scope(db):
    role_scopes.seed_initial(db)
    with pytest.raises(Exception):
        role_scopes.remove_orphan(db, "courses:read")


# --- list_matrix --------------------------------------------------------------

def test_list_matrix_shape(db):
    role_scopes.seed_initial(db)
    view = role_scopes.list_matrix(db)
    assert set(view.roles) == {"superadmin", "admin", "teacher"}
    assert view.scopes_in_code == scope_catalog.all_scope_keys()
    assert "courses:read" in view.grants["admin"]
    assert "courses:read" in view.grants["teacher"]
    assert "users:admin" in view.grants["admin"]
    assert "users:admin" not in view.grants["teacher"]
    assert view.new_in_code == []
    assert view.orphans == []


def test_list_matrix_shows_orphans_and_new(db, monkeypatch):
    role_scopes.seed_initial(db)
    db.add(RoleScope(role="admin", scope="ghost:scope"))
    fake = dict(scope_catalog.SCOPES, **{
        "fresh:scope": {"label": "Frisch", "admin_only": False},
    })
    monkeypatch.setattr(scope_catalog, "SCOPES", fake)
    db.flush()

    view = role_scopes.list_matrix(db)
    assert "ghost:scope" in view.orphans
    assert "fresh:scope" in view.new_in_code


# Hinweis: Der früher hier liegende Migration-Smoke-Test für
# 0006_tokens_v2 (Mapping scope -> scopes) entfällt, seit Migration 0008
# die alte ``scope``-Spalte komplett entfernt hat. Die Migration selbst
# läuft beim Test-Schema-Setup automatisch — bricht sie, schlägt die
# gesamte Suite an _prepare_db fehl.


def test_settings_scope_only_for_superadmin(db):
    """settings:admin lässt sich an Admins nicht vergeben (F3)."""
    role_scopes.seed_initial(db)
    with pytest.raises(Exception) as exc:
        role_scopes.set_grant(db, role="admin", scope="settings:admin", granted=True, actor_user_id=None)
    assert getattr(exc.value, "status_code", None) == 409
