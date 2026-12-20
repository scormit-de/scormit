"""Stufe 6: HTML-Share-Anbindung gegen einen nachgebauten HTML-Share (httpx.MockTransport).

Der Nachbau folgt dem Vertrag aus ADR 0006 und ``app/routers/partner.py`` in HTML-Share
(Stand 67e583b): Schlüssel prüfen, Vorschlag immer 202 „pending“, erst nach Freigabe
``confirmed``, Seiten nicht öffentlich, Versionen nur auf eigene Seiten (sonst 404).
Der echte Test läuft von Hand gegen eine HTMLShare-Instanz.
"""
from __future__ import annotations

import json
import re

import httpx
import pytest

from app.models import AuditLog, Course, User
from app.services import htmlshare
from app.services import settings as settings_service

from .test_stufe2 import _block, _course, _text
from .test_stufe3 import _export, fake_player  # noqa: F401 — Fixture

KEY = "sk_partner_test_0123456789"
URL = "https://share.test"


class FakeHtmlShare:
    def __init__(self):
        self.partner_enabled = True
        self.scorm_enabled = True
        self.max_mb = 50
        self.free_mb = 500.0
        self.links: dict[str, dict] = {}  # ref → {email, status}
        self.pages: dict[int, dict] = {}  # id → {ref, versions, title, public}
        self.next_page = 40
        self.requests: list[tuple[str, str]] = []

    def confirm(self, email: str) -> None:
        for link in self.links.values():
            if link["email"] == email:
                link["status"] = "confirmed"

    def _err(self, status, code, message="x"):
        return httpx.Response(status, json={"error": {"code": code, "message": message, "field": None}})

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/api/v1/partner")
        self.requests.append((request.method, path))
        if request.headers.get("authorization") != f"Bearer {KEY}":
            return self._err(401, "PARTNER_KEY_INVALID")
        if not self.partner_enabled:
            return self._err(403, "PARTNER_APPS_DISABLED")
        if path == "/whoami":
            return httpx.Response(200, json={"data": {"name": "Scormit Test", "key_prefix": KEY[:16],
                                                      "expires_at": "2027-11-01T00:00:00+00:00",
                                                      "actions": ["scorm:create", "scorm:update"],
                                                      "scorm_enabled": self.scorm_enabled}})
        if path == "/links" and request.method == "POST":
            email = json.loads(request.content)["email"]
            for ref, link in self.links.items():
                if link["email"] == email and link["status"] == "pending":
                    return httpx.Response(202, json={"data": {"ref": ref, "status": "pending"}})
            ref = f"ref{len(self.links) + 1:04d}abcdef"
            self.links[ref] = {"email": email, "status": "pending"}
            return httpx.Response(202, json={"data": {"ref": ref, "status": "pending"}})
        m = re.match(r"^/links/(\w+)$", path)
        if m:
            link = self.links.get(m.group(1))
            if link is None:
                return self._err(404, "NOT_FOUND")
            if request.method == "DELETE":
                link["status"] = "disconnected"
                return httpx.Response(204)
            return httpx.Response(200, json={"data": {"ref": m.group(1), "status": link["status"]}})
        # Ab hier: personenbezogen
        ref = request.headers.get("x-partner-user")
        if not ref:
            return self._err(400, "PARTNER_USER_MISSING")
        link = self.links.get(ref)
        if link is None:
            return self._err(403, "PARTNER_LINK_INVALID")
        if link["status"] == "pending":
            return self._err(403, "PARTNER_LINK_PENDING")
        if link["status"] != "confirmed":
            return self._err(403, "PARTNER_LINK_DISCONNECTED")
        if path == "/limits":
            return httpx.Response(200, json={"data": {"scorm_enabled": self.scorm_enabled, "scorm_max_upload_mb": self.max_mb,
                                                      "max_upload_mb": 100, "quota_mb": 500, "used_mb": 0,
                                                      "free_mb": self.free_mb, "actions": ["scorm:create", "scorm:update"]}})
        body = request.content
        assert b"imsmanifest.xml" in body  # echtes ZIP im multipart
        if path == "/pages" and request.method == "POST":
            self.next_page += 1
            title = re.search(rb'name="title"\r\n\r\n([^\r]*)', body).group(1).decode()
            self.pages[self.next_page] = {"ref": ref, "versions": 1, "title": title, "public": False}
            return httpx.Response(201, json={"data": {"page_id": self.next_page, "version": 1, "title": title, "kind": "scorm",
                                                      "sco_count": 1, "size_bytes": len(body),
                                                      "manage_url": "https://share.test/dashboard"}})
        m = re.match(r"^/pages/(\d+)/versions$", path)
        if m:
            page = self.pages.get(int(m.group(1)))
            if page is None or page["ref"] != ref:
                return self._err(404, "NOT_FOUND", "Seite nicht gefunden.")
            page["versions"] += 1
            return httpx.Response(201, json={"data": {"page_id": int(m.group(1)), "version": page["versions"],
                                                      "sco_count": 1, "size_bytes": len(body)}})
        return self._err(404, "NOT_FOUND")


