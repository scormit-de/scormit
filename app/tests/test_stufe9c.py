"""Stufe 9c: Konto-Sicherung – Export, Probelauf, Einspielen, ZIP-Angriffe, Rechte, Erinnerung."""
from __future__ import annotations

import io
import json
import zipfile
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.models import Course, CourseMember, CourseVersion, User, UserBackup
from app.services import backups, media

from .test_stufe2 import _block, _course, _png, _upload
from .test_stufe5 import MC, service  # noqa: F401 — Fixture

TEXT = {"doc": {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "Hallo $x^2$"}]}]}}
VTT = b"WEBVTT\n\n00:00.000 --> 00:01.000\nHallo\n"


@pytest.fixture(autouse=True)
def _data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))


@pytest.fixture
def mails(monkeypatch):
    sent: list[dict] = []
    monkeypatch.setattr(backups, "_send_mail", lambda db, **kw: sent.append(kw) or True)
    return sent


def _rich_course(client, title="Zellen"):
    cid, lid = _course(client, title)
    image = _upload(client, _png()).json()["data"]["ref"]
    vtt = _upload(client, VTT, "de.vtt", "text/vtt").json()["data"]["ref"]
    _block(client, cid, lid, TEXT)
    _block(client, cid, lid, {"media": image, "decorative": False, "alt": "Ein rotes Quadrat"}, "image")
    _block(client, cid, lid, {"latex": "\\frac{1}{2}"}, "math")
    assert client.post(f"/api/v1/courses/{cid}/versions", json={"note": "vor dem Umbau"}).status_code == 201
    _block(client, cid, lid, {"items": [{"title": "A", "body": "B"}]}, "accordion")
    return cid, lid, image, vtt


def _build(client, db) -> tuple[dict, bytes]:
    r = client.post("/api/v1/me/backups")
    assert r.status_code == 202, r.text
    assert backups.process_next(db) is True
    state = client.get("/api/v1/me/backups").json()["data"]
    item = state["items"][0]
    assert item["status"] == "ready", item
    zip_bytes = client.get(f"/api/v1/me/backups/{item['id']}/download").content
    return item, zip_bytes


def _import(client, data: bytes, name="sicherung.zip"):
    return client.post("/api/v1/me/backups/import", files={"file": (name, data, "application/zip")})


def test_export_contents_and_no_secrets(client, completed_setup, db):
    cid, _, image, _ = _rich_course(client)
    other, _ = _course(client, "Zweiter Kurs")
    # Token mit Geheimnis anlegen – darf nie in der Sicherung stehen
    token = client.post("/api/v1/api-tokens", json={"name": "t", "scopes": ["courses:read"]})
    assert token.status_code == 201, token.text
    secret = token.json()["data"]["token"]
    item, data = _build(client, db)
    assert item["courses"] == 2
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        names = set(zf.namelist())
        manifest = json.loads(zf.read("manifest.json"))
        assert manifest["format"] == "scormit-account-backup" and manifest["backup_format_version"] == 1
        assert {f["path"] for f in manifest["files"]} == names - {"manifest.json"}
        assert f"content/{cid}/course.json" in names and f"content/{cid}/versions/1.json" in names
        assert f"media/{image.removeprefix('sha256:')}.png" in names
        assert "README.html" in names and "account.json" in names
        account = json.loads(zf.read("account.json"))
        assert {c["title"] for c in account["courses"]} == {"Zellen", "Zweiter Kurs"}
        assert account["courses"][0]["versions"][0]["note"] == "vor dem Umbau"
        blob = b"".join(zf.read(n) for n in names)
    assert b"$argon2" not in blob  # keine Passwort-Hashes
    assert secret and secret.encode() not in blob and secret[:12].encode() not in blob  # kein Token
    assert completed_setup["password"].encode() not in blob


