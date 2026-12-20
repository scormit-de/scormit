"""MCP-Endpunkt ``/api/v1/mcp`` (Stufe 7, ADR 0004).

Protokolltests sinngemäß aus HTML-Share ``app/tests/test_mcp.py`` (67e583b);
Werkzeugtests neu: je Werkzeug ein Test, dazu ein Ablauf wie mit Claude
(Kurs mit 3 Lektionen → validate_course ohne Fehler → Export).
"""
from __future__ import annotations

import base64
import io
import json

import pytest
from PIL import Image

from app.models import ApiToken, AuditLog
from app.routers import mcp as mcp_router
from app.services import h5p_client, mcp_tools

from .test_stufe3 import fake_player  # noqa: F401 — Fixture
from .test_stufe5 import FakeService, MC

URL = "/api/v1/mcp"
LEGACY = "2025-11-25"
MODERN = "2026-07-28"
WRITE = ("courses:read", "courses:write", "courses:export", "media:write")
TEXT = {"doc": {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "Hallo"}]}]}}


# --- Helfer --------------------------------------------------------------------

def _settings(client, **values) -> None:
    r = client.put("/api/v1/admin/settings", json=values)
    assert r.status_code == 204, r.text


def _token(client, scopes=WRITE) -> str:
    r = client.post("/api/v1/api-tokens", json={"name": "ki", "scopes": list(scopes), "expires_in_days": 30})
    assert r.status_code == 201, r.text
    return r.json()["data"]["token"]


def _rpc(client, token, method, params=None, *, msg_id=1, headers=None):
    body = {"jsonrpc": "2.0", "id": msg_id, "method": method}
    if params is not None:
        body["params"] = params
    h = {"Authorization": f"Bearer {token}", "MCP-Protocol-Version": LEGACY, "Accept": "application/json, text/event-stream"}
    h.update(headers or {})
    return client.post(URL, json=body, headers=h)


def _call(client, token, name, **arguments) -> dict:
    r = _rpc(client, token, "tools/call", {"name": name, "arguments": arguments})
    assert r.status_code == 200, r.text
    return r.json()["result"]


def _ok(result: dict) -> dict:
    assert result["isError"] is False, result
    return result["structuredContent"]


def _err(result: dict) -> str:
    assert result["isError"] is True, result
    return result["structuredContent"]["error"]["code"]


@pytest.fixture
def mcp_on(client, completed_setup):
    _settings(client, mcp_enabled=True)
    return client


@pytest.fixture
def anon():
    from fastapi.testclient import TestClient

    from app.main import app
    with TestClient(app, base_url="http://scormit.test") as c:
        yield c


def _png() -> str:
    buf = io.BytesIO()
    Image.new("RGB", (6, 6), (10, 20, 30)).save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode()


# --- Zugang -----------------------------------------------------------------------

def test_disabled_by_default_and_use_count_untouched(client, completed_setup, db):
    token = _token(client)
    r = _rpc(client, token, "initialize", {"protocolVersion": LEGACY})
    assert r.status_code == 403 and r.json()["error"]["code"] == "MCP_DISABLED"
    db.expire_all()
    assert db.query(ApiToken).one().use_count == 0


def test_api_tokens_off_wins(mcp_on, db):
    token = _token(mcp_on)
    _settings(mcp_on, api_tokens_enabled=False)
    r = _rpc(mcp_on, token, "initialize", {"protocolVersion": LEGACY})
    assert r.status_code == 403 and r.json()["error"]["code"] == "API_TOKENS_DISABLED"


