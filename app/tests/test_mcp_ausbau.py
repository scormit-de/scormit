"""MCP-Ausbau (ADR 0007): Skills, ``get_regeln`` und die neuen Werkzeuge.

Protokolltests der Skills sinngemäß aus HTML-Share ``app/tests/test_mcp_skills.py``
(29822d4); Werkzeugtests neu.
"""
from __future__ import annotations

import base64
import hashlib
import importlib.util
import re
from pathlib import Path

import pytest
from sqlalchemy import text

from app.models import AuditLog, Course, RoleScope
from app.routers import mcp as mcp_router
from app.services import backups, mcp_skills, mcp_tools, role_scopes
from app.services import settings as settings_service

from .test_mcp import (  # noqa: F401 — Fixtures und Helfer
    LEGACY,
    MODERN,
    TEXT,
    WRITE,
    _call,
    _err,
    _new_course,
    _ok,
    _rpc,
    _token,
    anon,
    h5p_service,
    mcp_on,
)
from .test_stufe3 import _export, fake_player  # noqa: F401 — Fixture
from .test_stufe6 import _linked, share  # noqa: F401 — Fixture

URL = "/api/v1/mcp"
ALL = (*WRITE, "backups:write")
EXT = "io.modelcontextprotocol/skills"
OLD_COUNT = 24
NEW_TOOLS = ["get_regeln", "duplicate_course", "delete_course", "list_members", "get_block", "duplicate_block",
             "get_version", "media_limits", "htmlshare_status", "send_to_htmlshare", "backup_status",
             "request_backup", "set_backup_settings", "list_trash", "restore_course", "list_exports", "get_h5p_content"]
META = {"io.modelcontextprotocol/protocolVersion": MODERN, "io.modelcontextprotocol/clientCapabilities": {}}


def _modern(client, token, method, params=None, *, headers=None):
    h = {"MCP-Protocol-Version": MODERN, "Mcp-Method": method, **(headers or {})}
    return _rpc(client, token, method, {**(params or {}), "_meta": META}, headers=h)


def _read(client, token, uri, **headers):
    return _modern(client, token, "resources/read", {"uri": uri}, headers={"Mcp-Name": uri, **headers})


def _b64(value: str) -> str:
    return "=?base64?" + base64.b64encode(value.encode()).decode() + "?="


def _teacher_token(teacher, scopes=ALL) -> str:
    r = teacher.post("/api/v1/api-tokens", json={"name": "ki", "scopes": list(scopes), "expires_in_days": 30})
    assert r.status_code == 201, r.text
    return r.json()["data"]["token"]


# --- Werkzeugliste ----------------------------------------------------------------

def test_new_tools_follow_the_old_ones(mcp_on):
    token = _token(mcp_on)
    tools = _rpc(mcp_on, token, "tools/list").json()["result"]["tools"]
    names = [t["name"] for t in tools]
    assert names[OLD_COUNT:] == NEW_TOOLS
    by = {t["name"]: t for t in tools}
    assert by["delete_course"]["annotations"]["destructiveHint"] is True
    assert by["delete_course"]["inputSchema"]["required"] == ["courseId", "confirmTitle"]
    for name in ("get_regeln", "list_members", "get_block", "get_version", "media_limits", "htmlshare_status",
                 "backup_status"):
        assert by[name]["annotations"]["readOnlyHint"] is True, name
    # Mitglieder verwalten, Sicherung herunterladen/einspielen und Admin-Werkzeuge gibt es nicht.
    assert not {"add_member", "remove_member", "download_backup", "import_backup"} & set(names)
    scopes = {t.scope for t in mcp_tools.TOOLS}
    assert scopes == {None, "courses:read", "courses:write", "courses:export", "media:write", "backups:write"}


def test_write_limit_covers_every_changing_tool():
    assert {t.name for t in mcp_tools.TOOLS if not t.read_only} == mcp_tools.WRITE_TOOLS


# --- Skills: Protokoll ------------------------------------------------------------

