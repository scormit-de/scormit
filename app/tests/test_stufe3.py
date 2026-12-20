"""Stufe 3: Paketinhalt, Manifeste (XSD), Exporter, Export-API, Vorschau, Aufräumen."""
from __future__ import annotations

import io
import json
import os
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.models import AuditLog, CourseVersion, ExportJob
from app.services import exporter, preview, scorm_manifest

from .test_stufe2 import _block, _course, _png, _text, _upload


@pytest.fixture(autouse=True)
def fake_player(tmp_path, monkeypatch):
    """Player-Build-Ersatz: die Python-Tests brauchen kein Node."""
    root = tmp_path / "player"
    (root / "fonts" / "andika").mkdir(parents=True)
    (root / "player.js").write_text("/* player */")
    (root / "player.css").write_text("/* css */")
    (root / "runtime.js").write_text("/* runtime */")
    (root / "fonts" / "andika" / "andika.css").write_text(
        "/* andika-latin-400-normal */\n@font-face {font-family: 'Andika'; src: url(./andika-latin-400-normal.woff2) format('woff2');}\n"
        "/* andika-latin-ext-400-normal */\n@font-face {font-family: 'Andika'; src: url(./andika-latin-ext-400-normal.woff2) format('woff2');}\n"
    )
    (root / "fonts" / "andika" / "andika-latin-400-normal.woff2").write_bytes(b"wOF2latin")
    (root / "fonts" / "andika" / "andika-latin-ext-400-normal.woff2").write_bytes(b"wOF2ext")
    monkeypatch.setenv("PLAYER_DIR", str(root))
    return root


def _course_with_content(client, hidden=True):
    cid, lid = _course(client, "Brüche & <Dezimalzahlen>")
    _block(client, cid, lid, _text("Sichtbar"))
    ref = _upload(client, _png()).json()["data"]["ref"]
    _block(client, cid, lid, {"media": ref, "decorative": False, "alt": "Ein rotes Quadrat"}, "image")
    if hidden:
        r = client.post(f"/api/v1/courses/{cid}/lessons/{lid}/blocks",
                        json={"type": "text", "data": _text("Geheim"), "hidden": True})
        assert r.status_code == 201
    return cid, lid, ref


def _zip(data: bytes) -> zipfile.ZipFile:
    return zipfile.ZipFile(io.BytesIO(data))


def _export(client, cid, fmt="scorm2004", **extra):
    r = client.post(f"/api/v1/courses/{cid}/exports", json={"format": fmt, **extra})
    assert r.status_code == 202, r.text
    job = r.json()["data"]
    # TestClient führt die Hintergrundaufgabe direkt nach der Antwort aus.
    status = client.get(f"/api/v1/exports/{job['id']}").json()["data"]
    return job, status


# --- Exporter und Paket -----------------------------------------------------

def test_scorm2004_package(client, completed_setup, db):
    cid, _, ref = _course_with_content(client)
    job, status = _export(client, cid, "scorm2004")
    assert status["status"] == "done", status
    assert status["downloadUrl"] == f"/api/v1/exports/{job['id']}/download"

    r = client.get(status["downloadUrl"])
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/zip"
    assert "brueche-dezimalzahlen-v1-scorm2004.zip" in r.headers["content-disposition"]
    zf = _zip(r.content)
    names = zf.namelist()
    sha = ref.removeprefix("sha256:")
    assert set(names) == {"imsmanifest.xml", "index.html", "player.js", "player.css", "content.json",
                          f"media/{sha}.png"}
    content = json.loads(zf.read("content.json"))
    assert content["tracking"] == "scorm2004"
    assert content["version"] == 1
    assert content["media"] == {sha: f"media/{sha}.png"}
    texts = json.dumps(content["course"])
    assert "Sichtbar" in texts and "Geheim" not in texts  # ausgeblendet fällt weg

    manifest = zf.read("imsmanifest.xml").decode()
    assert "2004 4th Edition" in manifest
    assert 'adlcp:scormType="sco"' in manifest
    assert "Brüche &amp; &lt;Dezimalzahlen&gt;" in manifest
    assert "minNormalizedMeasure" not in manifest  # ohne Bestehensgrenze
    for name in names:
        if name != "imsmanifest.xml":
            assert f'href="{name}"' in manifest

    index = zf.read("index.html").decode()
    assert '<script src="player.js"></script>' in index
    assert "Content-Security-Policy" in index
    assert "Brüche &amp; &lt;Dezimalzahlen&gt;" in index
    assert "runtime.js" not in index

    # Export legt eine Version an
    version = db.query(CourseVersion).one()
    assert (version.source, version.note) == ("export", "Export SCORM 2004")
    assert db.query(AuditLog).filter(AuditLog.action == "course.export_started").count() == 1


