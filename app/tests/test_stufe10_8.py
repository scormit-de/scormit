"""Offene Punkte aus dem Handtest 10.7 (Stufe 10.8).

Kursprüfung, Lektionen mit Revisionsprüfung, Papierkorb, Exportliste, Export ohne
doppelte Version, öffentliche Adresse der Links – jeweils REST und MCP.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.config import get_settings
from app.models import AuditLog, Course, CourseVersion
from app.services import cleanup

from .test_mcp import TEXT, _call, _err, _new_course, _ok, _token, mcp_on  # noqa: F401 — Fixtures und Helfer
from .test_mcp_ausbau import _teacher_token
from .test_stufe2 import _block, _course, _text
from .test_stufe3 import _export, fake_player  # noqa: F401 — Fixture
from .test_stufe4 import CHOICE
from .test_stufe6 import _linked, share  # noqa: F401 — Fixture


def _problems(client, cid) -> dict[str, dict]:
    data = client.post(f"/api/v1/courses/{cid}/validate").json()["data"]
    return {p["code"]: p for p in data["problems"]} | {"_valid": data["valid"]}


# --- 1. Kursprüfung ---------------------------------------------------------------

def test_empty_lesson_and_hidden_only_lesson_get_fitting_messages(client, completed_setup):
    cid, lid = _course(client)
    _block(client, cid, lid, _text("Inhalt"))
    r = client.post(f"/api/v1/courses/{cid}/lessons", json={"title": "Probe"})
    probe = r.json()["data"]["course"]["lessons"][1]["id"]
    hint = _problems(client, cid)["LESSON_EMPTY"]
    assert hint["lessonId"] == probe and hint["severity"] == "warning"
    assert "ist leer" in hint["message"] and "sichtbar" not in hint["message"]

    r = client.post(f"/api/v1/courses/{cid}/lessons/{probe}/blocks",
                    json={"type": "text", "data": _text("Geheim"), "hidden": True})
    assert r.status_code == 201
    hint = _problems(client, cid)["LESSON_EMPTY"]
    assert "ausgeblendet" in hint["message"] and "ist leer" not in hint["message"]


def test_scored_blocks_without_passing_score_are_reported_as_info(client, completed_setup):
    cid, lid = _course(client)
    _block(client, cid, lid, _text("Inhalt"))
    assert "SCORED_WITHOUT_PASSING_SCORE" not in _problems(client, cid)  # ohne Aufgaben: nichts zu melden

    _block(client, cid, lid, CHOICE, "choice")
    problems = _problems(client, cid)
    hint = problems["SCORED_WITHOUT_PASSING_SCORE"]
    assert hint["severity"] == "info" and hint["field"] == "settings/passingScore"
    assert problems["_valid"] is True  # kein Fehler: der Export läuft

    settings = {"navigation": "free", "completion": "allLessons", "passingScore": 60}
    assert client.patch(f"/api/v1/courses/{cid}", json={"settings": settings}).status_code == 200
    assert "SCORED_WITHOUT_PASSING_SCORE" not in _problems(client, cid)
    # Abschluss über die Grenze mit 0 %: dafür gibt es schon die Warnung, nicht beides
    settings = {"navigation": "free", "completion": "passingScore", "passingScore": 0}
    assert client.patch(f"/api/v1/courses/{cid}", json={"settings": settings}).status_code == 200
    problems = _problems(client, cid)
    assert "PASSING_SCORE_ZERO" in problems and "SCORED_WITHOUT_PASSING_SCORE" not in problems


# --- 2. Lektionen mit Revisionsprüfung ----------------------------------------------

def test_lesson_operations_honour_if_match(client, completed_setup):
    cid, first = _course(client)
    two = client.post(f"/api/v1/courses/{cid}/lessons", json={"title": "Zwei"}).json()["data"]["course"]
    lid, rev = two["lessons"][1]["id"], two["revision"]
    stale = {"If-Match": f'"{rev - 1}"'}
    fresh = {"If-Match": f'"{rev}"'}

    for call in (lambda h: client.delete(f"/api/v1/courses/{cid}/lessons/{lid}", headers=h),
                 lambda h: client.patch(f"/api/v1/courses/{cid}/lessons/{lid}", json={"title": "X"}, headers=h),
                 lambda h: client.post(f"/api/v1/courses/{cid}/lessons/{lid}/move", json={"position": 0}, headers=h)):
        r = call(stale)
        assert r.status_code == 409 and r.json()["error"]["code"] == "REVISION_CONFLICT"
        assert r.json()["error"]["current"] == {"revision": rev}
    assert len(client.get(f"/api/v1/courses/{cid}").json()["data"]["course"]["lessons"]) == 2  # nichts passiert

    assert client.delete(f"/api/v1/courses/{cid}/lessons/{lid}", headers=fresh).status_code == 200
    # ohne If-Match gilt wie bisher „letzter gewinnt“
    three = client.post(f"/api/v1/courses/{cid}/lessons", json={"title": "Drei"}).json()["data"]["course"]
    assert client.delete(f"/api/v1/courses/{cid}/lessons/{three['lessons'][1]['id']}").status_code == 200
    r = client.delete(f"/api/v1/courses/{cid}/lessons/{first}", headers={"If-Match": "unsinn"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "IF_MATCH_INVALID"


def test_mcp_lesson_tools_take_expected_revision(mcp_on):  # noqa: F811
    token = _token(mcp_on)
    cid, first = _new_course(mcp_on, token)
    added = _ok(_call(mcp_on, token, "add_lesson", courseId=cid, title="Zwei"))
    lid, rev = added["lessonId"], added["revision"]
    # jemand ändert inzwischen im Browser
    assert mcp_on.patch(f"/api/v1/courses/{cid}", json={"title": "Geändert"}).status_code == 200

    conflict = _call(mcp_on, token, "delete_lesson", courseId=cid, lessonId=lid, expectedRevision=rev)
    assert _err(conflict) == "REVISION_CONFLICT"
    assert conflict["structuredContent"]["error"]["current"] == {"revision": rev + 1}
    assert _err(_call(mcp_on, token, "update_lesson", courseId=cid, lessonId=lid, title="X", expectedRevision=rev)) == "REVISION_CONFLICT"
    assert _err(_call(mcp_on, token, "move_lesson", courseId=cid, lessonId=lid, position=0, expectedRevision=rev)) == "REVISION_CONFLICT"
    assert _err(_call(mcp_on, token, "delete_lesson", courseId=cid, lessonId=lid, expectedRevision="7")) == "INVALID_ARGUMENT"

    left = _ok(_call(mcp_on, token, "delete_lesson", courseId=cid, lessonId=lid, expectedRevision=rev + 1))
    assert [l["lessonId"] for l in left["lessons"]] == [first]


# --- 3. Papierkorb ------------------------------------------------------------------

def test_trash_lists_own_deleted_courses_and_restore_brings_them_back(client, completed_setup, db, make_teacher):
    cid, lid = _course(client, "Brüche")
    _block(client, cid, lid, _text("Inhalt"))
    assert client.post(f"/api/v1/courses/{cid}/versions", json={"note": "eins"}).status_code == 201
    teacher, uid = make_teacher()
    assert client.put(f"/api/v1/courses/{cid}/members/{uid}", json={"role": "editor"}).status_code == 200
    assert client.get("/api/v1/courses/trash").json()["data"] == []
    r = client.post(f"/api/v1/courses/{cid}/restore")
    assert r.status_code == 404  # nicht im Papierkorb

    assert client.delete(f"/api/v1/courses/{cid}").status_code == 204
    item = client.get("/api/v1/courses/trash").json()["data"][0]
    assert (item["id"], item["title"], item["lessonCount"]) == (cid, "Brüche", 1)
    deleted, purge = datetime.fromisoformat(item["deletedAt"]), datetime.fromisoformat(item["purgeAt"])
    assert purge - deleted == timedelta(days=30)
    # Mitautor:in sieht ihn nicht im Papierkorb und darf ihn nicht zurückholen
    assert teacher.get("/api/v1/courses/trash").json()["data"] == []
    r = teacher.post(f"/api/v1/courses/{cid}/restore")
    assert r.status_code == 403 and r.json()["error"]["code"] == "COURSE_OWNER_REQUIRED"

    r = client.post(f"/api/v1/courses/{cid}/restore")
    assert r.status_code == 200 and r.json()["data"]["course"]["title"] == "Brüche"
    assert client.get("/api/v1/courses/trash").json()["data"] == []
    assert [v["number"] for v in client.get(f"/api/v1/courses/{cid}/versions").json()["data"]] == [1]
    assert teacher.get(f"/api/v1/courses/{cid}").json()["data"]["role"] == "editor"  # Mitglieder bleiben
    entry = db.query(AuditLog).filter(AuditLog.action == "course.restored").one()
    assert entry.payload == {"course_id": cid, "via": "session"}


def test_trash_purge_date_follows_setting_and_cleanup_still_purges(client, completed_setup, db):
    cid, _ = _course(client, "Alt")
    assert client.delete(f"/api/v1/courses/{cid}").status_code == 204
    course = db.get(Course, cid)
    course.deleted_at = datetime.now(timezone.utc) - timedelta(days=31)
    db.commit()
    item = client.get("/api/v1/courses/trash").json()["data"][0]
    assert datetime.fromisoformat(item["purgeAt"]) < datetime.now(timezone.utc)
    cleanup.run_cleanup()
    db.expire_all()
    assert db.get(Course, cid) is None
    assert client.get("/api/v1/courses/trash").json()["data"] == []
    assert client.post(f"/api/v1/courses/{cid}/restore").status_code == 404


def test_mcp_trash_and_restore(mcp_on, db, make_teacher):  # noqa: F811
    token = _token(mcp_on)
    cid, _ = _new_course(mcp_on, token, "Kopie von Brüche")
    gone = _ok(_call(mcp_on, token, "delete_course", courseId=cid, confirmTitle="Kopie von Brüche"))
    assert "restore_course" in gone["hint"] and gone["purgeAt"]
    trash = _ok(_call(mcp_on, token, "list_trash"))
    assert [(c["id"], c["title"]) for c in trash["courses"]] == [(cid, "Kopie von Brüche")] and trash["courses"][0]["purgeAt"]

    teacher, _ = make_teacher()
    other = _teacher_token(teacher)
    assert _ok(_call(mcp_on, other, "list_trash"))["courses"] == []
    assert _err(_call(mcp_on, other, "restore_course", courseId=cid)) == "COURSE_NOT_FOUND"
    read_only = _token(mcp_on, scopes=("courses:read",))
    assert _ok(_call(mcp_on, read_only, "list_trash"))["courses"]
    assert _err(_call(mcp_on, read_only, "restore_course", courseId=cid)) == "SCOPE_DENIED"

    back = _ok(_call(mcp_on, token, "restore_course", courseId=cid))
    assert back["restored"] is True and back["title"] == "Kopie von Brüche"
    assert [c["id"] for c in _ok(_call(mcp_on, token, "list_courses"))["courses"]] == [cid]
    assert _ok(_call(mcp_on, token, "list_trash"))["courses"] == []
    assert _err(_call(mcp_on, token, "restore_course", courseId=cid)) == "COURSE_NOT_FOUND"
    assert db.query(AuditLog).filter(AuditLog.action == "course.restored").one().payload["via"] == "bearer"


# --- 3./4. Exporte --------------------------------------------------------------------

def test_export_reuses_a_fresh_version_instead_of_saving_twice(client, completed_setup, db, fake_player):  # noqa: F811
    cid, lid = _course(client, "Brüche")
    _block(client, cid, lid, _text("Inhalt"))
    assert client.post(f"/api/v1/courses/{cid}/versions", json={"note": "fertig"}).status_code == 201
    job, status = _export(client, cid, "scorm2004")
    assert status["status"] == "done" and job["version"] == 1
    job2, _ = _export(client, cid, "scorm12")  # noch immer derselbe Stand
    assert job2["version"] == 1
    versions = client.get(f"/api/v1/courses/{cid}/versions").json()["data"]
    assert [(v["number"], v["note"], v["source"]) for v in versions] == [(1, "fertig", "manual")]

    _block(client, cid, lid, _text("Neu"))  # geändert → der Export speichert wieder selbst
    job3, _ = _export(client, cid, "scorm2004")
    assert job3["version"] == 2
    assert db.query(CourseVersion).filter_by(course_id=cid, number=2).one().source == "export"
    # ganz ohne Version: wie bisher
    other, olid = _course(client, "Neu")
    _block(client, other, olid, _text("Inhalt"))
    assert _export(client, other, "html")[0]["version"] == 1


def test_export_list_per_course_and_htmlshare_state(client, completed_setup, share, db, make_teacher, fake_player):  # noqa: F811
    cid, lid = _course(client, "Brüche")
    _block(client, cid, lid, _text("Inhalt"))
    assert client.get(f"/api/v1/courses/{cid}/exports").json()["data"] == {
        "htmlshare": {"sent": False, "pageId": None}, "items": []}
    first, _ = _export(client, cid, "scorm2004")
    second, _ = _export(client, cid, "html")
    data = client.get(f"/api/v1/courses/{cid}/exports").json()["data"]
    assert [i["id"] for i in data["items"]] == [second["id"], first["id"]]  # neueste zuerst
    item = data["items"][1]
    assert item["status"] == "done" and item["expired"] is False and item["createdAt"]
    assert item["downloadUrl"] == f"/api/v1/exports/{first['id']}/download"

    _linked(client, share, db)
    assert client.post(f"/api/v1/exports/{first['id']}/htmlshare").status_code == 201
    state = client.get(f"/api/v1/courses/{cid}/exports").json()["data"]["htmlshare"]
    assert state["sent"] is True and state["pageId"] == db.get(Course, cid).htmlshare_page_id

    # abgelaufen: kein Download-Link mehr
    from app.models import ExportJob
    db.get(ExportJob, first["id"]).expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
    db.commit()
    expired = client.get(f"/api/v1/courses/{cid}/exports").json()["data"]["items"][1]
    assert expired["expired"] is True and expired["downloadUrl"] is None

    teacher, _ = make_teacher()
    assert teacher.get(f"/api/v1/courses/{cid}/exports").status_code == 404  # kein Mitglied


def test_mcp_list_exports(mcp_on, fake_player):  # noqa: F811
    token = _token(mcp_on)
    cid, lid = _new_course(mcp_on, token, "Brüche")
    _ok(_call(mcp_on, token, "add_block", courseId=cid, lessonId=lid, type="text", data=TEXT))
    job, _ = _export(mcp_on, cid, "scorm2004")
    data = _ok(_call(mcp_on, token, "list_exports", courseId=cid))
    assert data["htmlshare"] == {"sent": False, "pageId": None}
    assert data["items"][0]["id"] == job["id"]
    assert data["items"][0]["downloadUrl"] == f"https://scormit.test/api/v1/exports/{job['id']}/download"
    assert _err(_call(mcp_on, _token(mcp_on, scopes=("courses:read",)), "list_exports", courseId=cid)) == "SCOPE_DENIED"


def test_mcp_save_then_export_keeps_one_version(mcp_on, fake_player):  # noqa: F811
    token = _token(mcp_on)
    cid, lid = _new_course(mcp_on, token)
    _ok(_call(mcp_on, token, "add_block", courseId=cid, lessonId=lid, type="text", data=TEXT))
    assert _ok(_call(mcp_on, token, "save_version", courseId=cid, note="fertig"))["number"] == 1
    assert _ok(_call(mcp_on, token, "export_scorm", courseId=cid, format="scorm2004"))["version"] == 1
    assert [v["number"] for v in _ok(_call(mcp_on, token, "list_versions", courseId=cid))["versions"]] == [1]


# --- 5. Öffentliche Adresse -----------------------------------------------------------

def test_links_use_public_base_url_only_when_set(mcp_on, monkeypatch):  # noqa: F811
    token = _token(mcp_on)
    cid, lid = _new_course(mcp_on, token)
    _ok(_call(mcp_on, token, "add_block", courseId=cid, lessonId=lid, type="text", data=TEXT))
    # Vorgabe (hinter dem Proxy): https://<share_host>, auch wenn die Anfrage per http auf einem Port ankommt
    r = mcp_on.post("/api/v1/mcp", headers={"Authorization": f"Bearer {token}", "MCP-Protocol-Version": "2025-11-25",
                                            "Host": "scormit.test:8000", "X-Forwarded-Proto": "http"},
                    json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                          "params": {"name": "preview_url", "arguments": {"courseId": cid}}})
    assert r.json()["result"]["structuredContent"]["url"].startswith("https://scormit.test/preview/")

    monkeypatch.setattr(get_settings(), "public_base_url", "http://testhost:18081")
    url = _ok(_call(mcp_on, token, "preview_url", courseId=cid))["url"]
    assert url.startswith("http://testhost:18081/preview/")


def test_public_base_url_must_be_an_origin():
    import pytest
    from pydantic import ValidationError

    from app.config import Settings

    base = {"app_secret": "x" * 16, "encryption_key": "0" * 64}
    assert Settings(**base, public_base_url="http://testhost:18081").public_base_url == "http://testhost:18081"
    assert Settings(**base).public_base_url == ""
    for bad in ("testhost:18081", "http://testhost:18081/", "ftp://x", "https://a b"):
        with pytest.raises(ValidationError):
            Settings(**base, public_base_url=bad)


# --- Kopieren mit H5P (Befund aus dem Handtest 10.8) -----------------------------------

def test_duplicate_distinguishes_refused_copy_from_service_outage(mcp_on, monkeypatch):  # noqa: F811
    from app.services import h5p_client

    from .test_stufe5 import MC, FakeService

    fake = FakeService()
    monkeypatch.setattr(h5p_client, "configured", lambda: True)
    for name in ("create_content", "get_content", "content_types", "copy_content", "export_package"):
        monkeypatch.setattr(h5p_client, name, getattr(fake, name))
    token = _token(mcp_on)
    cid, lid = _new_course(mcp_on, token, "Mit H5P")
    created = _ok(_call(mcp_on, token, "create_h5p_content", courseId=cid, library=MC, title="Frage",
                        params={"question": "<p>?</p>"}))
    _ok(_call(mcp_on, token, "add_block", courseId=cid, lessonId=lid, type="h5p",
              data={"contentId": created["contentId"], "library": MC, "title": "Frage", "points": 1}))
    assert _ok(_call(mcp_on, token, "duplicate_course", courseId=cid))["title"] == "Kopie von Mit H5P"

    def refused(content_id, caller):
        raise h5p_client.H5PError(422, "H5P_COPY_FAILED", "Kopieren fehlgeschlagen: unable-to-unzip")

    def down(content_id, caller):
        raise h5p_client.H5PUnavailable("aus")

    monkeypatch.setattr(h5p_client, "copy_content", refused)
    result = _call(mcp_on, token, "duplicate_course", courseId=cid)
    assert _err(result) == "H5P_COPY_FAILED" and "nichts angelegt" in result["structuredContent"]["error"]["message"]
    monkeypatch.setattr(h5p_client, "copy_content", down)
    assert _err(_call(mcp_on, token, "duplicate_course", courseId=cid)) == "H5P_UNAVAILABLE"
    assert len(_ok(_call(mcp_on, token, "list_courses"))["courses"]) == 2  # keine halbe Kopie