def test_roundtrip_to_other_user(client, completed_setup, db, make_teacher):
    cid, _, image, _ = _rich_course(client)
    _, data = _build(client, db)
    other, other_id = make_teacher(email="bea@example.com")
    r = _import(other, data)
    assert r.status_code == 201, r.text
    preview = r.json()["data"]["preview"]
    assert preview["courses"][0]["title"] == "Zellen" and preview["courses"][0]["versions"] == 1
    assert db.execute(select(CourseMember).where(CourseMember.user_id == other_id)).first() is None  # Probelauf schreibt nichts
    r = other.post(f"/api/v1/me/backups/import/{r.json()['data']['id']}/apply")
    assert r.status_code == 200, r.text
    created = r.json()["data"]["created"]
    assert [c["title"] for c in created] == ["Zellen"]
    new_id = created[0]["id"]
    assert new_id != cid
    course = other.get(f"/api/v1/courses/{new_id}").json()["data"]
    assert course["role"] == "owner"
    doc = course["course"]
    assert doc["id"] == new_id
    types = [b["type"] for b in doc["lessons"][0]["blocks"]]
    assert types == ["text", "image", "math", "accordion"]
    new_image = doc["lessons"][0]["blocks"][1]["data"]["media"]
    assert other.get(f"/api/v1/media/{new_image.removeprefix('sha256:')}").status_code == 200
    versions = other.get(f"/api/v1/courses/{new_id}/versions").json()["data"]
    assert [v["number"] for v in versions] == [1] and versions[0]["note"] == "vor dem Umbau"
    db.expire_all()
    v = db.execute(select(CourseVersion).where(CourseVersion.course_id == new_id)).scalar_one()
    assert v.snapshot["id"] == new_id and v.source == "restore"
    # nochmal einspielen → Titel mit „(importiert)“, nichts überschrieben
    again = _import(other, data).json()["data"]
    assert again["preview"]["courses"][0]["newTitle"] == "Zellen (importiert)"
    other.post(f"/api/v1/me/backups/import/{again['id']}/apply")
    titles = sorted(t for (t,) in db.execute(select(Course.title).join(CourseMember, CourseMember.course_id == Course.id)
                                             .where(CourseMember.user_id == other_id)))
    assert titles == ["Zellen", "Zellen (importiert)"]
    # ein zweites Mal anwenden geht nicht
    assert other.post(f"/api/v1/me/backups/import/{again['id']}/apply").status_code == 409


def test_roundtrip_with_h5p(client, completed_setup, db, service):  # noqa: F811
    cid, lid = _course(client, "Mit H5P")
    r = client.post(f"/api/v1/courses/{cid}/h5p/contents", json={"library": MC, "title": "Frage", "params": {"q": 1}})
    content_id = r.json()["data"]["contentId"]
    client.post(f"/api/v1/courses/{cid}/lessons/{lid}/blocks", json={"type": "h5p", "data": {
        "contentId": content_id, "library": MC, "title": "Frage", "points": 1}})
    _, data = _build(client, db)
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        assert f"h5p/{content_id}.h5p" in zf.namelist()
    row = _import(client, data).json()["data"]
    result = client.post(f"/api/v1/me/backups/import/{row['id']}/apply").json()["data"]
    assert result["h5pFailed"] == []
    doc = client.get(f"/api/v1/courses/{result['created'][0]['id']}").json()["data"]["course"]
    new_cid = doc["lessons"][0]["blocks"][0]["data"]["contentId"]
    assert new_cid != content_id and new_cid in service.contents


def _zip(files: dict[str, bytes], manifest: dict | None = None, extra: dict[str, bytes] | None = None) -> bytes:
    import hashlib
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        entries = []
        for name, data in files.items():
            zf.writestr(name, data)
            entries.append({"path": name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()})
        m = manifest or {"format": "scormit-account-backup", "backup_format_version": 1, "files": entries}
        zf.writestr("manifest.json", json.dumps(m))
        for name, data in (extra or {}).items():
            zf.writestr(name, data)
    return buf.getvalue()


