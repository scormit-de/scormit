"""Etappe B+C: Bearer-Auth mit Resource:Action-Scopes + Bounded-by-Role.


"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone


# --- Helpers ------------------------------------------------------------------

def _issue_token(client, *, scopes: list[str], name: str = "test", days: int | None = None) -> dict:
    """Erzeuge einen Bearer-Token via Cookie-Session und gib die Antwort zurück."""
    r = client.post(
        "/api/v1/api-tokens",
        json={"name": name, "scopes": scopes, "expires_in_days": days},
    )
    assert r.status_code == 201, r.text
    return r.json()["data"]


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


# --- use_count ----------------------------------------------------------------

def test_use_count_increments_per_bearer_request(client, completed_setup, db):
    """Jeder akzeptierte Bearer-Request bumpt use_count + last_used_at."""
    from app.models import ApiToken

    issued = _issue_token(client, scopes=["courses:read"])
    client.cookies.delete("session")

    for _ in range(3):
        r = client.get(
            "/api/v1/courses",
            headers={"Authorization": f"Bearer {issued['token']}"},
        )
        assert r.status_code == 200

    db.expire_all()
    row = db.query(ApiToken).first()
    assert row.use_count == 3
    assert row.last_used_at is not None


# --- expires_at + token.expired ----------------------------------------------

def test_expired_token_returns_401_and_audits(client, completed_setup, db):
    """Token mit expires_at in der Vergangenheit -> 401 + audit token.expired."""
    from app.models import ApiToken, AuditLog

    issued = _issue_token(client, scopes=["courses:read"], days=30)
    row = db.query(ApiToken).first()
    row.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
    db.commit()

    client.cookies.delete("session")
    r = client.get(
        "/api/v1/courses",
        headers={"Authorization": f"Bearer {issued['token']}"},
    )
    assert r.status_code == 401

    audit_rows = db.query(AuditLog).filter(AuditLog.action == "token.expired").all()
    assert len(audit_rows) == 1
    assert audit_rows[0].target_id == row.id


def test_revoked_token_returns_401_without_audit(client, completed_setup, db):
    """Widerrufener Token wird abgelehnt, ohne eigenes token.expired-Audit."""
    from app.models import ApiToken, AuditLog

    issued = _issue_token(client, scopes=["courses:read"])
    token_id = db.query(ApiToken).first().id
    r_rev = client.post(f"/api/v1/api-tokens/{token_id}/revoke")
    assert r_rev.status_code == 204

    client.cookies.delete("session")
    r = client.get(
        "/api/v1/courses",
        headers={"Authorization": f"Bearer {issued['token']}"},
    )
    assert r.status_code == 401

    assert db.query(AuditLog).filter(AuditLog.action == "token.expired").all() == []
    assert len(db.query(AuditLog).filter(AuditLog.action == "token.revoked").all()) == 1


# --- Bounded-by-Role ----------------------------------------------------------

def test_teacher_token_can_read_courses(client, completed_setup, db):
    """Teacher-Token mit courses:read funktioniert."""
    teacher = _make_teacher(db)
    client.cookies.delete("session")
    client.post(
        "/api/v1/auth/login",
        json={"email": teacher.email, "password": "teacher-pw-12345"},
    )
    issued = _issue_token(client, scopes=["courses:read"])
    client.cookies.delete("session")

    r = client.get(
        "/api/v1/courses",
        headers={"Authorization": f"Bearer {issued['token']}"},
    )
    assert r.status_code == 200


def test_read_scope_token_cannot_write(client, completed_setup, db):
    """Token nur mit courses:read darf POST /courses nicht."""
    from app.models import AuditLog

    issued = _issue_token(client, scopes=["courses:read"])
    client.cookies.delete("session")

    r = client.post(
        "/api/v1/courses",
        json={"title": "T"},
        headers={"Authorization": f"Bearer {issued['token']}"},
    )
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "SCOPE_DENIED"

    audit_rows = db.query(AuditLog).filter(AuditLog.action == "token.scope.denied").all()
    assert len(audit_rows) == 1
    assert audit_rows[0].payload["required"] == "courses:write"


def test_export_only_token_cannot_create_course(client, completed_setup, db):
    """Token mit nur courses:export darf keine Kurse anlegen (courses:write benötigt)."""
    issued = _issue_token(client, scopes=["courses:export"])
    client.cookies.delete("session")

    r = client.post(
        "/api/v1/courses",
        json={"title": "T"},
        headers={"Authorization": f"Bearer {issued['token']}"},
    )
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "SCOPE_DENIED"


def test_write_token_creates_course_and_reads_it(client, completed_setup, db):
    """courses:write legt an, courses:read liest; Ersteller:in wird owner."""
    issued = _issue_token(client, scopes=["courses:read", "courses:write"])
    client.cookies.delete("session")
    h = {"Authorization": f"Bearer {issued['token']}"}

    r = client.post("/api/v1/courses", json={"title": "Die Zelle"}, headers=h)
    assert r.status_code == 201, r.text
    body = r.json()["data"]
    assert body["role"] == "owner"
    assert body["course"]["lessons"][0]["blocks"] == []
    assert r.headers["ETag"] == '"1"'
    cid = body["course"]["id"]

    r = client.get(f"/api/v1/courses/{cid}", headers=h)
    assert r.status_code == 200
    assert r.json()["data"]["course"]["title"] == "Die Zelle"

    listing = client.get("/api/v1/courses", headers=h).json()
    assert [c["title"] for c in listing["data"]] == ["Die Zelle"]


# --- Validation ---------------------------------------------------------------

def test_create_token_rejects_unknown_scope(client, completed_setup):
    """Server lehnt Scopes ab, die nicht im Rolle-Grant des Users sind."""
    r = client.post(
        "/api/v1/api-tokens",
        json={"name": "bad", "scopes": ["phantom:scope"], "expires_in_days": 30},
    )
    assert r.status_code == 422
    body = r.json()
    assert body["error"]["code"] == "FIELD_INVALID"


def test_create_token_rejects_wildcard(client, completed_setup):
    """Wildcard `*` ist nur für Legacy-Migration; UI darf ihn nicht setzen."""
    r = client.post(
        "/api/v1/api-tokens",
        json={"name": "bad", "scopes": ["*"], "expires_in_days": 30},
    )
    assert r.status_code == 422


def test_teacher_cannot_request_admin_only_scope(client, completed_setup, db):
    """Teacher-Token kann users:admin nicht bekommen — admin_only-Lock."""
    teacher = _make_teacher(db)
    client.cookies.delete("session")
    client.post(
        "/api/v1/auth/login",
        json={"email": teacher.email, "password": "teacher-pw-12345"},
    )
    r = client.post(
        "/api/v1/api-tokens",
        json={"name": "elevation", "scopes": ["users:admin"], "expires_in_days": 30},
    )
    assert r.status_code == 422


# --- Lifecycle ----------------------------------------------------------------

def test_create_token_with_expires_in_days(client, completed_setup, db):
    """expires_in_days wird in expires_at-DateTime übersetzt."""
    from app.models import ApiToken

    before = datetime.now(timezone.utc)
    issued = _issue_token(client, scopes=["courses:read"], days=30)
    row = db.query(ApiToken).first()
    delta = (row.expires_at - before).total_seconds()
    # 30 Tage = 2592000s; toleriere kleine Roundoff-Differenzen
    assert 30 * 86400 - 5 < delta < 30 * 86400 + 5


def test_create_token_unlimited(client, completed_setup, db):
    """expires_in_days=None -> expires_at=NULL (unbegrenzt)."""
    from app.models import ApiToken

    issued = _issue_token(client, scopes=["courses:read"], days=None)
    row = db.query(ApiToken).first()
    assert row.expires_at is None


# --- Token-Out ----------------------------------------------------------------

def test_token_out_contains_scopes_and_use_count(client, completed_setup):
    """ApiTokenOut liefert scopes-Liste + use_count, kein altes `scope`."""
    _issue_token(client, scopes=["courses:read", "media:write"])
    r = client.get("/api/v1/api-tokens")
    rows = r.json()["data"]
    assert len(rows) == 1
    assert "scope" not in rows[0]
    assert set(rows[0]["scopes"]) == {"courses:read", "media:write"}
    assert rows[0]["use_count"] == 0
    assert rows[0]["is_legacy"] is False


def test_legacy_wildcard_token_is_marked(client, completed_setup, db):
    """Wildcard-Token (z.B. aus Migration 0006) wird im UI als is_legacy markiert."""
    from app.models import ApiToken
    from app.services import api_tokens as svc

    # Simuliert ein Token aus der Migration: scopes=['*']
    svc.create(
        db,
        user_id=1,
        name="legacy",
        scopes=["*"],
    )
    db.commit()

    r = client.get("/api/v1/api-tokens")
    rows = r.json()["data"]
    assert rows[0]["is_legacy"] is True
    assert rows[0]["scopes"] == ["*"]