def test_discover_declares_extension_and_cache_hints(mcp_on):
    token = _token(mcp_on)
    res = _modern(mcp_on, token, "server/discover").json()["result"]
    assert res["capabilities"]["resources"] == {}
    assert res["capabilities"]["extensions"] == {EXT: {}}
    assert "get_regeln" in res["instructions"]
    assert res["ttlMs"] >= 0 and res["cacheScope"] == "private"
    res = _modern(mcp_on, token, "tools/list").json()["result"]
    assert res["ttlMs"] >= 0 and res["cacheScope"] == "private"
    assert len(res["tools"]) == OLD_COUNT + len(NEW_TOOLS)
    # tools/call wird nicht zwischengespeichert
    res = _modern(mcp_on, token, "tools/call", {"name": "list_courses", "arguments": {}},
                  headers={"Mcp-Name": "list_courses"}).json()["result"]
    assert "ttlMs" not in res


def test_legacy_era_gets_tools_but_no_skills(mcp_on):
    token = _token(mcp_on)
    init = _rpc(mcp_on, token, "initialize", {"protocolVersion": LEGACY, "capabilities": {},
                                              "clientInfo": {"name": "t", "version": "1"}}).json()["result"]
    assert set(init["capabilities"]) == {"tools"}
    assert "get_regeln" in init["instructions"]
    for method in ("skills/list", "resources/list", "resources/read"):
        assert _rpc(mcp_on, token, method).json()["error"]["code"] == mcp_router.METHOD_NOT_FOUND
    listed = _ok(_call(mcp_on, token, "get_regeln"))["skills"]
    assert [s["name"] for s in listed] == [s.name for s in mcp_skills.SKILLS if s.name != "h5p-aufgaben"]


def test_skills_list_matches_delivered_bytes(mcp_on):
    token = _token(mcp_on)
    res = _modern(mcp_on, token, "skills/list").json()["result"]
    assert res["cacheScope"] == "private"
    names = [s["frontmatter"]["name"] for s in res["skills"]]
    assert names == ["kurs-bauen", "kurs-pruefen", "kurs-veroeffentlichen", "kurse-aufraeumen"]
    for skill in res["skills"]:
        assert re.fullmatch(r"[a-z0-9-]+", skill["frontmatter"]["name"])
        item = skill["resources"][0]
        assert item["uri"] == skill["uri"] == f"skill://{skill['frontmatter']['name']}/SKILL.md"
        got = _read(mcp_on, token, item["uri"]).json()["result"]["contents"][0]
        data = got["text"].encode("utf-8")
        assert got["mimeType"] == "text/markdown"
        assert item["size"] == len(data)
        assert item["digest"] == "sha256:" + hashlib.sha256(data).hexdigest()
        assert got["text"].startswith(f"---\nname: {skill['frontmatter']['name']}\ndescription: \"")
        one = _modern(mcp_on, token, "skills/get", {"uri": item["uri"]}).json()["result"]["skill"]
        assert one == skill


def test_resources_list_and_errors(mcp_on):
    token = _token(mcp_on)
    res = _modern(mcp_on, token, "resources/list").json()["result"]
    assert [r["name"] for r in res["resources"]] == ["kurs-bauen", "kurs-pruefen", "kurs-veroeffentlichen",
                                                    "kurse-aufraeumen"]
    assert all(r["mimeType"] == "text/markdown" and r["size"] > 200 for r in res["resources"])
    for method in ("resources/list", "skills/list"):
        assert _modern(mcp_on, token, method, {"cursor": "x"}).json()["error"]["code"] == mcp_router.INVALID_PARAMS
    for uri in ("skill://gibt-es-nicht/SKILL.md", "skill://kurs-bauen/andere.md", "skill://kurs-bauen/../x",
                "file:///etc/passwd", "skill://h5p-aufgaben/SKILL.md"):
        r = _read(mcp_on, token, _b64(uri) if "/.." in uri else uri)
        if "/.." in uri:
            r = _modern(mcp_on, token, "resources/read", {"uri": uri}, headers={"Mcp-Name": _b64(uri)})
        assert r.json()["error"]["code"] == mcp_router.INVALID_PARAMS, uri
        assert r.json()["error"]["message"] == "Resource not found"