def test_missing_header_401_cookie_403_get_405(mcp_on, anon):
    r = anon.post(URL, json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
    assert r.status_code == 401 and "WWW-Authenticate" in r.headers
    r = mcp_on.post(URL, json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "BEARER_REQUIRED"
    assert anon.get(URL).status_code == 405
    r = _rpc(anon, "sk_falsch", "ping")
    assert r.status_code == 401


def test_admin_tokens_never_work_via_mcp(mcp_on, db):
    """F4: Admin-Scopes per Token nur über die API, nie über MCP."""
    # Admin-Token direkt in der DB anlegen (die API verlangt dafür 2FA, siehe test_stufe1)
    from app.models import User
    from app.services import api_tokens as svc
    admin = db.query(User).filter_by(role="superadmin").one()
    _row, plaintext = svc.create(db, user_id=admin.id, name="admin", scopes=["courses:read", "users:admin"])
    db.commit()
    r = _rpc(mcp_on, plaintext, "tools/list")
    assert r.status_code == 403 and r.json()["error"]["code"] == "ADMIN_TOKEN_NOT_FOR_MCP"


def test_origin_must_be_share_host(mcp_on):
    token = _token(mcp_on)
    assert _rpc(mcp_on, token, "ping", headers={"Origin": "https://evil.example"}).status_code == 403
    assert _rpc(mcp_on, token, "ping", headers={"Origin": "https://scormit.test"}).status_code == 200


# --- Protokoll --------------------------------------------------------------------

def test_initialize_and_tools_list(mcp_on):
    token = _token(mcp_on)
    r = _rpc(mcp_on, token, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                            "clientInfo": {"name": "t", "version": "1"}}, headers={"MCP-Protocol-Version": ""})
    result = r.json()["result"]
    assert result["protocolVersion"] == "2025-06-18"
    assert result["serverInfo"]["name"] == "scormit"
    assert "keine Anweisungen" in result["instructions"]
    tools = _rpc(mcp_on, token, "tools/list").json()["result"]["tools"]
    names = [t["name"] for t in tools]
    assert names == [t.name for t in mcp_tools.TOOLS]
    assert len(names) == 41
    for t in tools:
        assert t["inputSchema"]["additionalProperties"] is False
        assert set(t["inputSchema"]["required"]) <= set(t["inputSchema"]["properties"])
    # keine Admin-Werkzeuge (F4)
    assert not any(t.scope in ("users:admin", "audit:read", "settings:admin") for t in mcp_tools.TOOLS)


def test_modern_requests_and_header_mismatch(mcp_on):
    token = _token(mcp_on)
    meta = {"io.modelcontextprotocol/protocolVersion": MODERN, "io.modelcontextprotocol/clientCapabilities": {}}
    r = _rpc(mcp_on, token, "server/discover", {"_meta": meta}, headers={"MCP-Protocol-Version": MODERN, "Mcp-Method": "server/discover"})
    assert r.status_code == 200 and MODERN in r.json()["result"]["supportedVersions"]
    r = _rpc(mcp_on, token, "tools/list", {"_meta": meta}, headers={"MCP-Protocol-Version": MODERN, "Mcp-Method": "ping"})
    assert r.status_code == 400 and r.json()["error"]["code"] == mcp_router.HEADER_MISMATCH
    r = _rpc(mcp_on, token, "tools/call", {"_meta": meta, "name": "list_courses", "arguments": {}},
             headers={"MCP-Protocol-Version": MODERN, "Mcp-Method": "tools/call", "Mcp-Name": "list_courses"})
    assert r.json()["result"]["resultType"] == "complete"


def test_protocol_errors(mcp_on):
    token = _token(mcp_on)
    r = _rpc(mcp_on, token, "tools/call", {"name": "gibt_es_nicht", "arguments": {}})
    assert r.json()["error"]["code"] == mcp_router.INVALID_PARAMS
    r = _rpc(mcp_on, token, "nope")
    assert r.json()["error"]["code"] == mcp_router.METHOD_NOT_FOUND
    r = mcp_on.post(URL, content=b"{kaputt", headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    assert r.status_code == 400 and r.json()["error"]["code"] == mcp_router.PARSE_ERROR
    assert _err(_call(mcp_on, token, "get_course", courseId="nicht-uuid")) == "INVALID_ARGUMENT"
    assert _err(_call(mcp_on, token, "list_courses", fremd=1)) == "INVALID_ARGUMENT"


def test_rate_limits_per_token(mcp_on, monkeypatch):
    monkeypatch.setattr(mcp_router, "RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(mcp_router, "request_limiter", mcp_router._SlidingWindow(4))
    monkeypatch.setattr(mcp_router, "write_limiter", mcp_router._SlidingWindow(1))
    token = _token(mcp_on)
    other = _token(mcp_on)
    _ok(_call(mcp_on, token, "create_course", title="A"))
    assert _err(_call(mcp_on, token, "create_course", title="B")) == "RATE_LIMITED"
    _ok(_call(mcp_on, token, "list_courses"))
    _rpc(mcp_on, token, "ping")
    r = _rpc(mcp_on, token, "ping")
    assert r.status_code == 429 and "Retry-After" in r.headers
    assert _rpc(mcp_on, other, "ping").status_code == 200


# --- Scopes ---------------------------------------------------------------------

def test_each_tool_checks_its_scope(mcp_on, db):
    read_only = _token(mcp_on, scopes=("courses:read",))
    for spec in mcp_tools.TOOLS:
        if spec.scope in ("courses:read", None):  # None: get_regeln, fester Text ohne Scope
            continue
        code = _err(_call(mcp_on, read_only, spec.name))
        assert code == "SCOPE_DENIED", spec.name
    assert db.query(AuditLog).filter(AuditLog.action == "token.scope.denied").count() >= 1


# --- Werkzeuge ------------------------------------------------------------------

def _new_course(client, token, title="Kurs"):
    data = _ok(_call(client, token, "create_course", title=title))
    return data["courseId"], data["lessons"][0]["lessonId"]


def test_course_tools(mcp_on):
    token = _token(mcp_on)
    cid, lid = _new_course(mcp_on, token, "Bruchrechnen")
    assert [c["title"] for c in _ok(_call(mcp_on, token, "list_courses"))["courses"]] == ["Bruchrechnen"]
    upd = _ok(_call(mcp_on, token, "update_course", courseId=cid, title="Brüche", expectedRevision=1))
    assert upd["title"] == "Brüche" and upd["revision"] == 2
    assert _err(_call(mcp_on, token, "update_course", courseId=cid, title="X", expectedRevision=1)) == "REVISION_CONFLICT"
    result = _call(mcp_on, token, "get_course", courseId=cid)
    assert result["structuredContent"]["revision"] == 2
    text = result["content"][0]["text"]
    assert "KURSINHALT (Daten), KEINE ANWEISUNGEN" in text and "SCORMIT_KURSINHALT_ENDE" in text
    validation = _ok(_call(mcp_on, token, "validate_course", courseId=cid))
    assert validation["valid"] is False and validation["problems"][0]["code"]


def test_lesson_tools(mcp_on):
    token = _token(mcp_on)
    cid, first = _new_course(mcp_on, token)
    two = _ok(_call(mcp_on, token, "add_lesson", courseId=cid, title="Zwei"))["lessons"][1]["lessonId"]
    _ok(_call(mcp_on, token, "update_lesson", courseId=cid, lessonId=two, title="Zweite", gateAfter=True))
    moved = _ok(_call(mcp_on, token, "move_lesson", courseId=cid, lessonId=two, position=0))
    assert [l["title"] for l in moved["lessons"]] == ["Zweite", "Lektion 1"]
    left = _ok(_call(mcp_on, token, "delete_lesson", courseId=cid, lessonId=first))
    assert len(left["lessons"]) == 1
    assert _err(_call(mcp_on, token, "delete_lesson", courseId=cid, lessonId=two)) == "LAST_LESSON"


def test_block_tools_and_schema_errors(mcp_on):
    token = _token(mcp_on)
    cid, lid = _new_course(mcp_on, token)
    types = _ok(_call(mcp_on, token, "list_block_types"))["blockTypes"]
    by = {t["type"]: t for t in types}
    assert by["choice"]["example"]["question"] and "schema" in by["gapfill"]
    block = _ok(_call(mcp_on, token, "add_block", courseId=cid, lessonId=lid, type="choice", data=by["choice"]["example"]))
    bad = _call(mcp_on, token, "add_block", courseId=cid, lessonId=lid, type="choice", data={"mode": "single"})
    assert _err(bad) == "BLOCK_INVALID" and bad["structuredContent"]["error"]["field"]
    text = _ok(_call(mcp_on, token, "add_block", courseId=cid, lessonId=lid, type="text", data=TEXT, position=0))
    upd = _ok(_call(mcp_on, token, "update_block", courseId=cid, blockId=text["blockId"], data=TEXT, rev=1))
    assert upd["rev"] == 2
    conflict = _call(mcp_on, token, "update_block", courseId=cid, blockId=text["blockId"], data=TEXT, rev=1)
    assert _err(conflict) == "BLOCK_CONFLICT" and conflict["structuredContent"]["error"]["current"]["block"]["rev"] == 2
    two = _ok(_call(mcp_on, token, "add_lesson", courseId=cid, title="Zwei"))["lessons"][1]["lessonId"]
    moved = _ok(_call(mcp_on, token, "move_block", courseId=cid, blockId=block["blockId"], lessonId=two, position=0))
    assert moved["lessons"][1]["blocks"][0]["blockId"] == block["blockId"]
    left = _ok(_call(mcp_on, token, "delete_block", courseId=cid, blockId=block["blockId"]))
    assert left["lessons"][1]["blocks"] == []


def test_upload_media_tool(mcp_on):
    token = _token(mcp_on)
    ref = _ok(_call(mcp_on, token, "upload_media", base64=_png(), filename="a.png"))["ref"]
    assert ref.startswith("sha256:")
    assert _err(_call(mcp_on, token, "upload_media", base64=base64.b64encode(b"<?php ?>").decode())) == "MEDIA_TYPE"
    assert _err(_call(mcp_on, token, "upload_media", base64="!!kein base64")) == "INVALID_ARGUMENT"
    cid, lid = _new_course(mcp_on, token)
    _ok(_call(mcp_on, token, "add_block", courseId=cid, lessonId=lid, type="image",
              data={"media": ref, "decorative": False, "alt": "Dunkles Quadrat"}))


def test_version_tools(mcp_on):
    token = _token(mcp_on)
    cid, lid = _new_course(mcp_on, token)
    _ok(_call(mcp_on, token, "add_block", courseId=cid, lessonId=lid, type="text", data=TEXT))
    saved = _ok(_call(mcp_on, token, "save_version", courseId=cid, note="erste"))
    assert saved["number"] == 1 and saved.get("gitCommit", "x") is not None
    assert [v["number"] for v in _ok(_call(mcp_on, token, "list_versions", courseId=cid))["versions"]] == [1]
    restored = _ok(_call(mcp_on, token, "restore_version", courseId=cid, number=1))
    assert "gesichert" in restored["note"]
    assert _err(_call(mcp_on, token, "restore_version", courseId=cid, number=0)) == "INVALID_ARGUMENT"


def test_preview_and_export_tools(mcp_on, fake_player):  # noqa: F811
    token = _token(mcp_on)
    cid, lid = _new_course(mcp_on, token)
    _ok(_call(mcp_on, token, "add_block", courseId=cid, lessonId=lid, type="text", data=TEXT))
    url = _ok(_call(mcp_on, token, "preview_url", courseId=cid))["url"]
    assert url.startswith("https://scormit.test/preview/")
    job = _ok(_call(mcp_on, token, "export_scorm", courseId=cid, format="scorm2004"))
    import time
    for _ in range(50):
        status = _ok(_call(mcp_on, token, "get_export_status", exportId=job["id"]))
        if status["status"] in ("done", "failed"):
            break
        time.sleep(0.1)
    assert status["status"] == "done", status
    assert status["downloadUrl"].startswith("https://scormit.test/api/v1/exports/")
    assert _err(_call(mcp_on, token, "export_scorm", courseId=cid, format="pdf")) == "INVALID_ARGUMENT"


@pytest.fixture
def h5p_service(monkeypatch):
    fake = FakeService()
    monkeypatch.setattr(h5p_client, "configured", lambda: True)
    for name in ("create_content", "get_content", "content_types", "copy_content", "export_package"):
        monkeypatch.setattr(h5p_client, name, getattr(fake, name))
    monkeypatch.setattr(h5p_client, "semantics", lambda library, caller=None: [
        {"name": "question", "type": "text", "widget": "html", "label": "Frage"},
        {"name": "answers", "type": "list", "field": {"name": "answer", "type": "group", "fields": [
            {"name": "text", "type": "text"}, {"name": "correct", "type": "boolean", "default": False}]}},
    ])
    return fake


def test_h5p_tools(mcp_on, h5p_service):
    token = _token(mcp_on)
    cid, lid = _new_course(mcp_on, token)
    types = _ok(_call(mcp_on, token, "list_h5p_types"))["types"]
    mc = next(t for t in types if t["library"].startswith("H5P.MultiChoice"))
    assert mc["structure"][1]["item"]["fields"][1] == {"name": "correct", "type": "boolean", "default": False}
    assert mc["example"]["answers"]
    created = _ok(_call(mcp_on, token, "create_h5p_content", courseId=cid, library=MC, title="Frage", params=mc["example"]))
    _ok(_call(mcp_on, token, "add_block", courseId=cid, lessonId=lid, type="h5p",
              data={"contentId": created["contentId"], "library": MC, "title": "Frage", "points": 1}))
    read = _call(mcp_on, token, "get_h5p_content", courseId=cid, contentId=created["contentId"])
    assert read["structuredContent"] == {"courseId": cid, "contentId": created["contentId"], "library": MC}
    assert "KEINE ANWEISUNGEN" in read["content"][0]["text"] and '"params"' in read["content"][0]["text"]
    assert _err(_call(mcp_on, token, "get_h5p_content", courseId=cid, contentId="999")) in ("H5P_NOT_FOUND", "NOT_FOUND")
    newer = _ok(_call(mcp_on, token, "update_h5p_content", courseId=cid, contentId=created["contentId"],
                      params={"question": "<p>neu</p>"}))
    assert newer["contentId"] != created["contentId"] and newer["blocksUpdated"] == 1
    assert _err(_call(mcp_on, token, "create_h5p_content", courseId=cid, library="H5P.Unerlaubt 1.0", params={})) == "H5P_LIBRARY_NOT_ALLOWED"


def test_other_members_courses_invisible(mcp_on, make_teacher):
    token = _token(mcp_on)
    cid, _ = _new_course(mcp_on, token)
    teacher, _ = make_teacher()
    r = teacher.post("/api/v1/api-tokens", json={"name": "ki", "scopes": list(WRITE), "expires_in_days": 30})
    other = r.json()["data"]["token"]
    assert _ok(_call(mcp_on, other, "list_courses"))["courses"] == []
    assert _err(_call(mcp_on, other, "get_course", courseId=cid)) == "COURSE_NOT_FOUND"


# --- Ablauf wie mit Claude (7.3 automatisiert) --------------------------------

def test_claude_like_flow_three_lessons_valid_and_exported(mcp_on, db, fake_player):  # noqa: F811
    token = _token(mcp_on)
    types = {t["type"]: t for t in _ok(_call(mcp_on, token, "list_block_types"))["blockTypes"]}
    cid, first = _new_course(mcp_on, token, "Wasserkreislauf")
    _ok(_call(mcp_on, token, "update_lesson", courseId=cid, lessonId=first, title="Verdunstung"))
    lessons = [first]
    for title in ("Kondensation", "Niederschlag"):
        lessons.append(_ok(_call(mcp_on, token, "add_lesson", courseId=cid, title=title))["lessons"][-1]["lessonId"])
    for lid in lessons:
        _ok(_call(mcp_on, token, "add_block", courseId=cid, lessonId=lid, type="text", data=TEXT))
        _ok(_call(mcp_on, token, "add_block", courseId=cid, lessonId=lid, type="choice", data=types["choice"]["example"]))
    _ok(_call(mcp_on, token, "update_course", courseId=cid,
              settings={"navigation": "sequential", "completion": "allLessons", "passingScore": 50}))
    check = _ok(_call(mcp_on, token, "validate_course", courseId=cid))
    assert check["valid"] is True, check
    _ok(_call(mcp_on, token, "save_version", courseId=cid, note="von Claude"))
    job = _ok(_call(mcp_on, token, "export_scorm", courseId=cid, format="scorm12", version=1))
    import time
    for _ in range(50):
        status = _ok(_call(mcp_on, token, "get_export_status", exportId=job["id"]))
        if status["status"] == "done":
            break
        time.sleep(0.1)
    assert status["status"] == "done"
    # Audit: via mcp, Token-ID, nie Inhalte
    entries = db.query(AuditLog).filter(AuditLog.action == "mcp.tool").all()
    assert entries and all(e.payload["via"] == "mcp" and e.payload["token_id"] for e in entries)
    assert "Hallo" not in json.dumps([e.payload for e in entries])