@pytest.fixture
def share(monkeypatch, db):
    fake = FakeHtmlShare()
    monkeypatch.setattr(htmlshare, "transport", httpx.MockTransport(fake.handler))
    settings_service.set_value(db, "htmlshare_url", URL)
    settings_service.set_value(db, "htmlshare_partner_key", KEY)
    db.commit()
    return fake


def _me(db) -> User:
    return db.query(User).filter_by(role="superadmin").one()


def _course_export(client, fmt="scorm2004"):
    cid, lid = _course(client, "Brüche")
    _block(client, cid, lid, _text("Inhalt"))
    job, status = _export(client, cid, fmt)
    assert status["status"] == "done", status
    return cid, job["id"]


# --- 6.1 Verbindung prüfen ----------------------------------------------------

def test_check_connection(client, completed_setup, share, db):
    r = client.post("/api/v1/admin/htmlshare/check")
    assert r.status_code == 200, r.text
    assert r.json()["data"]["name"] == "Scormit Test"
    assert r.json()["data"]["scormEnabled"] is True
    # Schlüssel liegt verschlüsselt in app_settings
    from app.models import AppSetting
    raw = db.query(AppSetting).filter_by(key="htmlshare_partner_key").one().value
    assert KEY not in json.dumps(raw)


def test_wrong_key_gives_clear_message(client, completed_setup, share, db):
    settings_service.set_value(db, "htmlshare_partner_key", "sk_partner_falsch")
    db.commit()
    r = client.post("/api/v1/admin/htmlshare/check")
    assert r.status_code == 502  # 401 von HTML-Share ist kein 401 für die eigene Sitzung
    err = r.json()["error"]
    assert err["code"] == "HTMLSHARE_PARTNER_KEY_INVALID"
    assert "Partner-Schlüssel stimmt nicht" in err["message"]
    share.partner_enabled = False
    settings_service.set_value(db, "htmlshare_partner_key", KEY)
    db.commit()
    r = client.post("/api/v1/admin/htmlshare/check")
    assert r.json()["error"]["code"] == "HTMLSHARE_PARTNER_APPS_DISABLED"
    assert "Partner-Apps ausgeschaltet" in r.json()["error"]["message"]


def test_not_configured_and_unreachable(client, completed_setup, db, monkeypatch):
    r = client.post("/api/v1/admin/htmlshare/check")
    assert r.status_code == 409 and r.json()["error"]["code"] == "HTMLSHARE_NOT_CONFIGURED"

    def down(request):
        raise httpx.ConnectError("weg")

    monkeypatch.setattr(htmlshare, "transport", httpx.MockTransport(down))
    settings_service.set_value(db, "htmlshare_url", URL)
    settings_service.set_value(db, "htmlshare_partner_key", KEY)
    db.commit()
    r = client.post("/api/v1/admin/htmlshare/check")
    assert r.status_code == 502 and "nicht erreichbar" in r.json()["error"]["message"]