def test_scorm12_package(client, completed_setup):
    cid, _, _ = _course_with_content(client, hidden=False)
    _, status = _export(client, cid, "scorm12")
    zf = _zip(client.get(status["downloadUrl"]).content)
    manifest = zf.read("imsmanifest.xml").decode()
    assert "<schemaversion>1.2</schemaversion>" in manifest
    assert 'adlcp:scormtype="sco"' in manifest
    assert "masteryscore" not in manifest  # V1: Player meldet selbst
    assert json.loads(zf.read("content.json"))["tracking"] == "scorm12"


def test_offline_html_package(client, completed_setup, db):
    cid, _, _ = _course_with_content(client)
    client.patch(f"/api/v1/courses/{cid}", json={"theme": {"primaryColor": "#0d6efd", "font": "andika"}})
    from app.services import settings as s
    s.set_value(db, "share_host", "scormit.test")
    s.set_value(db, "imprint_text", "Schule am See")
    db.commit()
    _, status = _export(client, cid, "html")
    zf = _zip(client.get(status["downloadUrl"]).content)
    names = set(zf.namelist())
    assert "content.json" not in names and "imsmanifest.xml" not in names
    assert {"index.html", "player.js", "player.css", "fonts/andika.css"} <= names
    index = zf.read("index.html").decode()
    assert '<script id="scormit-content" type="application/json">' in index
    assert "file:" in index  # CSP für file://
    embedded = index.split('type="application/json">', 1)[1].split("</script>", 1)[0]
    content = json.loads(embedded)
    assert content["tracking"] == "none"
    assert content["legal"] == {"imprint": "https://scormit.test/impressum"}
    assert "<Dezimalzahlen>" not in embedded  # < maskiert, kann den Skriptblock nicht schließen
    css = zf.read("fonts/andika.css").decode()
    assert "data:font/woff2;base64," in css and "latin-ext" not in css


def test_same_version_gives_identical_zip(client, completed_setup, db):
    cid, _, _ = _course_with_content(client)
    client.post(f"/api/v1/courses/{cid}/versions")
    _, a = _export(client, cid, "scorm2004", version=1)
    _, b = _export(client, cid, "scorm2004", version=1)
    za = client.get(a["downloadUrl"]).content
    zb = client.get(b["downloadUrl"]).content
    assert za == zb
    assert db.query(CourseVersion).count() == 1  # bestehende Version: keine neue
    assert all(i.date_time == (1980, 1, 1, 0, 0, 0) for i in _zip(za).infolist())


def test_passing_score_in_2004_manifest():
    course = {"id": "c", "title": "T", "settings": {"passingScore": 80}}
    xml = scorm_manifest.scorm2004(course, 3, ["index.html"]).decode()
    assert "<imsss:minNormalizedMeasure>0.80</imsss:minNormalizedMeasure>" in xml
    assert 'satisfiedByMeasure="true"' in xml
    assert 'identifier="scormit-c-v3"' in xml


# --- XSD-Prüfung (3.3) ------------------------------------------------------

XSD_DIR = Path(os.environ.get("XSD_DIR", "/nicht-da"))