def _valid_files(client, db) -> dict[str, bytes]:
    _rich_course(client)
    _, data = _build(client, db)
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        return {n: zf.read(n) for n in zf.namelist() if n != "manifest.json"}


@pytest.mark.parametrize("attack", ["checksum", "extra", "traversal", "newer", "not_zip", "no_manifest", "bad_course", "bomb"])
def test_zip_attacks_rejected_before_writing(client, completed_setup, db, attack):
    files = _valid_files(client, db)
    before = db.execute(select(Course)).all()
    if attack == "checksum":
        data = _zip(files)
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            m = json.loads(zf.read("manifest.json"))
        m["files"][0]["sha256"] = "0" * 64
        data = _zip(files, manifest=m)
    elif attack == "extra":
        data = _zip(files, extra={"content/x.sh": b"rm -rf /"})
    elif attack == "traversal":
        data = _zip(files, extra={"../../etc/passwd": b"x"})
    elif attack == "newer":
        data = _zip(files, manifest={"format": "scormit-account-backup", "backup_format_version": 99, "app_version": "9.0", "files": []})
    elif attack == "not_zip":
        data = b"PK\x03\x04kaputt"
    elif attack == "no_manifest":
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("account.json", "{}")
        data = buf.getvalue()
    elif attack == "bad_course":
        name = next(n for n in files if n.endswith("/course.json"))
        doc = json.loads(files[name])
        doc["lessons"][0]["blocks"][0]["type"] = "script"
        files[name] = json.dumps(doc).encode()
        data = _zip(files)
    else:  # bomb
        files["media/" + "a" * 64 + ".png"] = b"\0" * (20 * 1024 * 1024)
        data = _zip({k: v for k, v in files.items()})
        with zipfile.ZipFile(io.BytesIO(data), "w", zipfile.ZIP_DEFLATED) as _:
            pass
        buf = io.BytesIO()
        import hashlib
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            entries = []
            for name, content in files.items():
                zf.writestr(name, content)
                entries.append({"path": name, "size": len(content), "sha256": hashlib.sha256(content).hexdigest()})
            zf.writestr("manifest.json", json.dumps({"format": "scormit-account-backup", "backup_format_version": 1, "files": entries}))
        data = buf.getvalue()
    r = _import(client, data)
    assert r.status_code in (413, 422), r.text
    if attack == "newer":
        assert r.json()["error"]["code"] == "BACKUP_VERSION_UNSUPPORTED"
    assert db.execute(select(Course)).all() == before
    row = db.execute(select(UserBackup).where(UserBackup.kind == "import")).scalars().all()[-1]
    assert row.status == "failed"
    assert not backups.file_path(row).exists()


def test_rights_and_limits(client, completed_setup, db, make_teacher):
    assert client.post("/api/v1/me/backups").status_code == 422  # noch kein Kurs
    _course(client)
    item, _ = _build(client, db)
    other, _ = make_teacher(email="carl@example.com")
    assert other.get(f"/api/v1/me/backups/{item['id']}/download").status_code == 404
    assert other.delete(f"/api/v1/me/backups/{item['id']}").status_code == 404
    # zweiter Auftrag, solange einer offen ist
    assert client.post("/api/v1/me/backups").status_code == 202
    assert client.post("/api/v1/me/backups").status_code == 409
    backups.process_next(db)
    # Tagesgrenze 3
    assert client.post("/api/v1/me/backups").status_code == 202
    backups.process_next(db)
    assert client.post("/api/v1/me/backups").status_code == 429
    # nur die neueste bleibt
    items = client.get("/api/v1/me/backups").json()["data"]["items"]
    assert [i["status"] for i in items if i["kind"] == "export"] == ["ready"]


def test_api_token_cannot_use_backups(client, completed_setup):
    r = client.post("/api/v1/api-tokens", json={"name": "t", "scopes": ["courses:read", "courses:write"]})
    if r.status_code not in (200, 201):
        pytest.skip("API-Tokens abgeschaltet")
    token = r.json()["data"]["token"]
    from fastapi.testclient import TestClient

    from app.main import app
    with TestClient(app, base_url="http://scormit.test") as bare:
        assert bare.get("/api/v1/me/backups", headers={"Authorization": f"Bearer {token}"}).status_code == 403


