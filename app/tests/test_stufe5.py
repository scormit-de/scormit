"""Stufe 5: H5P in der App – Rechte, Freigabeliste, Import, Fassungen, Kopie, Export,
Vorschau, Aufräumen, Git-Spiegel. Der H5P-Dienst ist hier ein Ersatz (FakeService);
gegen den echten Dienst prüfen die E2E-Tests."""
from __future__ import annotations

import io
import json
import subprocess
import zipfile
from datetime import datetime, timedelta, timezone

import pytest
from starlette.requests import Request

from app.models import CourseVersion, H5PContent
from app.routers import h5p_proxy
from app.services import exporter, git_mirror, h5p, h5p_client

from .test_stufe2 import _course
from .test_stufe3 import fake_player  # noqa: F401 — Fixture

MC = "H5P.MultiChoice 1.16"


def _h5p_zip(lib_dir: str, extra_lib: str = "H5P.Question-1.5") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("h5p.json", json.dumps({"mainLibrary": lib_dir.split("-")[0]}))
        zf.writestr("content/content.json", "{}")
        zf.writestr("content/images/a.png", b"png")
        zf.writestr(f"{lib_dir}/library.json", "{}")
        zf.writestr(f"{extra_lib}/library.json", "{}")
        zf.writestr("H5PEditor.Text-1.0/library.json", "{}")
    return buf.getvalue()


class FakeService:
    def __init__(self):
        self.next = 100
        self.contents: dict[str, dict] = {}
        self.deleted: list[str] = []
        self.calls: list[tuple] = []

    def _new(self, library, params, title):
        self.next += 1
        cid = str(self.next)
        self.contents[cid] = {"library": library, "params": params, "title": title or "H5P"}
        return cid

    def import_package(self, data, caller):
        self.calls.append(("import", caller.role))
        if data == b"unbekannt":
            raise h5p_client.H5PError(422, "H5P_LIBRARY_NOT_ALLOWED", "Bibliothek fehlt.")
        lib = "H5P.Unerlaubt 1.0" if data == b"unerlaubt" else MC
        cid = self._new(lib, {}, "Import")
        return {"contentId": cid, "library": lib, "title": "Import"}

    def create_content(self, library, params, title, caller):
        cid = self._new(library, params, title)
        return {"contentId": cid, "library": library, "title": title or "H5P"}

    def get_content(self, cid, caller=None):
        if cid not in self.contents:
            raise h5p_client.H5PError(404, "H5P_NOT_FOUND", "weg")
        return {"contentId": cid, **self.contents[cid]}

    def copy_content(self, cid, caller):
        c = self.contents[cid]
        return self._new(c["library"], c["params"], c["title"])

    def export_package(self, cid, caller=None):
        return _h5p_zip("H5P.MultiChoice-1.16")

    def delete_content(self, cid, caller=None):
        self.deleted.append(cid)
        self.contents.pop(cid, None)

    def list_contents(self, caller=None):
        return [{"contentId": c, "modified": "2000-01-01T00:00:00Z"} for c in self.contents]

    def content_types(self, caller):
        return {"hubReachable": True, "contentTypes": [
            {"machineName": "H5P.MultiChoice", "title": "Multiple Choice", "summary": "", "latest": "1.16.4", "installed": "1.16.3"},
            {"machineName": "H5P.Unerlaubt", "title": "X", "summary": "", "latest": "1.0.0", "installed": "1.0.0"},
        ]}

    def install(self, name, caller):
        self.calls.append(("install", name, caller.role))
        return {"installed": [{"name": f"{name} 1.0", "type": "new"}]}

    def standalone_file(self, path, caller=None):
        self.calls.append(("file", path))
        return b"datei", "application/json"


@pytest.fixture
def service(monkeypatch):
    fake = FakeService()
    monkeypatch.setattr(h5p_client, "configured", lambda: True)
    for name in ("import_package", "create_content", "get_content", "copy_content", "export_package",
                 "delete_content", "list_contents", "content_types", "install", "standalone_file"):
        monkeypatch.setattr(h5p_client, name, getattr(fake, name))
    return fake


def _block(client, cid, lid, content_id, library=MC, points=2):
    return client.post(f"/api/v1/courses/{cid}/lessons/{lid}/blocks", json={"type": "h5p", "data": {
        "contentId": content_id, "library": library, "title": "Frage", "points": points}})


