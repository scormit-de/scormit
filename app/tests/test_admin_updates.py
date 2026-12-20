"""Updates aus dem Admin-Bereich (``routers/updates.py``, ``services/updates.py``).

Der Update-Dienst des Servers ist hier ein Ordner in ``tmp_path``: Die Tests
legen ``releases.json`` und ``status.json`` hinein und lesen ``request.json``.
"""
from __future__ import annotations

import json
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models import ApiToken, AppUpdate, AuditLog, User
from app.services import crypto, mfa
from app.services import settings as settings_repo
from app.services import updates as updates_service

from .test_admin_2fa import ADMIN_PW, Clock, _code, _enrol, _make_admin, _prime, clock, login  # noqa: F401

API = "/api/v1/admin/updates"


def _release(tag: str, **kw) -> dict:
    return {
        "tag": tag, "version": tag[1:], "date": "2026-12-20T10:00:00+00:00", "prerelease": "-rc" in tag,
        "min_from": None, "allowed": True, "blocked_reason": None, "notes": f"### Neu\n\n- Neues in {tag}",
        **kw,
    }


@pytest.fixture
def queue(tmp_path, monkeypatch):
    q = tmp_path / "queue"
    q.mkdir()
    monkeypatch.setattr(updates_service, "queue_dir", lambda: q)
    return q


def _write_releases(queue, *items, current="v0.11.0", channel="stable", pinned=None) -> None:
    (queue / "releases.json").write_text(json.dumps({
        "format": 1, "instance": "inst", "channel": channel, "pinned": pinned, "current": current,
        "generated_at": "2026-12-20T11:00:00+00:00", "releases": list(items),
    }), encoding="utf-8")


def _write_status(queue, request_id: str, state: str, **kw) -> None:
    (queue / "status.json").write_text(json.dumps({
        "format": 1, "request_id": request_id, "state": state, "step": "done", "message": "v0.11.1 läuft",
        "from": "v0.11.0", "to": "v0.11.1", "backup": "/srv/backups/scormit/inst/20261220-120000/",
        "updated_at": "2026-12-20T12:05:00+00:00", "log_tail": "[deploy] RESULT state=succeeded", **kw,
    }), encoding="utf-8")


@pytest.fixture
def admin(client: TestClient, completed_setup, db, clock):  # noqa: F811
    """Superadmin mit eingerichteter Zwei-Faktor-Anmeldung; gibt das Secret zurück."""
    settings_repo.set_value(db, "admin_2fa_policy", "optional")
    db.commit()
    secret, _codes = _enrol(client, clock)
    return secret


def _err(r) -> str:
    return r.json()["error"]["code"]


def _actions(db) -> list[str]:
    db.expire_all()
    return [a for (a,) in db.execute(select(AuditLog.action).order_by(AuditLog.id)).all()]


# --- Übersicht ------------------------------------------------------------------


def test_overview_without_updater(client, completed_setup, queue):
    r = client.get(API)
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["updater_installed"] is False and "Kommandozeile" in data["updater_hint"]
    assert data["releases"] == [] and data["history"] == [] and data["active"] is None
    assert data["version"] and data["mfa_ready"] is False


def test_overview_lists_releases(client, admin, queue):
    _write_releases(
        queue,
        _release("v0.12.0", allowed=False, blocked_reason="step_required:v0.11.1", min_from="v0.11.1"),
        _release("v0.11.1"),
        {"tag": "v1;rm -rf", "allowed": True},  # kaputter Eintrag fällt heraus
        "kein Objekt",
    )
    data = client.get(API).json()["data"]
    assert data["updater_installed"] is True and data["channel"] == "stable" and data["mfa_ready"] is True
    assert [r["tag"] for r in data["releases"]] == ["v0.12.0", "v0.11.1"]
    assert data["releases"][0]["blocked_message"] == "Zwischenstopp nötig: erst v0.11.1."
    assert "Neues in v0.11.1" in data["releases"][1]["notes"]


@pytest.mark.parametrize("content", ["kein json", "[]", '{"format": 2, "releases": []}'])
def test_broken_releases_file_counts_as_missing(client, completed_setup, queue, content):
    (queue / "releases.json").write_text(content, encoding="utf-8")
    assert client.get(API).json()["data"]["updater_installed"] is False


def test_page_renders_for_superadmin(client, completed_setup, queue):
    r = client.get("/admin/updates")
    assert r.status_code == 200 and "Updates" in r.text and 'x-data="updates()"' in r.text
    assert 'href="/admin/updates"' in client.get("/admin/wartung").text


# --- Wer darf -------------------------------------------------------------------


def test_admin_and_teacher_are_refused(client, completed_setup, db, login, queue, make_teacher):  # noqa: F811
    _write_releases(queue, _release("v0.11.1"))
    _make_admin(db)
    other = login("zweit@example.com", "other-admin-pw-12345")
    for method, url in (("get", API), ("post", API), ("get", "/admin/updates")):
        r = getattr(other, method)(url, **({"json": {"target": "v0.11.1", "code": "123456"}} if method == "post" else {}))
        assert r.status_code == 403, (method, url, r.text)
    teacher, _uid = make_teacher()
    assert teacher.get(API).status_code == 403
    assert not (queue / "request.json").exists()


