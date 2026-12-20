"""Neu in Scormit (Stufe 1): Rollen, Einstellungen, Kurs-Schema, H5P-Proxy."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from app.models import AuditLog, User
from app.services import course_schema
from app.services.crypto import hash_password

ROOT = Path(__file__).resolve().parents[2]


def _user(db, email, role, pw="pw-123456789"):
    u = User(email=email, first_name=role.title(), last_name="Test",
             password_hash=hash_password(pw), role=role, is_active=True)
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def _login(client, email, pw="pw-123456789"):
    client.cookies.delete("session")
    r = client.post("/api/v1/auth/login", json={"email": email, "password": pw})
    assert r.status_code == 200, r.text


# --- Rollen (F3) ----------------------------------------------------------------

def test_setup_creates_superadmin(client, completed_setup, db):
    me = client.get("/api/v1/me").json()["data"]
    assert me["role"] == "superadmin"


def test_admin_manages_teachers_but_not_system(client, completed_setup, db):
    _user(db, "admin@schule.example.org", "admin")
    teacher = _user(db, "lehrer@schule.example.org", "teacher")
    _login(client, "admin@schule.example.org")

    assert client.get("/api/v1/admin/users").status_code == 200
    r = client.put(f"/api/v1/admin/users/{teacher.id}", json={"first_name": "Neu"})
    assert r.status_code == 200, r.text
    assert client.get("/api/v1/admin/audit-log").status_code == 200

    # Systemeinstellungen nur für den Superadmin
    assert client.get("/api/v1/admin/settings").status_code == 403
    assert client.patch("/api/v1/admin/settings", json={"app_name": "X"}).status_code == 403
    assert client.get("/admin/settings").status_code == 403
    assert client.get("/api/v1/role-scopes").status_code == 403


def test_admin_cannot_touch_superadmin_or_promote(client, completed_setup, db):
    superadmin = db.query(User).filter(User.role == "superadmin").one()
    teacher = _user(db, "lehrer@schule.example.org", "teacher")
    _user(db, "admin@schule.example.org", "admin")
    _login(client, "admin@schule.example.org")

    r = client.put(f"/api/v1/admin/users/{superadmin.id}", json={"first_name": "Weg"})
    assert r.status_code == 403
    r = client.put(f"/api/v1/admin/users/{teacher.id}", json={"role": "superadmin"})
    assert r.status_code == 403
    r = client.post("/api/v1/admin/users", json={
        "first_name": "S", "last_name": "A", "email": "neu@schule.example.org", "role": "superadmin", "mode": "invite"})
    assert r.status_code == 403
    assert client.delete(f"/api/v1/admin/users/{superadmin.id}").status_code == 403


def test_last_superadmin_is_protected(client, completed_setup, db):
    _user(db, "zweiter@schule.example.org", "admin")
    second = db.query(User).filter(User.email == "zweiter@schule.example.org").one()
    first = db.query(User).filter(User.role == "superadmin").one()
    # Superadmin macht einen Admin zum Superadmin, dann sich selbst zum Admin: erlaubt
    r = client.put(f"/api/v1/admin/users/{second.id}", json={"role": "superadmin"})
    assert r.status_code == 200, r.text
    r = client.put(f"/api/v1/admin/users/{first.id}", json={"role": "admin"})
    assert r.status_code == 200, r.text
    # Der verbliebene Superadmin kann nicht herabgestuft werden
    _login(client, "zweiter@schule.example.org")
    r = client.put(f"/api/v1/admin/users/{second.id}", json={"role": "admin"})
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "LAST_ADMIN"


# --- Einstellungen ----------------------------------------------

def test_settings_patch_returns_values_and_audits_keys_only(client, completed_setup, db):
    r = client.patch("/api/v1/admin/settings", json={
        "h5p_allowed_types": ["H5P.MultiChoice"],
        "export_formats": ["scorm2004"],
        "git_remote_token": "geheim-123",
    })
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["h5p_allowed_types"] == ["H5P.MultiChoice"]
    assert data["export_formats"] == ["scorm2004"]
    assert data["git_remote_token_set"] is True
    assert "geheim-123" not in r.text
    entry = db.query(AuditLog).filter(AuditLog.action == "settings.changed").one()
    assert set(entry.payload["keys"]) == {"h5p_allowed_types", "export_formats", "git_remote_token"}
    assert "geheim-123" not in json.dumps(entry.payload)


def test_settings_reject_unknown_and_invalid(client, completed_setup):
    assert client.patch("/api/v1/admin/settings", json={"pages_host": "x"}).status_code == 422
    r = client.patch("/api/v1/admin/settings", json={"h5p_allowed_types": ["Storyline"]})
    assert r.status_code == 422
    assert client.patch("/api/v1/admin/settings", json={"admin_token_max_days": 90}).status_code == 422


# --- Kurs-Schema (1.9) ------------------------------------------------------------

def _example():
    return json.loads((ROOT / "schema" / "examples" / "beispielkurs.json").read_text(encoding="utf-8"))


def test_example_course_is_valid():
    assert course_schema.validate_course(_example()) == []
    assert set(course_schema.block_types()) >= {"text", "image", "choice", "gapfill", "h5p"}


@pytest.mark.parametrize("mutate, path_part", [
    (lambda c: c["lessons"][0]["blocks"][1]["data"].pop("alt"), "blocks/1/data"),
    (lambda c: c["lessons"][0]["blocks"][0].update(type="storyline"), "blocks/0/type"),
    (lambda c: c["lessons"][1]["blocks"][0]["data"]["segments"][3].update(gap="g1"), "blocks/0/data/segments"),
    (lambda c: c.update(foo=1), ""),
])
def test_invalid_courses_are_rejected_with_path(mutate, path_part):
    doc = copy.deepcopy(_example())
    mutate(doc)
    problems = course_schema.validate_course(doc)
    assert problems
    assert any(path_part in p.path for p in problems)


def test_new_course_document_is_valid():
    import uuid

    doc = course_schema.new_course_document(uuid.uuid4(), "Neu")
    assert course_schema.validate_course(doc) == []


# --- H5P-Proxy (1.8) --------------------------------------------------------------

def test_h5p_proxy_needs_session_and_token(client, completed_setup):
    # Ohne H5P_SERVICE_TOKEN in der Umgebung ist H5P aus
    r = client.get("/h5p/new")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "H5P_DISABLED"
    client.cookies.clear()
    assert client.get("/h5p/new").status_code == 401


def test_h5p_proxy_forwards_with_service_headers(client, completed_setup, monkeypatch):
    import httpx

    from app.config import get_settings
    from app.routers import h5p_proxy

    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["token"] = request.headers.get("x-h5p-service-token")
        seen["user"] = request.headers.get("x-user-id")
        seen["cookie"] = request.headers.get("cookie")
        seen["path"] = request.url.path
        return httpx.Response(200, text="<html>Editor</html>", headers={"content-type": "text/html"})

    monkeypatch.setattr(get_settings(), "h5p_service_token", "test-token")
    monkeypatch.setattr(h5p_proxy, "_client", httpx.AsyncClient(
        base_url="http://h5p", transport=httpx.MockTransport(handler)))
    r = client.get("/h5p/core/js/h5p.js")
    assert r.status_code == 200 and "Editor" in r.text
    assert seen["token"] == "test-token"
    assert seen["user"] and seen["user"].isdigit()
    assert seen["cookie"] is None  # Sitzungs-Cookie bleibt in der App
    assert seen["path"] == "/h5p/core/js/h5p.js"
    # unbekannte Wege reicht der Proxy nicht weiter (Allowlist)
    seen.clear()
    assert client.get("/h5p/new").status_code == 404 and seen == {}