def _content(client, cid, title="Frage"):
    r = client.post(f"/api/v1/courses/{cid}/h5p/contents", json={"library": MC, "title": title, "params": {"question": "?"}})
    assert r.status_code == 201, r.text
    return r.json()["data"]["contentId"]


# --- Blöcke, Freigabe, Import -------------------------------------------------

def test_h5p_block_needs_own_content_and_allowed_type(client, completed_setup, service, make_teacher):
    cid, lid = _course(client)
    assert "h5p" in [t["type"] for t in client.get("/api/v1/block-types").json()["data"]]
    r = _block(client, cid, lid, "999")
    assert r.json()["error"]["code"] == "H5P_CONTENT_UNKNOWN"
    content_id = _content(client, cid)
    assert _block(client, cid, lid, content_id).status_code == 201

    # Inhalt eines fremden Kurses lässt sich nicht einbauen
    other, _ = make_teacher()
    ocid, olid = _course(other)
    assert _block(other, ocid, olid, content_id).json()["error"]["code"] == "H5P_CONTENT_UNKNOWN"
    # nicht freigegebener Typ
    r = client.post(f"/api/v1/courses/{cid}/h5p/contents", json={"library": "H5P.Unerlaubt 1.0", "params": {}})
    assert r.status_code == 422 and r.json()["error"]["code"] == "H5P_LIBRARY_NOT_ALLOWED"


def test_import_rules(client, completed_setup, service, make_teacher):
    cid, _ = _course(client)
    teacher, tid = make_teacher()
    client.put(f"/api/v1/courses/{cid}/members/{tid}", json={"role": "editor"})
    r = teacher.post(f"/api/v1/courses/{cid}/h5p", files={"file": ("a.h5p", b"ok", "application/zip")})
    assert r.status_code == 201, r.text
    assert r.json()["data"]["library"] == MC
    assert service.calls[-1] == ("import", "teacher")  # Lehrkraft: Dienst installiert nichts
    r = teacher.post(f"/api/v1/courses/{cid}/h5p", files={"file": ("a.h5p", b"unbekannt", "application/zip")})
    assert r.status_code == 422 and r.json()["error"]["code"] == "H5P_LIBRARY_NOT_ALLOWED"
    r = teacher.post(f"/api/v1/courses/{cid}/h5p", files={"file": ("a.h5p", b"unerlaubt", "application/zip")})
    assert r.status_code == 422 and r.json()["error"]["code"] == "H5P_LIBRARY_NOT_ALLOWED"


def test_new_version_gets_new_id_and_old_stays(client, completed_setup, service, db):
    cid, lid = _course(client)
    old = _content(client, cid)
    block = _block(client, cid, lid, old).json()["data"]["block"]
    client.post(f"/api/v1/courses/{cid}/versions", json={"note": "vorher"})
    r = client.put(f"/api/v1/courses/{cid}/h5p/contents/{old}", json={"params": {"question": "neu?"}})
    assert r.status_code == 201, r.text
    new = r.json()["data"]["contentId"]
    assert new != old and r.json()["data"]["blocksUpdated"] == 1
    draft = client.get(f"/api/v1/courses/{cid}").json()["data"]["course"]
    moved = draft["lessons"][0]["blocks"][0]
    assert moved["data"]["contentId"] == new and moved["rev"] == block["rev"] + 1
    # alte Fassung bleibt lesbar und steht in der Version
    assert client.get(f"/api/v1/courses/{cid}/h5p/contents/{old}").json()["data"]["params"] == {"question": "?"}
    snap = client.get(f"/api/v1/courses/{cid}/versions/1").json()["data"]["snapshot"]
    assert snap["lessons"][0]["blocks"][0]["data"]["contentId"] == old


def test_duplicate_course_copies_h5p(client, completed_setup, service, db):
    cid, lid = _course(client)
    content_id = _content(client, cid)
    _block(client, cid, lid, content_id)
    _block(client, cid, lid, content_id)  # gleicher Inhalt zweimal → eine Kopie
    r = client.post(f"/api/v1/courses/{cid}/duplicate")
    assert r.status_code == 201, r.text
    copy = r.json()["data"]["course"]
    ids = {b["data"]["contentId"] for b in copy["lessons"][0]["blocks"]}
    assert len(ids) == 1 and content_id not in ids
    assert db.query(H5PContent).filter_by(content_id=ids.pop()).one().course_id.hex == copy["id"].replace("-", "")