def test_bearer_token_is_refused(client, admin, db, queue):
    _write_releases(queue, _release("v0.11.1"))
    r = client.post("/api/v1/api-tokens", json={"name": "skript", "scopes": ["settings:admin"], "expires_in_days": 7})
    assert r.status_code in (200, 201), r.text
    token = r.json()["data"]["token"]
    assert db.execute(select(ApiToken)).scalars().first() is not None
    from app.main import app

    with TestClient(app, base_url="http://scormit.test") as bare:
        headers = {"Authorization": f"Bearer {token}"}
        assert bare.get(API, headers=headers).status_code == 403
        r = bare.post(API, headers=headers, json={"target": "v0.11.1", "code": "123456"})
        assert r.status_code == 403
    assert not (queue / "request.json").exists()


def test_anonymous_is_refused(queue):
    from app.main import app

    with TestClient(app, base_url="http://scormit.test") as bare:
        assert bare.get(API).status_code in (401, 403, 503)


# --- Starten --------------------------------------------------------------------


def test_start_writes_request_and_audit(client, admin, db, queue, clock):  # noqa: F811
    _write_releases(queue, _release("v0.11.1"))
    r = client.post(API, json={"target": "v0.11.1", "code": _code(admin, clock)})
    assert r.status_code == 201, r.text
    out = r.json()["data"]
    assert out["status"] == "queued" and out["target"] == "v0.11.1" and out["from_version"] == "v0.11.0"
    assert out["requested_by"] == "Anna Admin"
    req = json.loads((queue / "request.json").read_text(encoding="utf-8"))
    assert set(req) == {"format", "request_id", "target", "requested_at"}
    assert req["request_id"] == out["uuid"] and req["target"] == "v0.11.1"
    assert "update.requested" in _actions(db)
    data = client.get(API).json()["data"]
    assert data["active"]["uuid"] == out["uuid"] and len(data["history"]) == 1


def test_second_request_while_one_is_open(client, admin, queue, clock):  # noqa: F811
    _write_releases(queue, _release("v0.11.1"), _release("v0.11.2"))
    assert client.post(API, json={"target": "v0.11.1", "code": _code(admin, clock)}).status_code == 201
    clock.advance(seconds=30)
    r = client.post(API, json={"target": "v0.11.2", "code": _code(admin, clock)})
    assert r.status_code == 409 and _err(r) == "UPDATE_IN_PROGRESS"


def test_start_needs_updater(client, admin, queue, clock):  # noqa: F811
    r = client.post(API, json={"target": "v0.11.1", "code": _code(admin, clock)})
    assert r.status_code == 409 and _err(r) == "UPDATER_MISSING"


@pytest.mark.parametrize("target", ["v0.11", "v0.11.1; reboot", "latest", "../v0.11.1"])
def test_bad_target_names(client, admin, queue, clock, target):  # noqa: F811
    _write_releases(queue, _release("v0.11.1"))
    r = client.post(API, json={"target": target, "code": _code(admin, clock)})
    assert r.status_code == 422 and _err(r) == "UPDATE_TARGET_UNKNOWN"
    assert not (queue / "request.json").exists()


def test_target_must_be_offered_and_allowed(client, admin, queue, clock):  # noqa: F811
    _write_releases(queue, _release("v0.12.0", allowed=False, blocked_reason="pinned"), pinned="v0.11.0")
    r = client.post(API, json={"target": "v0.11.5", "code": _code(admin, clock)})
    assert r.status_code == 422 and _err(r) == "UPDATE_TARGET_UNKNOWN"
    r = client.post(API, json={"target": "v0.12.0", "code": _code(admin, clock)})
    assert r.status_code == 409 and _err(r) == "UPDATE_TARGET_BLOCKED"
    assert "festgesetzt" in r.json()["error"]["message"]
    assert not (queue / "request.json").exists()


def test_start_without_2fa_is_refused(client, completed_setup, db, queue):
    _write_releases(queue, _release("v0.11.1"))
    r = client.post(API, json={"target": "v0.11.1", "code": "123456"})
    assert r.status_code == 403 and _err(r) == "UPDATE_NEEDS_2FA"
    assert not (queue / "request.json").exists()
    assert db.execute(select(AppUpdate)).first() is None


def test_start_needs_a_fresh_valid_code(client, admin, db, queue, clock):  # noqa: F811
    _write_releases(queue, _release("v0.11.1"))
    r = client.post(API, json={"target": "v0.11.1", "code": ""})
    assert r.status_code == 422 and r.json()["error"]["field"] == "code"
    r = client.post(API, json={"target": "v0.11.1", "code": "000000"})
    assert r.status_code == 401 and _err(r) == "MFA_CODE_INVALID"
    assert not (queue / "request.json").exists()
    assert "update.code_failed" in _actions(db)
    # Der Code, mit dem die Sitzung bestätigt wurde, gilt nicht noch einmal.
    clock.advance(seconds=-30)
    r = client.post(API, json={"target": "v0.11.1", "code": _code(admin, clock)})
    assert r.status_code == 401
    assert db.execute(select(AppUpdate)).first() is None