def test_check_only_superadmin(client, completed_setup, share, make_teacher):
    teacher, _ = make_teacher()
    assert teacher.post("/api/v1/admin/htmlshare/check").status_code == 403
    assert teacher.get("/api/v1/admin/htmlshare/links").status_code == 403


# --- 6.2 Kontenzuordnung ------------------------------------------------------

def test_link_flow_and_no_send_without_approval(client, completed_setup, share, db, fake_player):  # noqa: F811
    me = _me(db)
    r = client.post(f"/api/v1/admin/htmlshare/links/{me.id}")
    assert r.status_code == 202 and r.json()["data"]["status"] == "pending"
    db.expire_all()
    ref = _me(db).htmlshare_link_ref
    assert ref
    # nochmal vorschlagen: gleiche ref
    client.post(f"/api/v1/admin/htmlshare/links/{me.id}")
    db.expire_all()
    assert _me(db).htmlshare_link_ref == ref
    assert client.get("/api/v1/me/htmlshare").json()["data"]["status"] == "pending"

    # ohne Freigabe in HTML-Share kein Senden
    cid, job_id = _course_export(client)
    r = client.post(f"/api/v1/exports/{job_id}/htmlshare")
    assert r.status_code == 403 and r.json()["error"]["code"] == "HTMLSHARE_PARTNER_LINK_PENDING"
    assert "wartet noch auf die Freigabe" in r.json()["error"]["message"]
    assert not share.pages

    share.confirm(me.email)
    r = client.post(f"/api/v1/admin/htmlshare/links/{me.id}/refresh")
    assert r.json()["data"]["status"] == "confirmed"
    assert client.get("/api/v1/me/htmlshare").json()["data"]["status"] == "confirmed"

    # Lehrkraft trennt selbst
    assert client.delete("/api/v1/me/htmlshare").status_code == 204
    assert share.links[ref]["status"] == "disconnected"
    db.expire_all()
    assert _me(db).htmlshare_link_ref is None
    r = client.post(f"/api/v1/exports/{job_id}/htmlshare")
    assert r.json()["error"]["code"] == "HTMLSHARE_NOT_LINKED"


def test_admin_disconnect_and_new_proposal_gets_new_ref(client, completed_setup, share, db, make_teacher):
    _, tid = make_teacher(email="lea@example.com")
    client.post(f"/api/v1/admin/htmlshare/links/{tid}")
    first = db.get(User, tid).htmlshare_link_ref
    assert client.delete(f"/api/v1/admin/htmlshare/links/{tid}").status_code == 204
    assert share.links[first]["status"] == "disconnected"
    client.post(f"/api/v1/admin/htmlshare/links/{tid}")
    db.expire_all()
    assert db.get(User, tid).htmlshare_link_ref != first
    listing = client.get("/api/v1/admin/htmlshare/links").json()["data"]
    assert listing["configured"] is True
    assert {u["email"]: u["status"] for u in listing["users"]}["lea@example.com"] == "pending"


# --- 6.3 Senden ---------------------------------------------------------------

def _linked(client, share, db):
    me = _me(db)
    client.post(f"/api/v1/admin/htmlshare/links/{me.id}")
    share.confirm(me.email)
    client.post(f"/api/v1/admin/htmlshare/links/{me.id}/refresh")


def test_send_creates_page_then_new_version(client, completed_setup, share, db, fake_player):  # noqa: F811
    _linked(client, share, db)
    cid, job_id = _course_export(client)
    r = client.post(f"/api/v1/exports/{job_id}/htmlshare")
    assert r.status_code == 201, r.text
    data = r.json()["data"]
    assert data["created"] is True and data["pageVersion"] == 1
    page_id = data["pageId"]
    assert share.pages[page_id]["public"] is False
    assert share.pages[page_id]["title"] == "Brüche"
    assert db.get(Course, cid).htmlshare_page_id == page_id

    # zweites Senden = neue Version derselben Seite
    job2, status2 = _export(client, cid, "scorm12")
    r = client.post(f"/api/v1/exports/{job2['id']}/htmlshare")
    assert r.status_code == 201
    assert (r.json()["data"]["created"], r.json()["data"]["pageId"], r.json()["data"]["pageVersion"]) == (False, page_id, 2)
    # Limits wurden vorher abgefragt
    assert ("GET", "/limits") in share.requests

    # 6.4 Audit ohne Inhalt
    entries = db.query(AuditLog).filter(AuditLog.action == "htmlshare.sent").all()
    assert len(entries) == 2
    payload = json.dumps([e.payload for e in entries])
    assert "Inhalt" not in payload and "page_id" in payload