def _schema(folder: Path, imports: dict[str, str]):
    from lxml import etree

    wrapper = ['<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">']
    for ns, file in imports.items():
        wrapper.append(f'<xs:import namespace="{ns}" schemaLocation="{(folder / file).as_uri()}"/>')
    wrapper.append("</xs:schema>")
    return etree.XMLSchema(etree.fromstring("".join(wrapper).encode(), base_url=folder.as_uri() + "/"))


@pytest.mark.skipif(not XSD_DIR.is_dir(), reason="XSDs fehlen (scripts/fetch-scorm-xsd.sh)")
@pytest.mark.parametrize("passing", [0, 75])
def test_scorm2004_manifest_validates_against_xsd(passing):
    from lxml import etree

    schema = _schema(XSD_DIR / "scorm2004", {
        "http://www.imsglobal.org/xsd/imscp_v1p1": "imscp_v1p1.xsd",
        "http://www.adlnet.org/xsd/adlcp_v1p3": "adlcp_v1p3.xsd",
        "http://www.adlnet.org/xsd/adlseq_v1p3": "adlseq_v1p3.xsd",
        "http://www.adlnet.org/xsd/adlnav_v1p3": "adlnav_v1p3.xsd",
        "http://www.imsglobal.org/xsd/imsss": "imsss_v1p0.xsd",
    })
    course = {"id": "abc", "title": "Brüche & Co", "settings": {"passingScore": passing}}
    xml = scorm_manifest.scorm2004(course, 2, ["index.html", "player.js", "media/a.png"])
    doc = etree.fromstring(xml)
    assert schema.validate(doc), schema.error_log


@pytest.mark.skipif(not XSD_DIR.is_dir(), reason="XSDs fehlen (scripts/fetch-scorm-xsd.sh)")
def test_scorm12_manifest_validates_against_xsd():
    from lxml import etree

    schema = _schema(XSD_DIR / "scorm12", {
        "http://www.imsproject.org/xsd/imscp_rootv1p1p2": "imscp_rootv1p1p2.xsd",
        "http://www.adlnet.org/xsd/adlcp_rootv1p2": "adlcp_rootv1p2.xsd",
    })
    xml = scorm_manifest.scorm12({"id": "abc", "title": "T", "settings": {}}, 1, ["index.html"])
    doc = etree.fromstring(xml)
    assert schema.validate(doc), schema.error_log


# --- Export-API -------------------------------------------------------------