def test_check_reports_missing_content(client, completed_setup, service, db):
    cid, lid = _course(client)
    content_id = _content(client, cid)
    _block(client, cid, lid, content_id)
    db.query(H5PContent).delete()
    db.commit()
    codes = {p["code"] for p in client.post(f"/api/v1/courses/{cid}/validate").json()["data"]["problems"]}
    assert "H5P_CONTENT_MISSING" in codes


# --- Proxy-Regeln -------------------------------------------------------------

def _req(path: str, query: str = "") -> Request:
    return Request({"type": "http", "method": "GET", "path": f"/h5p/{path}", "query_string": query.encode(), "headers": []})


def test_proxy_rules(client, completed_setup, service, db, make_teacher):
    from app.deps import CurrentUser
    from app.models import User

    cid, _ = _course(client)
    content_id = _content(client, cid)
    admin = CurrentUser(user=db.query(User).filter_by(role="superadmin").one(), auth_method="session")
    _, tid = make_teacher()
    teacher = CurrentUser(user=db.get(User, tid), auth_method="session")

    assert h5p_proxy._check(f"params/{content_id}", _req(f"params/{content_id}"), admin, db) is None
    with pytest.raises(Exception) as e:
        h5p_proxy._check(f"content/{content_id}/images/a.png", _req("x"), teacher, db)
    assert e.value.status_code == 404
    with pytest.raises(Exception) as e:
        h5p_proxy._check("shell/editor", _req("shell/editor", "course=kaputt"), admin, db)
    assert e.value.status_code == 422
    assert str(h5p_proxy._check("shell/editor", _req("shell/editor", f"course={cid}"), admin, db)) == cid
    with pytest.raises(Exception) as e:
        h5p_proxy._check("shell/editor", _req("shell/editor", f"course={cid}"), teacher, db)
    assert e.value.status_code == 404  # kein Mitglied
    client.put(f"/api/v1/courses/{cid}/members/{tid}", json={"role": "viewer"})
    with pytest.raises(Exception) as e:
        h5p_proxy._check("shell/editor", _req("shell/editor", f"course={cid}"), teacher, db)
    assert e.value.status_code == 403  # nur ansehen
    with pytest.raises(Exception) as e:
        h5p_proxy._check("ajax", _req("ajax", "action=library-install&id=H5P.MultiChoice"), teacher, db)
    assert e.value.status_code == 403
    with pytest.raises(Exception) as e:
        h5p_proxy._check("ajax", _req("ajax", "action=library-install&id=H5P.Unerlaubt"), admin, db)
    assert e.value.detail["code"] == "H5P_LIBRARY_NOT_ALLOWED"
    assert h5p_proxy._check("ajax", _req("ajax", "action=library-install&id=H5P.MultiChoice"), admin, db) is None


@pytest.fixture
def upstream(monkeypatch):
    """Ersatz für den H5P-Dienst hinter dem Proxy; merkt sich, welche Wege ankommen."""
    import httpx

    from app.config import get_settings

    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.raw_path.decode().split("?")[0])
        return httpx.Response(200, json={"params": {"question": "geheim"}})

    monkeypatch.setattr(get_settings(), "h5p_service_token", "test-token")
    monkeypatch.setattr(h5p_proxy, "_client", httpx.AsyncClient(
        base_url="http://h5p", transport=httpx.MockTransport(handler)))
    return seen


# Schreibweisen, die Express (ohne Rücksicht auf Groß-/Kleinschreibung und Schrägstrich
# am Ende) denselben Routen zuordnen würde, dazu Kodierungen und unbekannte Wege.
_VARIANTS = [
    "Params/{id}", "PARAMS/{id}", "pArams/{id}", "Download/{id}", "DOWNLOAD/{id}",
    "Content/{id}/images/a.png", "CONTENT/{id}/x", "Play/{id}", "PLAY/{id}",
    "params//{id}", "/params/{id}", "params/{id}/", "params/{id}//", "download/{id}/", "play/{id}/",
    "%50arams/{id}", "%50ARAMS/{id}", "Params%2F{id}", "params/{id}%2F", "params%2F%2F{id}",
    "params/{id}%3Faction=x", "params/{id}%23x", "params/{id}%252F", "params%5C{id}",
    "params/%2e%2e/params/{id}", "core/%2e%2e/params/{id}", "core/%2E%2E/Params/{id}", "content/{id}/%2e%2e/x",
    "params/{id}/x", "content/{id}", "params/x{id}",
    "contentUserData/{id}/state/0", "finishedData", "new", "internal/contents/{id}", "shell/Editor", "shell",
    "core", "libraries",
]