def test_disabled_by_admin(client, completed_setup, db):
    from app.services import settings as settings_service
    settings_service.set_value(db, "backups_enabled", False)
    db.commit()
    _course(client)
    assert client.post("/api/v1/me/backups").status_code == 403


def test_reminder_and_auto_schedule(client, completed_setup, db, mails):
    _course(client)
    r = client.put("/api/v1/me/backups/settings", json={"mode": "remind", "intervalDays": 7})
    assert r.status_code == 200 and r.json()["data"]["settings"] == {"mode": "remind", "intervalDays": 7}
    admin = db.execute(select(User).where(User.email == completed_setup["email"])).scalar_one()
    later = datetime.now(timezone.utc) + timedelta(days=8)
    assert backups.schedule_due(db, later) == {"reminded": 1, "scheduled": 0}
    assert mails[0]["recipient"] == completed_setup["email"] and "Erinnerung" in mails[0]["subject"]
    assert "/profil#sicherung" in mails[0]["body_text"]
    assert backups.schedule_due(db, later) == {"reminded": 0, "scheduled": 0}  # nicht doppelt

    client.put("/api/v1/me/backups/settings", json={"mode": "auto", "intervalDays": 14})
    db.expire_all()
    assert backups.schedule_due(db, later + timedelta(days=15)) == {"reminded": 0, "scheduled": 1}
    assert backups.process_next(db) is True
    ready = mails[-1]
    assert "fertig" in ready["subject"] and "download" not in ready["body_html"].lower().replace("download-link", "")
    db.expire_all()
    assert db.get(User, admin.id).backup_notified_at is not None
    assert client.put("/api/v1/me/backups/settings", json={"mode": "weekly"}).status_code == 422


def test_cleanup_expires_files(client, completed_setup, db):
    _course(client)
    item, _ = _build(client, db)
    row = db.execute(select(UserBackup).where(UserBackup.kind == "export")).scalar_one()
    path = backups.file_path(row)
    assert path.exists()
    assert backups.cleanup(db, datetime.now(timezone.utc) + timedelta(days=30)) >= 1
    db.commit()
    assert not path.exists()
    assert client.get(f"/api/v1/me/backups/{item['id']}/download").status_code == 404


def test_media_reprocessed_on_import(client, completed_setup, db, tmp_path):
    """Ein manipuliertes Bild (gültiger Hash im Manifest, aber Skript-SVG) wird beim Einspielen bereinigt."""
    files = _valid_files(client, db)
    name = next(n for n in files if n.startswith("media/") and n.endswith(".png"))
    evil = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script><rect width="1" height="1"/></svg>'
    svg_name = name[:-3] + "svg"
    files[svg_name] = evil
    del files[name]
    account = json.loads(files["account.json"])
    sha = name.removeprefix("media/").removesuffix(".png")
    account["courses"][0]["media"][sha] = svg_name
    files["account.json"] = json.dumps(account).encode()
    row = _import(client, _zip(files)).json()["data"]
    result = client.post(f"/api/v1/me/backups/import/{row['id']}/apply").json()["data"]
    doc = client.get(f"/api/v1/courses/{result['created'][0]['id']}").json()["data"]["course"]
    new = doc["lessons"][0]["blocks"][1]["data"]["media"].removeprefix("sha256:")
    stored = media.path_for(new).read_bytes()
    assert b"<script" not in stored


def test_import_upload_daily_limit(client, completed_setup, db):
    from app.services import settings as settings_service
    settings_service.set_value(db, "backup_max_per_day", 1)
    db.commit()
    assert _import(client, b"kein zip").status_code == 422
    assert _import(client, b"kein zip").status_code == 422
    assert _import(client, b"kein zip").status_code == 429