def test_resources_read_needs_matching_name_header(mcp_on):
    token = _token(mcp_on)
    uri = "skill://kurs-bauen/SKILL.md"
    r = _modern(mcp_on, token, "resources/read", {"uri": uri})
    assert r.status_code == 400 and r.json()["error"]["code"] == mcp_router.HEADER_MISMATCH
    r = _modern(mcp_on, token, "resources/read", {"uri": uri}, headers={"Mcp-Name": "skill://kurs-pruefen/SKILL.md"})
    assert r.status_code == 400 and r.json()["error"]["code"] == mcp_router.HEADER_MISMATCH
    assert _modern(mcp_on, token, "resources/read", {"uri": uri}, headers={"Mcp-Name": _b64(uri)}).status_code == 200


def test_skill_needs_token_but_no_scope(mcp_on, anon):  # noqa: F811
    r = anon.post(URL, json={"jsonrpc": "2.0", "id": 1, "method": "skills/list", "params": {"_meta": META}},
                  headers={"MCP-Protocol-Version": MODERN, "Mcp-Method": "skills/list"})
    assert r.status_code == 401
    token = _token(mcp_on, scopes=("media:write",))
    assert _read(mcp_on, token, "skill://kurs-bauen/SKILL.md").status_code == 200
    assert _ok(_call(mcp_on, token, "get_regeln"))["skills"]


# --- Skills: Inhalt ---------------------------------------------------------------

def test_h5p_skill_only_when_h5p_is_available(mcp_on, h5p_service):  # noqa: F811
    token = _token(mcp_on)
    names = [s["name"] for s in _ok(_call(mcp_on, token, "get_regeln"))["skills"]]
    assert names == [s.name for s in mcp_skills.SKILLS]
    assert "update_h5p_content" in _read(mcp_on, token, "skill://h5p-aufgaben/SKILL.md").json()["result"]["contents"][0]["text"]


def test_skills_name_only_real_tools_and_follow_the_instance(mcp_on, db, share, monkeypatch):  # noqa: F811
    for spec in mcp_skills.SKILLS:
        body = mcp_skills.body(db, spec)
        for word in re.findall(r"`([a-z0-9]+(?:_[a-z0-9]+)+)`", body):
            assert word in mcp_tools.TOOLS_BY_NAME, f"{spec.name}: {word}"
        assert "{{" not in body and "{%" not in body
    # mit HTML-Share verbunden (Fixture ``share``) → Abschnitt zum Senden
    publish = mcp_skills.body(db, mcp_skills.by_name(db, "kurs-veroeffentlichen"))
    assert "send_to_htmlshare" in publish
    settings_service.set_value(db, "htmlshare_url", "")
    db.commit()
    assert "send_to_htmlshare" not in mcp_skills.body(db, mcp_skills.by_name(db, "kurs-veroeffentlichen"))
    # Frist des Papierkorbs und Sicherung kommen aus den Einstellungen
    settings_service.set_value(db, "cleanup_soft_delete_days", 12)
    db.commit()
    cleanup = mcp_skills.body(db, mcp_skills.by_name(db, "kurse-aufraeumen"))
    assert "Nach 12 Tagen" in cleanup and "request_backup" in cleanup
    monkeypatch.setattr(backups, "enabled", lambda db: False)
    assert "request_backup" not in mcp_skills.body(db, mcp_skills.by_name(db, "kurse-aufraeumen"))