def test_proxy_path_variants_do_not_bypass_course_check(client, completed_setup, service, upstream, make_teacher):
    cid, _ = _course(client)
    content_id = _content(client, cid)
    stranger, tid = make_teacher()

    # fremde Lehrkraft: nichts davon erreicht den Dienst
    for variant in [*_VARIANTS, "params/{id}", "download/{id}", "play/{id}", "content/{id}/images/a.png",
                    "%70arams/{id}", "params%2F{id}", "content%2F{id}%2Fimages%2Fa.png"]:
        r = stranger.get("/h5p/" + variant.format(id=content_id))
        assert r.status_code in (403, 404), (variant, r.status_code)
        assert "geheim" not in r.text, variant
    assert upstream == []

    # auch für Mitglieder gibt es nur die exakten Wege
    for variant in _VARIANTS:
        r = client.get("/h5p/" + variant.format(id=content_id))
        assert r.status_code == 404, (variant, r.status_code)
    assert upstream == []

    # Mitglieder (Besitzerin, Betrachter) kommen mit den regulären Wegen durch;
    # an den Dienst geht genau der geprüfte Pfad
    client.put(f"/api/v1/courses/{cid}/members/{tid}", json={"role": "viewer"})
    regular = [f"params/{content_id}", f"download/{content_id}", f"play/{content_id}",
               f"content/{content_id}/images/a.png", "core/js/h5p.js", "editor/scripts/h5peditor.js",
               "libraries/H5P.MultiChoice-1.16/language/de.json", "temp-files/images/a.png"]
    for who in (client, stranger):
        for path in regular:
            upstream.clear()
            r = who.get("/h5p/" + path)
            assert r.status_code == 200, (path, r.status_code)
            assert upstream == ["/h5p/" + path]
    upstream.clear()
    assert client.get("/h5p/ajax?action=content-type-cache").status_code == 200
    assert client.get(f"/h5p/shell/editor?course={cid}&contentId={content_id}").status_code == 200
    assert upstream == ["/h5p/ajax", "/h5p/shell/editor"]
    # prozentkodiert, aber derselbe Weg: wird wie der reguläre geprüft und weitergereicht
    upstream.clear()
    assert client.get(f"/h5p/%70arams/{content_id}").status_code == 200
    assert upstream == [f"/h5p/params/{content_id}"]


def test_proxy_ajax_variants_do_not_bypass_install_check(client, completed_setup, service, upstream, make_teacher):
    teacher, _ = make_teacher()
    for who in (teacher, client):
        for path in ("AJAX", "Ajax", "ajax/", "ajax//", "%41JAX", "ajax%2F", "ajax%3Faction=library-install"):
            for action in ("library-install&id=H5P.Unerlaubt", "library-upload"):
                r = who.post(f"/h5p/{path}?action={action}")
                assert r.status_code == 404, (path, action, r.status_code)
    r = teacher.post("/h5p/ajax?action=library-install&id=H5P.MultiChoice")
    assert r.status_code == 403 and r.json()["error"]["code"] == "H5P_INSTALL_FORBIDDEN"
    assert teacher.post("/h5p/ajax?action=library-upload").status_code == 403
    r = client.post("/h5p/ajax?action=library-install&id=H5P.Unerlaubt")
    assert r.status_code == 403 and r.json()["error"]["code"] == "H5P_LIBRARY_NOT_ALLOWED"
    assert upstream == []
    assert client.post("/h5p/ajax?action=library-install&id=H5P.MultiChoice").status_code == 200
    assert upstream == ["/h5p/ajax"]