def test_send_after_page_deleted_creates_new(client, completed_setup, share, db, fake_player):  # noqa: F811
    _linked(client, share, db)
    cid, job_id = _course_export(client)
    first = client.post(f"/api/v1/exports/{job_id}/htmlshare").json()["data"]["pageId"]
    del share.pages[first]  # in HTML-Share gelöscht
    job2, _ = _export(client, cid)
    r = client.post(f"/api/v1/exports/{job2['id']}/htmlshare")
    assert r.status_code == 201
    assert r.json()["data"]["created"] is True and r.json()["data"]["pageId"] != first
    db.expire_all()
    assert db.get(Course, cid).htmlshare_page_id == r.json()["data"]["pageId"]


def test_send_checks_limits(client, completed_setup, share, db, fake_player):  # noqa: F811
    _linked(client, share, db)
    cid, job_id = _course_export(client)
    share.scorm_enabled = False
    r = client.post(f"/api/v1/exports/{job_id}/htmlshare")
    assert r.json()["error"]["code"] == "HTMLSHARE_SCORM_DISABLED"
    share.scorm_enabled = True
    share.free_mb = 0.0
    r = client.post(f"/api/v1/exports/{job_id}/htmlshare")
    assert r.status_code == 413 and r.json()["error"]["code"] == "HTMLSHARE_QUOTA_EXCEEDED"
    share.free_mb = 500.0
    share.max_mb = 0.000001  # winzige Grenze
    r = client.post(f"/api/v1/exports/{job_id}/htmlshare")
    assert r.json()["error"]["code"] == "HTMLSHARE_PACKAGE_TOO_LARGE"
    assert "zu groß" in r.json()["error"]["message"]
    assert not share.pages


def test_send_rules(client, completed_setup, share, db, make_teacher, fake_player):  # noqa: F811
    _linked(client, share, db)
    cid, job_id = _course_export(client, "html")
    r = client.post(f"/api/v1/exports/{job_id}/htmlshare")
    assert r.json()["error"]["code"] == "HTMLSHARE_FORMAT"
    viewer, vid = make_teacher()
    client.put(f"/api/v1/courses/{cid}/members/{vid}", json={"role": "viewer"})
    assert viewer.post(f"/api/v1/exports/{job_id}/htmlshare").status_code == 403
    stranger, _ = make_teacher(first="X", email="x@example.com")
    assert stranger.post(f"/api/v1/exports/{job_id}/htmlshare").status_code == 404


def test_messages_cover_all_contract_codes():
    codes = ["PARTNER_APPS_DISABLED", "PARTNER_KEY_INVALID", "PARTNER_KEY_EXPIRED", "PARTNER_USER_MISSING",
             "PARTNER_LINK_INVALID", "PARTNER_LINK_PENDING", "PARTNER_LINK_DISCONNECTED", "PARTNER_ACTION_DENIED",
             "SCOPE_DENIED", "RATE_LIMITED", "SCORM_DISABLED", "SCORM_INVALID", "SCORM_TOO_LARGE", "FILE_TOO_LARGE",
             "FILE_EMPTY", "QUOTA_EXCEEDED", "EMAIL_INVALID", "NOT_FOUND"]
    for code in codes:
        assert htmlshare.MESSAGES[code].endswith(".")
        assert "  " not in htmlshare.MESSAGES[code]


def test_pages_render(client, completed_setup, share):
    assert client.get("/admin/htmlshare").status_code == 200
    page = client.get("/profil").text
    assert 'data-hs="my-htmlshare"' in page
    assert 'data-hs="htmlshare-check"' in client.get("/admin/settings").text