def test_get_regeln_returns_plain_text(mcp_on):
    token = _token(mcp_on)
    result = _call(mcp_on, token, "get_regeln", skill="kurs-bauen")
    assert result["isError"] is False and result["structuredContent"] == {"name": "kurs-bauen"}
    body = result["content"][0]["text"]
    assert body.startswith("# Kurs in ") and "list_block_types" in body
    assert "SCORMIT_KURSINHALT" not in body and not body.startswith("---")
    assert _err(_call(mcp_on, token, "get_regeln", skill="gibt-es-nicht")) == "NOT_FOUND"
    assert _err(_call(mcp_on, token, "get_regeln", skill=7)) == "INVALID_ARGUMENT"


# --- Kurse ------------------------------------------------------------------------

def test_duplicate_and_delete_course(mcp_on, db):
    token = _token(mcp_on)
    cid, lid = _new_course(mcp_on, token, "Brüche")
    _ok(_call(mcp_on, token, "add_block", courseId=cid, lessonId=lid, type="text", data=TEXT))
    copy = _ok(_call(mcp_on, token, "duplicate_course", courseId=cid))
    assert copy["title"] == "Kopie von Brüche" and copy["courseId"] != cid
    assert copy["lessons"][0]["lessonId"] != lid and len(copy["lessons"][0]["blocks"]) == 1

    wrong = _call(mcp_on, token, "delete_course", courseId=copy["courseId"], confirmTitle="Brüche")
    assert _err(wrong) == "TITLE_MISMATCH"
    assert _err(_call(mcp_on, token, "delete_course", courseId=copy["courseId"])) == "TITLE_MISMATCH"
    assert len(_ok(_call(mcp_on, token, "list_courses"))["courses"]) == 2
    gone = _ok(_call(mcp_on, token, "delete_course", courseId=copy["courseId"], confirmTitle="Kopie von Brüche"))
    assert gone["trashed"] is True and "30 Tagen" in gone["hint"]
    assert [c["title"] for c in _ok(_call(mcp_on, token, "list_courses"))["courses"]] == ["Brüche"]
    db.expire_all()
    assert db.get(Course, copy["courseId"]).deleted_at is not None  # Papierkorb, nicht weg
    assert _err(_call(mcp_on, token, "delete_course", courseId=copy["courseId"], confirmTitle="x")) == "COURSE_NOT_FOUND"
    actions = [a.payload.get("tool") for a in db.query(AuditLog).filter(AuditLog.action == "mcp.tool")]
    assert "delete_course" in actions and "duplicate_course" in actions
    assert db.query(AuditLog).filter(AuditLog.action == "course.deleted").count() == 1


def test_roles_per_course_hold_for_new_tools(mcp_on, make_teacher):
    token = _token(mcp_on)
    cid, lid = _new_course(mcp_on, token, "Gemeinsam")
    block = _ok(_call(mcp_on, token, "add_block", courseId=cid, lessonId=lid, type="text", data=TEXT))
    teacher, uid = make_teacher()
    other = _teacher_token(teacher)
    # kein Mitglied: nichts zu sehen
    for name, extra in (("list_members", {}), ("duplicate_course", {}), ("get_version", {"number": 1}),
                        ("get_block", {"blockId": block["blockId"]}), ("delete_course", {"confirmTitle": "Gemeinsam"})):
        assert _err(_call(mcp_on, other, name, courseId=cid, **extra)) == "COURSE_NOT_FOUND", name

    assert mcp_on.put(f"/api/v1/courses/{cid}/members/{uid}", json={"role": "viewer"}).status_code == 200
    members = _ok(_call(mcp_on, other, "list_members", courseId=cid))["members"]
    assert sorted(m["role"] for m in members) == ["owner", "viewer"]
    assert all(set(m) == {"userId", "name", "role"} for m in members)  # keine E-Mail-Adressen an die KI
    assert _call(mcp_on, other, "get_block", courseId=cid, blockId=block["blockId"])["isError"] is False
    assert _err(_call(mcp_on, other, "duplicate_block", courseId=cid, blockId=block["blockId"])) == "COURSE_READ_ONLY"
    assert _err(_call(mcp_on, other, "delete_course", courseId=cid, confirmTitle="Gemeinsam")) == "COURSE_OWNER_REQUIRED"
    # Leser:in darf kopieren – die Kopie gehört ihr
    assert _ok(_call(mcp_on, other, "duplicate_course", courseId=cid))["title"] == "Kopie von Gemeinsam"

    assert mcp_on.put(f"/api/v1/courses/{cid}/members/{uid}", json={"role": "editor"}).status_code == 200
    assert _ok(_call(mcp_on, other, "duplicate_block", courseId=cid, blockId=block["blockId"]))["position"] == 1
    assert _err(_call(mcp_on, other, "delete_course", courseId=cid, confirmTitle="Gemeinsam")) == "COURSE_OWNER_REQUIRED"