def test_unwritable_queue_is_reported(client, admin, db, queue, clock, monkeypatch):  # noqa: F811
    _write_releases(queue, _release("v0.11.1"))

    def boom(*_a, **_kw):
        raise PermissionError("nur lesbar")

    monkeypatch.setattr(updates_service.os, "replace", boom)
    r = client.post(API, json={"target": "v0.11.1", "code": _code(admin, clock)})
    assert r.status_code == 409 and _err(r) == "UPDATER_MISSING"
    db.expire_all()
    assert db.execute(select(AppUpdate)).first() is None
    assert list(queue.glob("request.json*")) == []


# --- Rückmeldung des Dienstes -----------------------------------------------------


def _start(client, secret, queue, clock) -> str:
    _write_releases(queue, _release("v0.11.1"))
    r = client.post(API, json={"target": "v0.11.1", "code": _code(secret, clock)})
    assert r.status_code == 201, r.text
    return r.json()["data"]["uuid"]


def test_status_running_then_succeeded(client, admin, db, queue, clock):  # noqa: F811
    uid = _start(client, admin, queue, clock)
    _write_status(queue, uid, "running", message="Update auf v0.11.1 läuft (Sicherung, Bauen, Start).", backup=None)
    out = client.get(f"{API}/{uid}").json()["data"]
    assert out["status"] == "running" and "Sicherung" in out["message"]
    _write_status(queue, uid, "succeeded")
    out = client.get(f"{API}/{uid}").json()["data"]
    assert out["status"] == "succeeded" and out["finished_at"] and out["backup"].startswith("/srv/backups")
    assert "RESULT" in out["log_tail"]
    data = client.get(API).json()["data"]
    assert data["active"] is None and data["history"][0]["status"] == "succeeded"
    assert _actions(db).count("update.succeeded") == 1
    # Dieselbe Rückmeldung ein zweites Mal ändert nichts.
    client.get(API)
    assert _actions(db).count("update.succeeded") == 1


@pytest.mark.parametrize("state", ["failed", "rolled_back", "rejected"])
def test_final_states_free_the_slot(client, admin, db, queue, clock, state):  # noqa: F811
    uid = _start(client, admin, queue, clock)
    _write_status(queue, uid, state, message="Start von v0.11.1 gescheitert, v0.11.0 läuft wieder")
    assert client.get(f"{API}/{uid}").json()["data"]["status"] == state
    clock.advance(seconds=30)
    r = client.post(API, json={"target": "v0.11.1", "code": _code(admin, clock)})
    assert r.status_code == 201, r.text


def test_status_of_another_request_is_ignored(client, admin, queue, clock):  # noqa: F811
    uid = _start(client, admin, queue, clock)
    _write_status(queue, "3f6c1a52-9d4e-4b8e-a1f0-6c2b7e9d1a55", "succeeded")
    out = client.get(f"{API}/{uid}").json()["data"]
    assert out["status"] == "queued" and out["log_tail"] is None


@pytest.mark.parametrize("content", ["kaputt", '{"format": 1, "request_id": "x", "state": "erfunden"}'])
def test_broken_status_file_is_ignored(client, admin, queue, clock, content):  # noqa: F811
    uid = _start(client, admin, queue, clock)
    (queue / "status.json").write_text(content, encoding="utf-8")
    assert client.get(f"{API}/{uid}").json()["data"]["status"] == "queued"


def test_stale_request_fails_after_two_hours(client, admin, db, queue, clock, monkeypatch):  # noqa: F811
    uid = _start(client, admin, queue, clock)
    later = updates_service.now() + timedelta(hours=3)
    monkeypatch.setattr(updates_service, "now", lambda: later)
    out = client.get(f"{API}/{uid}").json()["data"]
    assert out["status"] == "failed" and "Keine Rückmeldung" in out["message"]


def test_nightly_run_shows_up_in_history(client, admin, queue):
    _write_releases(queue)
    _write_status(queue, "auto-20261220030000", "succeeded")
    data = client.get(API).json()["data"]
    assert len(data["history"]) == 1
    row = data["history"][0]
    assert row["kind"] == "auto" and row["status"] == "succeeded" and row["requested_by"] is None
    assert len(client.get(API).json()["data"]["history"]) == 1


def test_unknown_update_is_404(client, admin, queue):
    assert client.get(f"{API}/3f6c1a52-9d4e-4b8e-a1f0-6c2b7e9d1a55").status_code == 404
    assert client.get(f"{API}/kein-uuid").status_code == 404


# --- Nicht über MCP ---------------------------------------------------------------


def test_updates_are_not_an_mcp_tool():
    from app.services import mcp_tools

    names = " ".join(str(n).lower() for n in dir(mcp_tools))
    text = (mcp_tools.__file__ and open(mcp_tools.__file__, encoding="utf-8").read().lower()) or ""
    assert "admin/updates" not in text and "app_update" not in text and "update_app" not in names