def test_export_rules(client, completed_setup, db, make_teacher):
    cid, lid = _course(client)
    # leerer Kurs → Fehler aus /validate
    r = client.post(f"/api/v1/courses/{cid}/exports", json={"format": "scorm12"})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "COURSE_INVALID"
    assert r.json()["error"]["problems"][0]["code"] == "COURSE_EMPTY"
    assert db.query(CourseVersion).count() == 0

    _block(client, cid, lid)
    from app.services import settings as s
    s.set_value(db, "export_formats", ["scorm2004"])
    db.commit()
    r = client.post(f"/api/v1/courses/{cid}/exports", json={"format": "html"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "EXPORT_FORMAT_DISABLED"

    job, _ = _export(client, cid, "scorm2004")
    other, _ = make_teacher()
    assert other.get(f"/api/v1/exports/{job['id']}").status_code == 404
    assert other.get(f"/api/v1/exports/{job['id']}/download").status_code == 404
    assert client.post(f"/api/v1/courses/{cid}/exports", json={"format": "scorm2004", "version": 9}).status_code == 404


def test_export_expired_and_cleanup(client, completed_setup, db):
    cid, lid = _course(client)
    _block(client, cid, lid)
    job, status = _export(client, cid)
    row = db.get(ExportJob, job["id"])
    row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db.commit()
    r = client.get(status["downloadUrl"])
    assert r.status_code == 410 and r.json()["error"]["code"] == "EXPORT_EXPIRED"
    assert exporter.cleanup(db, datetime.now(timezone.utc)) == 1
    db.commit()
    assert db.query(ExportJob).count() == 0
    assert not exporter.export_path(job["id"]).exists()


def test_export_without_player_fails_cleanly(client, completed_setup, db, monkeypatch, tmp_path):
    monkeypatch.setenv("PLAYER_DIR", str(tmp_path / "leer"))
    cid, lid = _course(client)
    _block(client, cid, lid)
    _, status = _export(client, cid)
    assert status["status"] == "failed"
    assert "Player" in status["error"]
    assert status["downloadUrl"] is None


# --- Vorschau (3.6) ---------------------------------------------------------

def test_preview_is_sandboxed_and_cookie_free(client, completed_setup):
    cid, _, ref = _course_with_content(client)
    r = client.post(f"/api/v1/courses/{cid}/preview", json={"runtime": "scorm12"})
    assert r.status_code == 200
    url = r.json()["data"]["url"]
    assert url.startswith("/preview/") and url.endswith("/")

    from fastapi.testclient import TestClient

    from app.main import app
    with TestClient(app, base_url="http://scormit.test") as anon:  # ohne Sitzung
        page = anon.get(url)
        assert page.status_code == 200
        csp = page.headers["content-security-policy"]
        assert csp.startswith("sandbox allow-scripts")
        assert "allow-same-origin" not in csp
        assert page.headers["access-control-allow-origin"] == "*"
        assert "set-cookie" not in page.headers  # auch kein CSRF-Cookie
        assert 'data-runtime="scorm12"' in page.text
        content = anon.get(url + "content.json").json()
        assert content["tracking"] == "scorm12"
        sha = ref.removeprefix("sha256:")
        assert anon.get(url + f"media/{sha}.png").status_code == 200
        assert anon.get(url + "player.js").headers["access-control-allow-origin"] == "*"
        # nur Medien dieses Inhalts, keine anderen Pfade
        assert anon.get(url + f"media/{'0' * 64}.png").status_code == 404
        assert anon.get(url + "../../api/v1/me").status_code in (401, 404)
        assert anon.get("/preview/" + "x" * 32 + "/").status_code == 404
        # API mit der Vorschau-Antwort: kein ACAO für Origin null
        api = anon.get("/api/v1/me", headers={"Origin": "null"})
        assert "access-control-allow-origin" not in api.headers


def test_preview_freezes_revision_and_expires(client, completed_setup, monkeypatch):
    cid, lid = _course(client)
    _block(client, cid, lid, _text("Vorher"))
    url = client.post(f"/api/v1/courses/{cid}/preview").json()["data"]["url"]
    _block(client, cid, lid, _text("Nachher"))
    content = client.get(url + "content.json").json()
    assert "Nachher" not in json.dumps(content) and "Vorher" in json.dumps(content)
    token = url.split("/")[2]
    path = preview.preview_dir() / f"{token}.json"
    record = json.loads(path.read_text())
    record["expires"] = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
    path.write_text(json.dumps(record))
    assert client.get(url).status_code == 404
    assert not path.exists()


def test_preview_cleanup(client, completed_setup, tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    cid, lid = _course(client)
    _block(client, cid, lid)
    client.post(f"/api/v1/courses/{cid}/preview")
    assert preview.cleanup(datetime.now(timezone.utc) + timedelta(hours=3)) == 1


def test_editor_viewer_can_preview_but_not_export(client, completed_setup, make_teacher):
    cid, lid = _course(client)
    _block(client, cid, lid)
    other, other_id = make_teacher()
    client.put(f"/api/v1/courses/{cid}/members/{other_id}", json={"role": "viewer"})
    assert other.post(f"/api/v1/courses/{cid}/preview").status_code == 200
    r = other.post(f"/api/v1/courses/{cid}/exports", json={"format": "scorm2004"})
    assert r.status_code == 403  # Export des Arbeitsstands legt eine Version an → editor nötig
    client.post(f"/api/v1/courses/{cid}/versions")
    assert other.post(f"/api/v1/courses/{cid}/exports", json={"format": "scorm2004", "version": 1}).status_code == 202