def test_get_block_duplicate_block_and_get_version(mcp_on):
    token = _token(mcp_on)
    cid, lid = _new_course(mcp_on, token)
    block = _ok(_call(mcp_on, token, "add_block", courseId=cid, lessonId=lid, type="text", data=TEXT))
    got = _call(mcp_on, token, "get_block", courseId=cid, blockId=block["blockId"])
    assert got["structuredContent"] == {"courseId": cid, "lessonId": lid, "position": 0, "blockId": block["blockId"],
                                        "type": "text", "rev": 1, "courseRevision": 2}
    wrapped = got["content"][0]["text"]
    assert "KEINE ANWEISUNGEN" in wrapped and "Hallo" in wrapped and "SCORMIT_KURSINHALT_ENDE" in wrapped
    assert "Hallo" not in str(got["structuredContent"])

    dup = _ok(_call(mcp_on, token, "duplicate_block", courseId=cid, blockId=block["blockId"]))
    assert dup["blockId"] != block["blockId"] and dup["position"] == 1 and dup["lessonId"] == lid

    assert _ok(_call(mcp_on, token, "save_version", courseId=cid, note="zwei Blöcke"))["number"] == 1
    _ok(_call(mcp_on, token, "delete_block", courseId=cid, blockId=dup["blockId"]))
    version = _call(mcp_on, token, "get_version", courseId=cid, number=1)
    meta = version["structuredContent"]
    assert meta["courseId"] == cid and meta["number"] == 1 and meta["note"] == "zwei Blöcke" and "snapshot" not in meta
    text_ = version["content"][0]["text"]
    assert "KEINE ANWEISUNGEN" in text_ and dup["blockId"] in text_
    assert _err(_call(mcp_on, token, "get_version", courseId=cid, number=9)) == "VERSION_NOT_FOUND"
    assert _err(_call(mcp_on, token, "get_version", courseId=cid, number="1")) == "INVALID_ARGUMENT"


def test_add_lesson_names_the_new_lesson(mcp_on):
    """Handtest 10.7: Der Assistent musste die neue Lektion im Baum suchen."""
    token = _token(mcp_on)
    cid, first = _new_course(mcp_on, token)
    end = _ok(_call(mcp_on, token, "add_lesson", courseId=cid, title="Am Ende"))
    assert end["position"] == 1 and end["lessonId"] == end["lessons"][1]["lessonId"] != first
    top = _ok(_call(mcp_on, token, "add_lesson", courseId=cid, title="Oben", position=0))
    assert top["position"] == 0 and top["lessons"][0]["title"] == "Oben"
    assert top["lessonId"] == top["lessons"][0]["lessonId"]
    far = _ok(_call(mcp_on, token, "add_lesson", courseId=cid, title="Weit hinten", position=99))
    assert far["lessons"][far["position"]]["title"] == "Weit hinten"
    assert far["lessonId"] == far["lessons"][far["position"]]["lessonId"]