def test_proxy_route_allowlist():
    ok = {"ajax": ("ajax", None), "shell/editor": ("shell/editor", None), "shell/save": ("shell/save", None),
          "params/12": ("params", "12"), "download/12": ("download", "12"), "play/12": ("play", "12"),
          "content/12/images/a b.png": ("content", "12"), "core/js/h5p.js": ("core", None),
          "editor/scripts/x.js": ("editor", None), "libraries/H5P.X-1.0/x.js": ("libraries", None),
          "temp-files/images/a.png": ("temp-files", None)}
    for path, expected in ok.items():
        assert h5p_proxy._route(path) == expected
    for path in ("", "/", "Params/12", "params/12/", "params//12", "/params/12", "params/12/x", "params/١٢",
                 "params/12?x", "params/12#x", "params/%31", "params\\12", "content/12", "content/12/../13/x",
                 "core/../params/12", "core/./x", "core", "core/", "ajax/", "AJAX", "shell", "shell/other",
                 "shell/editor/x", "contentUserData/12/state/0", "finishedData", "new", "params/12\n"):
        with pytest.raises(Exception) as e:
            h5p_proxy._route(path)
        assert e.value.status_code == 404, path


def test_content_type_list_is_filtered():
    body = json.dumps({"libraries": [{"machineName": "H5P.MultiChoice"}, {"machineName": "H5P.Chart"}], "outdated": False}).encode()
    out = json.loads(h5p_proxy._filter_content_types(body, {"H5P.MultiChoice"}))
    assert [lib["machineName"] for lib in out["libraries"]] == ["H5P.MultiChoice"]


def test_admin_libraries_superadmin_only(client, completed_setup, service, make_teacher):
    r = client.get("/api/v1/admin/h5p/libraries")
    assert r.status_code == 200
    names = [t["machineName"] for t in r.json()["data"]["contentTypes"]]
    assert "H5P.MultiChoice" in names and "H5P.Unerlaubt" not in names
    assert "H5P.TrueFalse" in names  # freigegeben, aber im Dienst noch unbekannt
    assert client.post("/api/v1/admin/h5p/libraries/H5P.Unerlaubt/install").status_code == 422
    assert client.post("/api/v1/admin/h5p/libraries/H5P.TrueFalse/install").status_code == 200
    assert service.calls[-1] == ("install", "H5P.TrueFalse", "superadmin")
    teacher, _ = make_teacher()
    assert teacher.get("/api/v1/admin/h5p/libraries").status_code == 403
    assert client.get("/admin/h5p").status_code == 200


# --- Export und Vorschau ------------------------------------------------------

def _with_standalone(player_root):
    sa = player_root / "h5p-standalone" / "styles"
    sa.mkdir(parents=True, exist_ok=True)
    (player_root / "h5p-standalone" / "main.bundle.js").write_text("/* sa */")
    (player_root / "h5p-standalone" / "frame.bundle.js").write_text("/* frame */")
    (sa / "h5p.css").write_text("/* h5p */")


def test_export_collects_libraries_once(client, completed_setup, service, fake_player):  # noqa: F811
    _with_standalone(fake_player)
    cid, lid = _course(client)
    ids = [_content(client, cid, f"Frage {i}") for i in range(3)]
    for c in ids:
        _block(client, cid, lid, c)
    job = client.post(f"/api/v1/courses/{cid}/exports", json={"format": "scorm2004"}).json()["data"]
    status = client.get(f"/api/v1/exports/{job['id']}").json()["data"]
    assert status["status"] == "done", status
    zf = zipfile.ZipFile(io.BytesIO(client.get(status["downloadUrl"]).content))
    names = zf.namelist()
    assert names.count("h5p/libraries/H5P.MultiChoice-1.16/library.json") == 1
    assert "h5p/libraries/H5P.Question-1.5/library.json" in names
    assert not any("H5PEditor." in n for n in names)
    for c in ids:
        assert f"h5p/content/{c}/h5p.json" in names
        assert f"h5p/content/{c}/content/images/a.png" in names
    assert "h5p-standalone/main.bundle.js" in names
    index = zf.read("index.html").decode()
    assert '<script src="h5p-standalone/main.bundle.js"></script>' in index
    assert json.loads(zf.read("content.json"))["h5p"] == "h5p"
    manifest = zf.read("imsmanifest.xml").decode()
    assert f'href="h5p/content/{ids[0]}/h5p.json"' in manifest

    # Offline-HTML: ohne H5P-Dateien, Player zeigt einen Hinweis
    job = client.post(f"/api/v1/courses/{cid}/exports", json={"format": "html"}).json()["data"]
    status = client.get(f"/api/v1/exports/{job['id']}").json()["data"]
    zf = zipfile.ZipFile(io.BytesIO(client.get(status["downloadUrl"]).content))
    assert not any(n.startswith("h5p") for n in zf.namelist())


