"""Etappe C: Role-Scope-API + /api/v1/scopes-Katalog-Endpoint.


"""
from __future__ import annotations


def _make_teacher(db, *, email: str = "t@example.com", password: str = "teacher-pw-12345"):
    from app.models import User
    from app.services.crypto import hash_password

    teacher = User(
        email=email,
        first_name="Teo",
        last_name="Teacher",
        password_hash=hash_password(password),
        role="teacher",
        is_active=True,
    )
    db.add(teacher)
    db.commit()
    db.refresh(teacher)
    return teacher


# --- GET /api/v1/scopes -------------------------------------------------------

def test_scopes_endpoint_returns_role_filtered_catalog(client, completed_setup):
    """Admin bekommt alle Scopes."""
    r = client.get("/api/v1/scopes")
    assert r.status_code == 200
    items = r.json()["data"]
    keys = {it["key"] for it in items}
    assert "courses:write" in keys
    assert "users:admin" in keys  # admin_only, aber admin sieht es


def test_scopes_endpoint_teacher_sees_no_admin_only(client, completed_setup, db):
    """Teacher bekommt nur Nicht-admin_only-Scopes."""
    teacher = _make_teacher(db)
    client.cookies.delete("session")
    client.post(
        "/api/v1/auth/login",
        json={"email": teacher.email, "password": "teacher-pw-12345"},
    )
    r = client.get("/api/v1/scopes")
    assert r.status_code == 200
    keys = {it["key"] for it in r.json()["data"]}
    assert "courses:write" in keys
    assert "users:admin" not in keys
    assert "settings:admin" not in keys


def test_scopes_endpoint_rejects_bearer(client, completed_setup):
    """cookie_only-Marker: Bearer-Token wird abgelehnt, auch bei vollem Scope."""
    issued = client.post(
        "/api/v1/api-tokens",
        json={"name": "T", "scopes": ["courses:read"], "expires_in_days": 30},
    ).json()["data"]
    client.cookies.delete("session")
    r = client.get(
        "/api/v1/scopes",
        headers={"Authorization": f"Bearer {issued['token']}"},
    )
    assert r.status_code == 403


# --- GET /api/v1/role-scopes (Matrix) -----------------------------------------

def test_matrix_endpoint_returns_full_view(client, completed_setup):
    """Admin sieht alle Rollen + Scopes + Grants."""
    r = client.get("/api/v1/role-scopes")
    assert r.status_code == 200
    d = r.json()["data"]
    assert set(d["roles"]) == {"superadmin", "admin", "teacher"}
    scope_keys = {s["key"] for s in d["scopes"]}
    assert "courses:read" in scope_keys
    # admin hat alle Scopes
    assert set(d["grants"]["superadmin"]) == scope_keys
    # teacher hat keine admin_only-Scopes
    admin_only_keys = {s["key"] for s in d["scopes"] if s["admin_only"]}
    assert set(d["grants"]["teacher"]).isdisjoint(admin_only_keys)


def test_matrix_endpoint_requires_admin(client, completed_setup, db):
    """Teacher darf die Matrix nicht abrufen."""
    teacher = _make_teacher(db)
    client.cookies.delete("session")
    client.post(
        "/api/v1/auth/login",
        json={"email": teacher.email, "password": "teacher-pw-12345"},
    )
    r = client.get("/api/v1/role-scopes")
    assert r.status_code == 403


# --- PUT /api/v1/role-scopes (Toggle) -----------------------------------------

def test_grant_scope_to_teacher_works(client, completed_setup, db):
    """Admin kann teacher einen neuen Scope geben (sofern nicht admin_only)."""
    # Erst entziehen, dann wieder geben — damit der initiale Seed nicht stört.
    rev = client.put(
        "/api/v1/role-scopes",
        json={"role": "teacher", "scope": "media:write", "granted": False},
    )
    assert rev.status_code == 200

    matrix = client.get("/api/v1/role-scopes").json()["data"]
    assert "media:write" not in matrix["grants"]["teacher"]

    grant = client.put(
        "/api/v1/role-scopes",
        json={"role": "teacher", "scope": "media:write", "granted": True},
    )
    assert grant.status_code == 200
    assert grant.json()["data"]["granted"] is True


def test_revoke_from_admin_blocked(client, completed_setup):
    """Admin-Vollzugriff unverlierbar."""
    r = client.put(
        "/api/v1/role-scopes",
        json={"role": "superadmin", "scope": "courses:read", "granted": False},
    )
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "ADMIN_SCOPE_LOCKED"


def test_admin_only_scope_blocked_for_teacher(client, completed_setup):
    """users:admin (admin_only=True) kann teacher nicht zugewiesen werden."""
    r = client.put(
        "/api/v1/role-scopes",
        json={"role": "teacher", "scope": "users:admin", "granted": True},
    )
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "SCOPE_ADMIN_ONLY"


def test_unknown_role_or_scope_rejected(client, completed_setup):
    """Bekannte Rolle/Scope vorausgesetzt."""
    r = client.put(
        "/api/v1/role-scopes",
        json={"role": "ghost", "scope": "courses:read", "granted": True},
    )
    assert r.status_code == 400

    r2 = client.put(
        "/api/v1/role-scopes",
        json={"role": "teacher", "scope": "phantom:scope", "granted": True},
    )
    assert r2.status_code == 400


def test_grant_audit_event_written(client, completed_setup, db):
    """permission.changed landet im Audit-Log mit affected_active_tokens."""
    from app.models import AuditLog

    client.put(
        "/api/v1/role-scopes",
        json={"role": "teacher", "scope": "media:write", "granted": False},
    )
    rows = (
        db.query(AuditLog)
        .filter(AuditLog.action == "permission.changed")
        .all()
    )
    assert len(rows) == 1
    p = rows[0].payload
    assert p["role"] == "teacher"
    assert p["scope"] == "media:write"
    assert p["granted"] is False
    assert "affected_active_tokens" in p


# --- DELETE /api/v1/role-scopes/orphans --------------------------------------

def test_orphan_removal(client, completed_setup, db):
    """Verwaisten Scope (nicht im Code) per DELETE entfernen."""
    from app.models import RoleScope

    db.add(RoleScope(role="admin", scope="ancient:scope"))
    db.commit()

    r = client.delete("/api/v1/role-scopes/orphans/ancient:scope")
    assert r.status_code == 204

    db.expire_all()
    assert (
        db.query(RoleScope)
        .filter(RoleScope.role == "admin", RoleScope.scope == "ancient:scope")
        .first()
        is None
    )


def test_orphan_removal_rejects_known_scope(client, completed_setup):
    """Bekannte Code-Scopes können nicht als 'orphan' entfernt werden."""
    r = client.delete("/api/v1/role-scopes/orphans/courses:read")
    assert r.status_code == 400