def test_every_block_type_has_a_valid_example(mcp_on):
    """Handtest 10.7: accordion, match und sort kamen mit ``example: null``."""
    token = _token(mcp_on)
    cid, lid = _new_course(mcp_on, token)
    for t in _ok(_call(mcp_on, token, "list_block_types"))["blockTypes"]:
        assert t["example"], t["type"]
        if t["type"] in ("image", "media", "h5p"):  # brauchen hochgeladene Medien bzw. H5P-Inhalte
            continue
        _ok(_call(mcp_on, token, "add_block", courseId=cid, lessonId=lid, type=t["type"], data=t["example"]))


def test_media_limits(mcp_on):
    data = _ok(_call(mcp_on, _token(mcp_on), "media_limits"))
    assert data["imageMaxMb"] == 10 and "avMaxMb" in data and "5 MB" in data["hint"]


# --- HTML-Share -------------------------------------------------------------------

def test_htmlshare_status_and_send(mcp_on, share, db, fake_player):  # noqa: F811
    token = _token(mcp_on)
    status = _ok(_call(mcp_on, token, "htmlshare_status"))
    assert status == {"configured": True, "status": None, "hint": status["hint"]} and "nicht mit HTML-Share" in status["hint"]

    cid, lid = _new_course(mcp_on, token, "Brüche")
    _ok(_call(mcp_on, token, "add_block", courseId=cid, lessonId=lid, type="text", data=TEXT))
    job, state = _export(mcp_on, cid, "scorm2004")
    assert state["status"] == "done", state
    assert _err(_call(mcp_on, token, "send_to_htmlshare", exportId=job["id"])) == "HTMLSHARE_NOT_LINKED"

    _linked(mcp_on, share, db)
    assert _ok(_call(mcp_on, token, "htmlshare_status"))["status"] == "confirmed"
    sent = _ok(_call(mcp_on, token, "send_to_htmlshare", exportId=job["id"]))
    assert sent["created"] is True and sent["pageVersion"] == 1
    again = _ok(_call(mcp_on, token, "send_to_htmlshare", exportId=job["id"]))
    assert (again["created"], again["pageId"], again["pageVersion"]) == (False, sent["pageId"], 2)

    html, _ = _export(mcp_on, cid, "html")
    assert _err(_call(mcp_on, token, "send_to_htmlshare", exportId=html["id"])) == "HTMLSHARE_FORMAT"
    # ohne courses:export geht beides nicht
    weak = _token(mcp_on, scopes=("courses:read", "courses:write"))
    assert _err(_call(mcp_on, weak, "htmlshare_status")) == "SCOPE_DENIED"
    assert _err(_call(mcp_on, weak, "send_to_htmlshare", exportId=job["id"])) == "SCOPE_DENIED"
    assert db.query(AuditLog).filter(AuditLog.action == "htmlshare.sent").count() == 2


def test_htmlshare_not_configured(mcp_on):
    token = _token(mcp_on)
    status = _ok(_call(mcp_on, token, "htmlshare_status"))
    assert status["configured"] is False and "email" not in status


# --- Konto-Sicherung ---------------------------------------------------------------

def test_backup_tools(mcp_on, db):
    token = _token(mcp_on, ALL)
    assert _err(_call(mcp_on, token, "request_backup")) == "BACKUP_EMPTY"
    _new_course(mcp_on, token, "Zu sichern")
    state = _ok(_call(mcp_on, token, "backup_status"))
    assert state["enabled"] is True and state["ownedCourses"] == 1 and state["items"] == []
    assert "Browser" in state["hint"]

    requested = _ok(_call(mcp_on, token, "request_backup"))
    assert requested["backup"]["status"] == "pending" and requested["backup"]["kind"] == "export"
    assert _err(_call(mcp_on, token, "request_backup")) == "BACKUP_RUNNING"
    assert backups.process_next(db) is True
    item = _ok(_call(mcp_on, token, "backup_status"))["items"][0]
    assert item["status"] == "ready" and item["courses"] == 1 and "preview" not in item

    saved = _ok(_call(mcp_on, token, "set_backup_settings", mode="remind", intervalDays=7))
    assert saved["settings"] == {"mode": "remind", "intervalDays": 7}
    assert _err(_call(mcp_on, token, "set_backup_settings", mode="immer")) == "INVALID_ARGUMENT"
    entry = db.query(AuditLog).filter(AuditLog.action == "backup.requested").one()
    assert entry.payload == {"via": "bearer"}

    # ohne den Scope: abgelehnt
    weak = _token(mcp_on)
    for name in ("backup_status", "request_backup"):
        assert _err(_call(mcp_on, weak, name)) == "SCOPE_DENIED", name
    assert _err(_call(mcp_on, weak, "set_backup_settings", mode="off")) == "SCOPE_DENIED"


