"""Stufe 2a: Kurs-Operationen, Kursrollen, Medien, Versionen, Git-Spiegel, Prüfung."""
from __future__ import annotations

import io
import subprocess
import threading
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from PIL import Image

from app.models import CourseMedia, CourseVersion, MediaAsset
from app.services import course_ops, git_mirror, media, svg_sanitize
from app.services.cleanup import cleanup_media
from app.services.course_ops import OpError

TEXT = {"doc": {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "Hallo"}]}]}}


def _text(word: str) -> dict:
    return {"doc": {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": word}]}]}}


def _course(client, title="Kurs"):
    r = client.post("/api/v1/courses", json={"title": title})
    assert r.status_code == 201, r.text
    course = r.json()["data"]["course"]
    return course["id"], course["lessons"][0]["id"]


def _block(client, cid, lid, data=None, type_="text"):
    r = client.post(f"/api/v1/courses/{cid}/lessons/{lid}/blocks", json={"type": type_, "data": data or TEXT})
    assert r.status_code == 201, r.text
    return r.json()["data"]["block"]


def _png(color=(200, 30, 30), size=(8, 8)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()


def _upload(client, data: bytes, name="bild.png", mime="image/png"):
    return client.post("/api/v1/media", files={"file": (name, data, mime)})


# --- Operationen als reine Funktionen ---------------------------------------

def test_parse_if_match():
    assert course_ops.parse_if_match('"7"') == 7
    assert course_ops.parse_if_match('W/"3"') == 3
    assert course_ops.parse_if_match("4") == 4
    assert course_ops.parse_if_match(None) is None
    with pytest.raises(OpError) as exc:
        course_ops.parse_if_match('"abc"')
    assert exc.value.status == 400


def test_restore_keeps_revisions_growing():
    current = {"id": "c", "revision": 9, "lessons": [{"id": "l", "title": "L", "blocks": [
        {"id": "b", "type": "text", "rev": 5, "data": TEXT}]}]}
    snapshot = {"id": "c", "revision": 2, "lessons": [{"id": "l", "title": "L", "blocks": [
        {"id": "b", "type": "text", "rev": 1, "data": TEXT}, {"id": "n", "type": "text", "rev": 3, "data": TEXT}]}]}
    doc = course_ops.restored_document(current, snapshot)
    assert doc["revision"] == 10
    revs = {b["id"]: b["rev"] for b in doc["lessons"][0]["blocks"]}
    assert revs == {"b": 6, "n": 4}


# --- 2.1 Kurs-API -----------------------------------------------------------

def test_lessons_and_blocks_roundtrip(client, completed_setup):
    cid, lid = _course(client)
    r = client.post(f"/api/v1/courses/{cid}/lessons", json={"title": "Zweite", "position": 0})
    assert r.status_code == 201
    lessons = r.json()["data"]["course"]["lessons"]
    assert [lesson["title"] for lesson in lessons] == ["Zweite", "Lektion 1"]
    second = lessons[0]["id"]

    a = _block(client, cid, lid, _text("A"))
    b = _block(client, cid, lid, _text("B"))
    assert a["rev"] == 1

    # verschieben in andere Lektion, Revision des Blocks bleibt
    r = client.post(f"/api/v1/courses/{cid}/blocks/{b['id']}/move", json={"lessonId": second, "position": 0})
    assert r.status_code == 200, r.text
    doc = r.json()["data"]["course"]
    assert doc["lessons"][0]["blocks"][0]["id"] == b["id"]
    assert doc["lessons"][0]["blocks"][0]["rev"] == 1

    # ändern mit If-Match
    r = client.patch(f"/api/v1/courses/{cid}/blocks/{a['id']}", json={"data": _text("A2")},
                     headers={"If-Match": '"1"'})
    assert r.status_code == 200, r.text
    assert r.headers["ETag"] == '"2"'
    assert r.json()["data"]["block"]["rev"] == 2

    # kopieren und löschen
    r = client.post(f"/api/v1/courses/{cid}/blocks/{a['id']}/duplicate")
    assert r.status_code == 201
    copy_id = r.json()["data"]["block"]["id"]
    assert copy_id != a["id"]
    r = client.delete(f"/api/v1/courses/{cid}/blocks/{copy_id}", headers={"If-Match": '"1"'})
    assert r.status_code == 200

    # Lektion verschieben und löschen; letzte Lektion bleibt
    assert client.post(f"/api/v1/courses/{cid}/lessons/{second}/move", json={"position": 5}).status_code == 200
    assert client.delete(f"/api/v1/courses/{cid}/lessons/{second}").status_code == 200
    r = client.delete(f"/api/v1/courses/{cid}/lessons/{lid}")
    assert r.status_code == 409 and r.json()["error"]["code"] == "LAST_LESSON"

    # Kurs-Revision ist mit jeder Operation gewachsen
    r = client.get(f"/api/v1/courses/{cid}")
    assert r.json()["data"]["course"]["revision"] == 10
    assert r.headers["ETag"] == '"10"'


def test_same_block_conflict_returns_current(client, completed_setup, make_teacher):
    cid, lid = _course(client)
    other, other_id = make_teacher()
    client.put(f"/api/v1/courses/{cid}/members/{other_id}", json={"role": "editor"})
    block = _block(client, cid, lid)

    r1 = client.patch(f"/api/v1/courses/{cid}/blocks/{block['id']}", json={"data": _text("Ich")},
                      headers={"If-Match": '"1"'})
    r2 = other.patch(f"/api/v1/courses/{cid}/blocks/{block['id']}", json={"data": _text("Du")},
                     headers={"If-Match": '"1"'})
    assert r1.status_code == 200
    assert r2.status_code == 409
    err = r2.json()["error"]
    assert err["code"] == "BLOCK_CONFLICT"
    assert err["current"]["block"]["rev"] == 2
    assert err["current"]["block"]["data"] == _text("Ich")


def test_different_blocks_both_succeed(client, completed_setup, make_teacher):
    cid, lid = _course(client)
    other, other_id = make_teacher()
    client.put(f"/api/v1/courses/{cid}/members/{other_id}", json={"role": "editor"})
    a = _block(client, cid, lid, _text("A"))
    b = _block(client, cid, lid, _text("B"))
    r1 = client.patch(f"/api/v1/courses/{cid}/blocks/{a['id']}", json={"data": _text("A!")},
                      headers={"If-Match": '"1"'})
    r2 = other.patch(f"/api/v1/courses/{cid}/blocks/{b['id']}", json={"data": _text("B!")},
                     headers={"If-Match": '"1"'})
    assert (r1.status_code, r2.status_code) == (200, 200)
    blocks = client.get(f"/api/v1/courses/{cid}").json()["data"]["course"]["lessons"][0]["blocks"]
    assert [x["data"] for x in blocks] == [_text("A!"), _text("B!")]


def test_parallel_sessions_same_block_exactly_one_wins(client, completed_setup, make_teacher):
    """Nebenläufig: zwei Sitzungen, gleicher Block, gleiche Revision → genau eine gewinnt."""
    cid, lid = _course(client)
    other, other_id = make_teacher()
    client.put(f"/api/v1/courses/{cid}/members/{other_id}", json={"role": "editor"})
    block = _block(client, cid, lid)
    barrier = threading.Barrier(2)
    results: dict[str, int] = {}

    def run(name, c, word):
        barrier.wait()
        r = c.patch(f"/api/v1/courses/{cid}/blocks/{block['id']}", json={"data": _text(word)},
                    headers={"If-Match": '"1"'})
        results[name] = r.status_code

    threads = [threading.Thread(target=run, args=("a", client, "A")),
               threading.Thread(target=run, args=("b", other, "B"))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results.values()) == [200, 409]


def test_parallel_adds_lose_nothing(client, completed_setup, make_teacher):
    """Zeilensperre: gleichzeitige Operationen ohne If-Match gehen nicht verloren."""
    cid, lid = _course(client)
    other, other_id = make_teacher()
    client.put(f"/api/v1/courses/{cid}/members/{other_id}", json={"role": "editor"})
    barrier = threading.Barrier(2)

    def run(c, word):
        barrier.wait()
        for i in range(4):
            r = c.post(f"/api/v1/courses/{cid}/lessons/{lid}/blocks", json={"type": "text", "data": _text(f"{word}{i}")})
            assert r.status_code == 201, r.text

    threads = [threading.Thread(target=run, args=(client, "A")), threading.Thread(target=run, args=(other, "B"))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    course = client.get(f"/api/v1/courses/{cid}").json()["data"]["course"]
    assert len(course["lessons"][0]["blocks"]) == 8
    assert course["revision"] == 9


def test_course_patch_with_revision(client, completed_setup):
    cid, _ = _course(client)
    r = client.patch(f"/api/v1/courses/{cid}", json={"title": "Neu", "theme": {"primaryColor": "#198754", "font": "andika"}},
                     headers={"If-Match": '"1"'})
    assert r.status_code == 200, r.text
    assert r.json()["data"]["course"]["title"] == "Neu"
    r = client.patch(f"/api/v1/courses/{cid}", json={"title": "Alt"}, headers={"If-Match": '"1"'})
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "REVISION_CONFLICT"
    assert r.json()["error"]["current"]["revision"] == 2
    r = client.patch(f"/api/v1/courses/{cid}", json={"settings": {"navigation": "chaos"}})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "COURSE_INVALID"
    assert client.get("/api/v1/courses").json()["data"][0]["title"] == "Neu"


def test_invalid_blocks_rejected(client, completed_setup, db):
    cid, lid = _course(client)
    url = f"/api/v1/courses/{cid}/lessons/{lid}/blocks"
    r = client.post(url, json={"type": "image", "data": {"media": "sha256:" + "0" * 64, "decorative": False}})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "BLOCK_INVALID"
    r = client.post(url, json={"type": "video", "data": {}})
    assert r.json()["error"]["code"] == "BLOCK_TYPE_UNKNOWN"
    # Bild, das es nicht gibt
    r = client.post(url, json={"type": "image", "data": {"media": "sha256:" + "0" * 64, "decorative": True}})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "MEDIA_NOT_FOUND"
    # H5P ausgeschaltet → Typ fehlt
    from app.services import settings as s
    s.set_value(db, "h5p_enabled", False)
    db.commit()
    types = [t["type"] for t in client.get("/api/v1/block-types").json()["data"]]
    assert "h5p" not in types and "text" in types
    r = client.post(url, json={"type": "h5p", "data": {"contentId": "1", "library": "H5P.MultiChoice 1.16",
                                                        "title": "Q", "points": 1}})
    assert r.json()["error"]["code"] == "BLOCK_TYPE_UNKNOWN"


def test_block_types_listing(client, completed_setup):
    data = client.get("/api/v1/block-types").json()["data"]
    by_type = {t["type"]: t for t in data}
    assert by_type["choice"]["title"] == "Auswahlfrage"
    assert by_type["choice"]["tracking"] == "scored"
    assert "properties" in by_type["image"]["schema"]


def test_duplicate_and_delete_course(client, completed_setup):
    cid, lid = _course(client, "Original")
    block = _block(client, cid, lid)
    r = client.post(f"/api/v1/courses/{cid}/duplicate")
    assert r.status_code == 201
    copy_doc = r.json()["data"]["course"]
    assert copy_doc["title"] == "Kopie von Original"
    assert copy_doc["id"] != cid
    assert copy_doc["lessons"][0]["blocks"][0]["id"] != block["id"]
    assert client.delete(f"/api/v1/courses/{cid}").status_code == 204
    assert client.get(f"/api/v1/courses/{cid}").status_code == 404
    assert [c["title"] for c in client.get("/api/v1/courses").json()["data"]] == ["Kopie von Original"]


# --- 2.2 Kursrollen ---------------------------------------------------------

def test_roles_viewer_editor_owner(client, completed_setup, make_teacher):
    cid, lid = _course(client)
    block = _block(client, cid, lid)
    viewer, viewer_id = make_teacher(email="leser@example.com")
    stranger, _ = make_teacher(first="X", email="fremd@example.com")

    # Nicht-Mitglied: 404, nicht 403
    assert stranger.get(f"/api/v1/courses/{cid}").status_code == 404

    r = client.post(f"/api/v1/courses/{cid}/members", json={"email": "leser@example.com", "role": "viewer"})
    assert r.status_code == 201, r.text
    assert viewer.get(f"/api/v1/courses/{cid}").json()["data"]["role"] == "viewer"
    r = viewer.patch(f"/api/v1/courses/{cid}/blocks/{block['id']}", json={"data": _text("X")})
    assert r.status_code == 403 and r.json()["error"]["code"] == "COURSE_READ_ONLY"
    r = viewer.put(f"/api/v1/courses/{cid}/members/{viewer_id}", json={"role": "owner"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "COURSE_OWNER_REQUIRED"

    # Editor darf Inhalt, nicht Mitglieder
    client.put(f"/api/v1/courses/{cid}/members/{viewer_id}", json={"role": "editor"})
    assert viewer.patch(f"/api/v1/courses/{cid}/blocks/{block['id']}", json={"data": _text("X")}).status_code == 200
    assert viewer.delete(f"/api/v1/courses/{cid}").status_code == 403

    members = client.get(f"/api/v1/courses/{cid}/members").json()["data"]
    assert {m["role"] for m in members} == {"owner", "editor"}
    r = client.post(f"/api/v1/courses/{cid}/members", json={"email": "leser@example.com", "role": "viewer"})
    assert r.status_code == 409
    r = client.post(f"/api/v1/courses/{cid}/members", json={"email": "niemand@example.org", "role": "viewer"})
    assert r.status_code == 404

    # selbst austreten geht
    assert viewer.delete(f"/api/v1/courses/{cid}/members/{viewer_id}").status_code == 204
    assert viewer.get(f"/api/v1/courses/{cid}").status_code == 404


def test_last_owner_protected(client, completed_setup, make_teacher):
    cid, _ = _course(client)
    me = client.get("/api/v1/me").json()["data"]["id"]
    r = client.put(f"/api/v1/courses/{cid}/members/{me}", json={"role": "editor"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "LAST_OWNER"
    r = client.delete(f"/api/v1/courses/{cid}/members/{me}")
    assert r.status_code == 409 and r.json()["error"]["code"] == "LAST_OWNER"
    # mit zweitem owner geht es
    _, other_id = make_teacher()
    client.put(f"/api/v1/courses/{cid}/members/{other_id}", json={"role": "owner"})
    assert client.put(f"/api/v1/courses/{cid}/members/{me}", json={"role": "editor"}).status_code == 200


# --- 2.3 Medien -------------------------------------------------------------

def test_same_file_twice_is_one_entry(client, completed_setup, db):
    data = _png()
    r1 = _upload(client, data)
    r2 = _upload(client, data, name="anders.png")
    assert r1.status_code == r2.status_code == 201, r1.text
    assert r1.json()["data"]["ref"] == r2.json()["data"]["ref"]
    assert db.query(MediaAsset).count() == 1
    assert r1.json()["data"]["width"] == 8


def test_php_disguised_as_png_rejected(client, completed_setup):
    r = _upload(client, b"<?php system($_GET['c']); ?>", name="shell.png")
    assert r.status_code == 415
    assert r.json()["error"]["code"] == "MEDIA_TYPE"
    r = _upload(client, b"%PDF-1.4 nope", name="x.jpg", mime="image/jpeg")
    assert r.status_code == 415


def test_too_large(client, completed_setup, db):
    from app.services import settings as s
    s.set_value(db, "media_max_mb", 1)
    db.commit()
    r = _upload(client, b"\x89PNG" + b"0" * (1024 * 1024 + 10))
    assert r.status_code == 413
    assert r.json()["error"]["code"] == "MEDIA_TOO_LARGE"


def test_exif_removed_and_orientation_applied():
    exif = Image.Exif()
    exif[0x010F] = "Kamerahersteller"
    exif[0x0112] = 6  # 90° gedreht
    buf = io.BytesIO()
    Image.new("RGB", (20, 10), (10, 120, 200)).save(buf, "JPEG", exif=exif.tobytes())
    out = media.process(buf.getvalue())
    assert out.mime == "image/jpeg"
    assert b"Kamerahersteller" not in out.data
    with Image.open(io.BytesIO(out.data)) as img:
        assert dict(img.getexif()) == {}
        assert img.size == (10, 20)

    for fmt in ("PNG", "WEBP"):
        buf = io.BytesIO()
        e = Image.Exif()
        e[0x010F] = "Kamerahersteller"
        Image.new("RGB", (4, 4)).save(buf, fmt, exif=e.tobytes())
        out = media.process(buf.getvalue())
        assert b"Kamerahersteller" not in out.data, fmt


def test_processing_is_deterministic():
    buf = io.BytesIO()
    Image.new("RGB", (30, 30), (1, 2, 3)).save(buf, "JPEG", quality=80)
    assert media.process(buf.getvalue()).sha256 == media.process(buf.getvalue()).sha256


def test_svg_sanitized():
    dirty = b"""<?xml version="1.0"?>
<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="10" height="20"
     onload="alert(1)">
  <script>alert(2)</script>
  <style>@import url(https://evil.example/x.css);</style>
  <foreignObject><div xmlns="http://www.w3.org/1999/xhtml">x</div></foreignObject>
  <defs><linearGradient id="g"><stop offset="0" stop-color="#fff"/></linearGradient></defs>
  <rect width="10" height="10" fill="url(#g)" style="fill:url(https://evil.example/a)"/>
  <use xlink:href="https://evil.example/s.svg#a"/>
  <use xlink:href="#g"/>
  <a href="javascript:alert(3)"><circle r="2"/></a>
  <image href="https://evil.example/t.png"/>
</svg>"""
    out = media.process(dirty)
    assert out.mime == "image/svg+xml"
    text = out.data.decode()
    for bad in ("onload", "script", "alert", "@import", "foreignObject", "evil.example", "javascript", "<image"):
        assert bad not in text, bad
    assert 'fill="url(#g)"' in text
    assert 'href="#g"' in text
    assert (out.width, out.height) == (10, 20)


def test_svg_entities_rejected():
    bomb = b"""<?xml version="1.0"?><!DOCTYPE svg [<!ENTITY a "aaaa">]><svg xmlns="http://www.w3.org/2000/svg">&a;</svg>"""
    with pytest.raises(media.MediaRejected):
        media.process(bomb)
    with pytest.raises(svg_sanitize.SvgRejected):
        svg_sanitize.sanitize(b"<html><body/></html>")


def test_media_access_and_headers(client, completed_setup, make_teacher):
    svg = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 4 4"><rect width="4" height="4"/></svg>'
    ref = _upload(client, svg, name="a.svg", mime="image/svg+xml").json()["data"]["ref"]
    sha = ref.removeprefix("sha256:")
    r = client.get(f"/api/v1/media/{sha}")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("image/svg+xml")
    assert "sandbox" in r.headers["content-security-policy"]
    assert r.headers["x-content-type-options"] == "nosniff"

    other, other_id = make_teacher()
    assert other.get(f"/api/v1/media/{sha}").status_code == 404
    # fremdes Bild in eigenen Kurs einbauen geht nicht
    ocid, olid = _course(other)
    r = other.post(f"/api/v1/courses/{ocid}/lessons/{olid}/blocks",
                   json={"type": "image", "data": {"media": ref, "decorative": True}})
    assert r.json()["error"]["code"] == "MEDIA_NOT_FOUND"

    # über einen gemeinsamen Kurs schon
    cid, lid = _course(client)
    _block(client, cid, lid, {"media": ref, "decorative": False, "alt": "Ein schwarzes Quadrat"}, "image")
    client.put(f"/api/v1/courses/{cid}/members/{other_id}", json={"role": "viewer"})
    assert other.get(f"/api/v1/media/{sha}").status_code == 200


def test_orphan_media_cleanup(client, completed_setup, db):
    used = _upload(client, _png((1, 1, 1))).json()["data"]["ref"]
    unused = _upload(client, _png((2, 2, 2))).json()["data"]["ref"].removeprefix("sha256:")
    cid, lid = _course(client)
    block = _block(client, cid, lid, {"media": used, "decorative": True}, "image")
    client.delete(f"/api/v1/courses/{cid}/blocks/{block['id']}")  # Verweis weg …
    client.post(f"/api/v1/courses/{cid}/versions")  # … außer in keiner Version
    later = datetime.now(timezone.utc) + timedelta(days=8)
    assert cleanup_media(db, later) == 2
    db.commit()
    assert db.query(MediaAsset).count() == 0
    assert not media.path_for(unused).exists()


def test_media_kept_while_version_uses_it(client, completed_setup, db):
    ref = _upload(client, _png((3, 3, 3))).json()["data"]["ref"]
    cid, lid = _course(client)
    block = _block(client, cid, lid, {"media": ref, "decorative": True}, "image")
    client.post(f"/api/v1/courses/{cid}/versions", json={"note": "mit Bild"})
    client.delete(f"/api/v1/courses/{cid}/blocks/{block['id']}")
    assert cleanup_media(db, datetime.now(timezone.utc) + timedelta(days=8)) == 0
    db.commit()
    assert db.query(CourseMedia).count() == 1


# --- 2.6 Versionen ----------------------------------------------------------

def test_versions_save_list_view_restore(client, completed_setup, db):
    cid, lid = _course(client)
    block = _block(client, cid, lid, _text("Erst"))
    r = client.post(f"/api/v1/courses/{cid}/versions", json={"note": "Erster Stand"})
    assert r.status_code == 201, r.text
    assert r.json()["data"]["number"] == 1
    assert r.json()["data"]["createdBy"] == "Anna Admin"

    client.patch(f"/api/v1/courses/{cid}/blocks/{block['id']}", json={"data": _text("Dann")},
                 headers={"If-Match": '"1"'})
    r = client.post(f"/api/v1/courses/{cid}/versions/1/restore")
    assert r.status_code == 200, r.text
    doc = r.json()["data"]["course"]
    restored = doc["lessons"][0]["blocks"][0]
    assert restored["data"] == _text("Erst")
    assert restored["rev"] == 3  # weiter gezählt, nicht zurück auf 1

    versions = client.get(f"/api/v1/courses/{cid}/versions").json()["data"]
    assert [v["number"] for v in versions] == [2, 1]
    assert versions[0]["source"] == "restore"
    assert versions[0]["note"] == "Vor Wiederherstellung von Version 1"
    backup = client.get(f"/api/v1/courses/{cid}/versions/2").json()["data"]["snapshot"]
    assert backup["lessons"][0]["blocks"][0]["data"] == _text("Dann")
    assert client.get(f"/api/v1/courses/{cid}/versions/9").status_code == 404
    assert client.get("/api/v1/courses").json()["data"][0]["latestVersion"] == 2


# --- 2.7 Git-Spiegel --------------------------------------------------------

def _git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()


def test_git_mirror_commits_with_author(client, completed_setup, db, tmp_path):
    cid, _ = _course(client, "Bruchrechnen")
    client.post(f"/api/v1/courses/{cid}/versions", json={"note": "Erste Fassung"})
    db.query(CourseVersion).update({CourseVersion.git_commit: None})
    db.commit()
    repo = tmp_path / "mirror"
    assert git_mirror.sync_pending(db, repo) == 1
    version = db.query(CourseVersion).one()
    assert version.git_commit and len(version.git_commit) == 40
    assert _git(repo, "log", "-1", "--format=%an <%ae>|%cn|%s") == \
        "Anna Admin <admin@example.com>|Scormit|Bruchrechnen: Version 1"
    assert (repo / "courses" / cid / "course.json").read_text(encoding="utf-8").count("Bruchrechnen") == 1
    assert (repo / "courses" / cid / "VERSION").read_text(encoding="utf-8") == "1\nErste Fassung\n"
    assert git_mirror.sync_pending(db, repo) == 0


def test_git_failure_does_not_block_and_catches_up(client, completed_setup, db, tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    (tmp_path / "git-mirror").write_text("kein Verzeichnis")  # kaputtes Repo
    cid, _ = _course(client)
    r = client.post(f"/api/v1/courses/{cid}/versions")
    assert r.status_code == 201
    db.expire_all()
    assert db.query(CourseVersion).one().git_commit is None

    (tmp_path / "git-mirror").unlink()
    assert git_mirror.run_sync() == 1
    db.expire_all()
    assert db.query(CourseVersion).one().git_commit is not None


def test_git_mirror_switch_off(client, completed_setup, db, tmp_path):
    from app.services import settings as s
    s.set_value(db, "git_mirror_enabled", False)
    db.commit()
    cid, _ = _course(client)
    client.post(f"/api/v1/courses/{cid}/versions")
    db.query(CourseVersion).update({CourseVersion.git_commit: None})
    db.commit()
    assert git_mirror.sync_pending(db, tmp_path / "r") == 0


# --- 2.8 Prüfung ------------------------------------------------------------

def test_validate_reports_hints_with_block(client, completed_setup):
    cid, lid = _course(client)
    r = client.post(f"/api/v1/courses/{cid}/validate")
    data = r.json()["data"]
    assert data["valid"] is False
    codes = {p["code"] for p in data["problems"]}
    assert {"COURSE_EMPTY", "LESSON_EMPTY"} <= codes

    ref = _upload(client, _png()).json()["data"]["ref"]
    image = _block(client, cid, lid, {"media": ref, "decorative": False, "alt": "IMG_2041.jpg"}, "image")
    client.patch(f"/api/v1/courses/{cid}", json={
        "theme": {"primaryColor": "#ffff00", "font": "system"},
        "settings": {"navigation": "free", "completion": "passingScore", "passingScore": 50},
    })
    data = client.post(f"/api/v1/courses/{cid}/validate").json()["data"]
    by_code = {p["code"]: p for p in data["problems"]}
    assert by_code["IMAGE_ALT_FILENAME"]["blockId"] == image["id"]
    assert by_code["IMAGE_ALT_FILENAME"]["lessonId"] == lid
    assert by_code["CONTRAST_LOW"]["severity"] == "warning"
    assert "Kontrast" in by_code["CONTRAST_LOW"]["message"]
    assert by_code["PASSING_SCORE_WITHOUT_SCORED_BLOCKS"]["severity"] == "error"
    assert data["valid"] is False


def test_validate_clean_course(client, completed_setup):
    cid, lid = _course(client)
    _block(client, cid, lid)
    data = client.post(f"/api/v1/courses/{cid}/validate").json()["data"]
    assert data == {"valid": True, "problems": []}


def test_bearer_without_if_match_is_audited(client, completed_setup, db):
    from app.models import AuditLog
    cid, lid = _course(client)
    block = _block(client, cid, lid)
    r = client.post("/api/v1/api-tokens", json={"name": "Skript", "scopes": ["courses:read", "courses:write"]})
    assert r.status_code == 201, r.text
    token = r.json()["data"]["token"]
    from app.main import app
    from fastapi.testclient import TestClient
    with TestClient(app, base_url="http://scormit.test") as bearer:
        r = bearer.patch(f"/api/v1/courses/{cid}/blocks/{block['id']}", json={"data": _text("KI")},
                         headers={"Authorization": f"Bearer {token}"})
        assert r.status_code == 200, r.text
    assert db.query(AuditLog).filter(AuditLog.action == "block.changed_without_if_match").count() == 1


def test_unknown_course_is_404(client, completed_setup):
    assert client.get(f"/api/v1/courses/{uuid.uuid4()}").status_code == 404


# --- 2.4 Editor-Seite -------------------------------------------------------

def test_editor_pages(client, completed_setup, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app
    from app.services import editor_assets

    cid, _ = _course(client)
    # ohne Build: Hinweis statt Editor
    monkeypatch.setattr(editor_assets, "MANIFEST", tmp_path / "fehlt.json")
    page = client.get("/dashboard").text
    assert 'data-hs="editor-root"' in page and "nicht gebaut" in page

    manifest = tmp_path / "manifest.json"
    manifest.write_text('{"src/main.tsx": {"file": "assets/main-abc.js", "css": ["assets/main-abc.css"]}}')
    monkeypatch.setattr(editor_assets, "MANIFEST", manifest)
    page = client.get(f"/editor/kurs/{cid}").text
    assert '<script type="module" src="/static/editor/assets/main-abc.js">' in page
    assert 'href="/static/editor/assets/main-abc.css"' in page
    assert 'href="/admin/users"' in page  # Navigation wie auf den anderen Seiten

    r = client.get("/editor/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/dashboard"
    with TestClient(app, base_url="http://scormit.test") as anon:
        r = anon.get(f"/editor/kurs/{cid}", follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/"