def test_export_fails_cleanly_without_service(client, completed_setup, service, fake_player, monkeypatch):  # noqa: F811
    _with_standalone(fake_player)
    cid, lid = _course(client)
    _block(client, cid, lid, _content(client, cid))

    def down(*a, **k):
        raise h5p_client.H5PUnavailable("weg")

    monkeypatch.setattr(h5p_client, "export_package", down)
    job = client.post(f"/api/v1/courses/{cid}/exports", json={"format": "scorm12"}).json()["data"]
    status = client.get(f"/api/v1/exports/{job['id']}").json()["data"]
    assert status["status"] == "failed" and "H5P" in status["error"]


def test_preview_serves_h5p_files_of_this_course_only(client, completed_setup, service, fake_player):  # noqa: F811
    _with_standalone(fake_player)
    cid, lid = _course(client)
    content_id = _content(client, cid)
    _block(client, cid, lid, content_id)
    url = client.post(f"/api/v1/courses/{cid}/preview").json()["data"]["url"]
    from fastapi.testclient import TestClient

    from app.main import app
    with TestClient(app, base_url="http://scormit.test") as anon:
        page = anon.get(url).text
        assert "h5p-standalone/main.bundle.js" in page
        assert anon.get(url + "h5p-standalone/main.bundle.js").status_code == 200
        assert anon.get(url + "h5p-standalone/../../player.js").status_code == 404
        r = anon.get(url + f"h5p/content/{content_id}/h5p.json")
        assert r.status_code == 200 and r.headers["access-control-allow-origin"] == "*"
        assert ("file", f"content/{content_id}/h5p.json") in service.calls
        assert anon.get(url + "h5p/content/12345/h5p.json").status_code == 404
        assert anon.get(url + "h5p/libraries/H5P.MultiChoice-1.16/library.json").status_code == 200


# --- Aufräumen und Git-Spiegel (5.5) ------------------------------------------

def test_cleanup_removes_orphans_after_7_days(client, completed_setup, service, db):
    cid, lid = _course(client)
    used = _content(client, cid, "benutzt")
    in_version = _content(client, cid, "in Version")
    orphan = _content(client, cid, "verwaist")
    _block(client, cid, lid, in_version)
    client.post(f"/api/v1/courses/{cid}/versions")
    blocks = client.get(f"/api/v1/courses/{cid}").json()["data"]["course"]["lessons"][0]["blocks"]
    client.delete(f"/api/v1/courses/{cid}/blocks/{blocks[0]['id']}")
    _block(client, cid, lid, used)
    service.contents["555"] = {"library": MC, "params": {}, "title": "ohne Kurs"}

    # Jetzt: Kurs-Inhalte sind zu jung; nur der alte Inhalt ohne Kurs geht.
    assert h5p.cleanup(db, datetime.now(timezone.utc)) == 1
    db.commit()
    assert service.deleted == ["555"]
    assert db.query(H5PContent).count() == 3
    # Nach 8 Tagen: der verwaiste Kurs-Inhalt geht, benutzte bleiben.
    service.deleted.clear()
    h5p.cleanup(db, datetime.now(timezone.utc) + timedelta(days=8))
    db.commit()
    assert service.deleted == [orphan]
    assert used not in service.deleted and in_version not in service.deleted
    assert {r.content_id for r in db.query(H5PContent)} == {used, in_version}


def test_git_mirror_writes_h5p_params(client, completed_setup, service, db, tmp_path):
    cid, lid = _course(client)
    content_id = _content(client, cid)
    _block(client, cid, lid, content_id)
    client.post(f"/api/v1/courses/{cid}/versions")
    db.query(CourseVersion).update({CourseVersion.git_commit: None})
    db.commit()
    repo = tmp_path / "repo"
    assert git_mirror.sync_pending(db, repo) == 1
    data = json.loads((repo / "courses" / cid / "h5p" / f"{content_id}.json").read_text(encoding="utf-8"))
    assert data == {"library": MC, "title": "Frage", "params": {"question": "?"}}
    assert subprocess.run(["git", "-C", str(repo), "status", "--porcelain"], capture_output=True, text=True).stdout == ""