def test_backup_rest_accepts_token_only_with_scope(mcp_on, anon, db):  # noqa: F811
    """UI und API können dasselbe: Stand, anfordern, Automatik – Download nie per Token."""
    strong, weak = _token(mcp_on, ALL), _token(mcp_on)
    _new_course(mcp_on, strong, "Zu sichern")

    def get(path, token):
        return anon.get(path, headers={"Authorization": f"Bearer {token}"})

    assert get("/api/v1/me/backups", weak).json()["error"]["code"] == "SCOPE_DENIED"
    assert get("/api/v1/me/backups", strong).status_code == 200
    r = anon.post("/api/v1/me/backups", headers={"Authorization": f"Bearer {strong}"})
    assert r.status_code == 202, r.text
    backup_id = r.json()["data"]["id"]
    r = anon.put("/api/v1/me/backups/settings", json={"mode": "off"}, headers={"Authorization": f"Bearer {strong}"})
    assert r.status_code == 200, r.text
    r = anon.put("/api/v1/me/backups/settings", json={"mode": "off"}, headers={"Authorization": f"Bearer {weak}"})
    assert r.status_code == 403
    assert backups.process_next(db) is True
    assert get(f"/api/v1/me/backups/{backup_id}/download", strong).status_code == 403
    r = anon.delete(f"/api/v1/me/backups/{backup_id}", headers={"Authorization": f"Bearer {strong}"})
    assert r.status_code == 403
    r = anon.post("/api/v1/me/backups/import", files={"file": ("a.zip", b"PK", "application/zip")},
                  headers={"Authorization": f"Bearer {strong}"})
    assert r.status_code == 403
    # die Sitzung im Browser braucht den Scope nicht – auch wenn die Rolle ihn nicht hat
    r = mcp_on.put("/api/v1/role-scopes", json={"role": "admin", "scope": "backups:write", "granted": False})
    assert r.status_code == 200, r.text
    assert mcp_on.get("/api/v1/me/backups").status_code == 200
    assert mcp_on.get(f"/api/v1/me/backups/{backup_id}/download").status_code == 200


def test_teacher_has_backup_scope_by_default_and_migration_adds_it(mcp_on, make_teacher, db):
    teacher, _ = make_teacher()
    token = _teacher_token(teacher)
    assert _ok(_call(mcp_on, token, "backup_status"))["ownedCourses"] == 0

    # Bestehende Instanz: der Scope fehlt allen Rollen außer superadmin → Migration 0006 trägt ihn nach.
    path = Path("app/alembic/versions/0006_backups_scope.py")
    spec = importlib.util.spec_from_file_location("m0006", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    db.query(RoleScope).filter(RoleScope.scope == "backups:write", RoleScope.role != "superadmin").delete()
    db.commit()
    role_scopes.invalidate_cache()
    try:
        assert _err(_call(mcp_on, token, "backup_status")) == "SCOPE_DENIED"
        db.execute(text(module.UPGRADE_SQL))
        db.execute(text(module.UPGRADE_SQL))  # zweimal ist harmlos
        db.commit()
        role_scopes.invalidate_cache()
        roles = {r.role for r in db.query(RoleScope).filter(RoleScope.scope == "backups:write")}
        assert roles == {"superadmin", "admin", "teacher"}
        assert _call(mcp_on, token, "backup_status")["isError"] is False
    finally:
        role_scopes.invalidate_cache()
