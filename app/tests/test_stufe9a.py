"""Stufe 9a: Video/Audio (Prüfen, Metadaten, Umwandeln), Untertitel, Formeln."""
from __future__ import annotations

import io
import json
import shutil
import subprocess
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.models import MediaAsset, MediaJob
from app.services import av, exporter, math_text, media
from app.services.cleanup import cleanup_media

from .test_stufe2 import _block, _course, _png, _upload
from .test_stufe3 import fake_player  # noqa: F401 — Fixture

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg fehlt")

CASES = Path(__file__).resolve().parents[2] / "editor" / "src" / "math" / "cases.json"


@pytest.fixture(autouse=True)
def _data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))


def _ff(tmp_path: Path, name: str, *args: str) -> bytes:
    out = tmp_path / name
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args, str(out)], check=True, timeout=60)
    return out.read_bytes()


def _video(tmp_path, codec="libx264", name="clip.mp4", seconds=2, extra=()) -> bytes:
    return _ff(tmp_path, name, "-f", "lavfi", "-i", f"testsrc=duration={seconds}:size=320x240:rate=10",
               "-f", "lavfi", "-i", f"sine=duration={seconds}", "-c:v", codec, "-c:a", "aac", "-shortest",
               "-metadata", "location=+52.5200+013.4050/", "-metadata", "title=Geheim", *extra)


def _audio(tmp_path, name="ton.mp3") -> bytes:
    return _ff(tmp_path, name, "-f", "lavfi", "-i", "sine=duration=2", "-c:a", "libmp3lame",
               "-metadata", "artist=Lehrkraft")


def _probe_tags(path: Path) -> dict:
    res = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", str(path)],
                         capture_output=True, check=True)
    return json.loads(res.stdout)["format"].get("tags", {})


VTT = b"WEBVTT\n\nNOTE geheim\n\n1\n00:00.000 --> 00:01.500\n<b>Hallo</b> <script>x</script><c.gelb>Welt</c>\n\n00:01.500 --> 00:02.000 line:0\nZweite\n"


# --- Inline-Formeln: gleiche Regeln wie im Editor ---------------------------------

def test_inline_math_cases_match_editor():
    for case in json.loads(CASES.read_text(encoding="utf-8")):
        assert [list(t) for t in math_text.split(case["in"])] == case["out"], case["in"]


def test_math_block_and_forbidden_commands(client, completed_setup):
    cid, lid = _course(client)
    ok = _block(client, cid, lid, {"latex": r"\frac{a}{b}", "alt": "a durch b"}, "math")
    assert ok["type"] == "math"
    r = client.post(f"/api/v1/courses/{cid}/lessons/{lid}/blocks",
                    json={"type": "math", "data": {"latex": r"\href{javascript:alert(1)}{x}"}})
    assert r.status_code == 422 and "\\href" in r.json()["error"]["message"]
    # auch in $…$ im Text
    text = {"doc": {"type": "doc", "content": [{"type": "paragraph", "content": [
        {"type": "text", "text": r"Siehe $\url{https://x.example}$"}]}]}}
    r = client.post(f"/api/v1/courses/{cid}/lessons/{lid}/blocks", json={"type": "text", "data": text})
    assert r.status_code == 422
    assert r.json()["error"]["field"].endswith("/text")
    # Dollar ohne Formel bleibt erlaubt
    plain = {"doc": {"type": "doc", "content": [{"type": "paragraph", "content": [
        {"type": "text", "text": r"5 $ und $10 \href"}]}]}}
    _block(client, cid, lid, plain)


def test_course_uses_math():
    course = {"lessons": [{"blocks": [{"type": "text", "data": {"t": "nur 5 $"}}]}]}
    assert not math_text.course_uses_math(course)
    course["lessons"][0]["blocks"].append({"type": "choice", "data": {"question": "Was ist $x^2$?"}})
    assert math_text.course_uses_math(course)


# --- Video und Audio ---------------------------------------------------------------

def test_video_upload_strips_metadata_and_is_deterministic(client, completed_setup, db, tmp_path):
    raw = _video(tmp_path)
    r = _upload(client, raw, "clip.mp4", "video/mp4")
    assert r.status_code == 201, r.text
    data = r.json()["data"]
    assert data["mime"] == "video/mp4" and data["kind"] == "video" and data["playable"]
    assert 1500 <= data["durationMs"] <= 2500
    assert "job" not in data
    sha = data["ref"].removeprefix("sha256:")
    stored = media.path_for(sha)
    tags = _probe_tags(stored)
    assert "location" not in tags and "title" not in tags
    # gleiche Datei → gleicher Eintrag
    again = _upload(client, raw, "nochmal.mp4", "video/mp4").json()["data"]
    assert again["ref"] == data["ref"]
    # abrufbar mit Range (Safari)
    r = client.get(f"/api/v1/media/{sha}", headers={"Range": "bytes=0-99"})
    assert r.status_code == 206 and len(r.content) == 100
    assert r.headers["content-type"] == "video/mp4"


def test_audio_upload_mp3(client, completed_setup, tmp_path):
    r = _upload(client, _audio(tmp_path), "ton.mp3", "audio/mpeg")
    assert r.status_code == 201, r.text
    data = r.json()["data"]
    assert data["mime"] == "audio/mpeg" and data["kind"] == "audio"
    assert "artist" not in _probe_tags(media.path_for(data["ref"].removeprefix("sha256:")))


def test_disguised_and_broken_files_rejected(client, completed_setup, tmp_path):
    # Text mit .mp4-Endung
    r = _upload(client, b"<html><script>alert(1)</script></html>", "x.mp4", "video/mp4")
    assert r.status_code == 415
    # abgeschnittenes Video
    raw = _video(tmp_path)
    r = _upload(client, raw[:300], "kaputt.mp4", "video/mp4")
    assert r.status_code == 415
    # ffconcat-Wiedergabeliste (würde andere Dateien lesen)
    r = _upload(client, b"ffconcat version 1.0\nfile /etc/passwd\n", "liste.mp4", "video/mp4")
    assert r.status_code == 415
    # HLS mit Netzadresse
    r = _upload(client, b"#EXTM3U\n#EXTINF:1,\nhttp://169.254.169.254/x.ts\n", "a.m3u8", "video/mp4")
    assert r.status_code == 415


def test_not_playable_needs_convert(client, completed_setup, tmp_path):
    raw = _video(tmp_path, codec="mpeg4", name="alt.mp4")
    r = _upload(client, raw, "alt.mp4", "video/mp4")
    assert r.status_code == 415 and r.json()["error"]["code"] == "MEDIA_NOT_PLAYABLE"
    r = client.post("/api/v1/media", files={"file": ("alt.mp4", raw, "video/mp4")}, data={"convert": "true"})
    assert r.status_code == 201, r.text
    assert r.json()["data"]["job"]["status"] == "queued"


def test_av_size_limit(client, completed_setup, tmp_path, db):
    from app.services import settings as settings_service
    settings_service.set_value(db, "media_av_max_mb", 1)
    db.commit()
    raw = _video(tmp_path, seconds=1) + b"\0" * (1024 * 1024)
    r = _upload(client, raw, "gross.mp4", "video/mp4")
    assert r.status_code == 413


def test_convert_job_replaces_and_export_uses_new_file(client, completed_setup, db, tmp_path, fake_player):  # noqa: F811
    # großes, schlecht komprimiertes Video (mjpeg in MOV), das Umwandeln deutlich verkleinert
    raw = _ff(tmp_path, "gross.mov", "-f", "lavfi", "-i", "testsrc=duration=2:size=640x480:rate=25",
              "-c:v", "mjpeg", "-q:v", "2")
    r = client.post("/api/v1/media", files={"file": ("gross.mov", raw, "video/quicktime")}, data={"convert": "true"})
    assert r.status_code == 201, r.text
    data = r.json()["data"]
    ref, job_id = data["ref"], data["job"]["id"]
    sha = ref.removeprefix("sha256:")

    cid, lid = _course(client)
    _block(client, cid, lid, {"kind": "video", "media": ref, "title": "Testbild"}, "media")

    assert av.process_next(db) is True
    job = client.get(f"/api/v1/media/jobs/{job_id}").json()["data"]
    assert job["status"] == "done", job
    assert job["progress"] == 100
    new_sha = job["result"]["ref"].removeprefix("sha256:")
    assert new_sha != sha and job["result"]["mime"] == "video/mp4"
    assert job["result"]["bytes"] < len(raw)
    db.expire_all()
    assert db.get(MediaAsset, sha).replaced_by == new_sha
    assert not media.path_for(sha).exists()  # Original weg

    # Der Kurs behält den alten Verweis; ausgeliefert wird die neue Datei.
    r = client.get(f"/api/v1/media/{sha}")
    assert r.status_code == 200 and r.headers["content-type"] == "video/mp4"
    assert r.content == media.path_for(new_sha).read_bytes()

    # Export enthält die neue Datei unter dem alten Namen.
    from app.services import package_content  # noqa: F401
    snapshot = client.get(f"/api/v1/courses/{cid}").json()["data"]["course"]
    files = exporter.package_files(db, snapshot, "scorm2004", 1)
    assert files[f"media/{sha}.mp4"] == media.path_for(new_sha).read_bytes()

    # Aufräumen löscht die neue Datei nicht, solange der Kurs das Original nutzt.
    later = datetime.now(timezone.utc) + timedelta(days=60)
    cleanup_media(db, later)
    db.commit()
    assert db.get(MediaAsset, new_sha) is not None


def test_convert_job_other_user_cannot_read(client, completed_setup, tmp_path, make_teacher):
    raw = _video(tmp_path, codec="mpeg4", name="alt.mp4")
    job_id = client.post("/api/v1/media", files={"file": ("alt.mp4", raw, "video/mp4")},
                         data={"convert": "true"}).json()["data"]["job"]["id"]
    other, _ = make_teacher(email="bert@example.com")
    assert other.get(f"/api/v1/media/jobs/{job_id}").status_code == 404
    assert client.get(f"/api/v1/media/jobs/{job_id}").status_code == 200


def test_convert_disabled(client, completed_setup, db, tmp_path):
    from app.services import settings as settings_service
    settings_service.set_value(db, "media_convert_enabled", False)
    db.commit()
    assert client.get("/api/v1/media/limits").json()["data"]["convert"] is False
    r = client.post("/api/v1/media", files={"file": ("c.mp4", _video(tmp_path), "video/mp4")}, data={"convert": "true"})
    assert r.status_code == 422


def test_stale_running_job_fails(db, client, completed_setup, tmp_path):
    data = _upload(client, _video(tmp_path), "c.mp4", "video/mp4").json()["data"]
    job = MediaJob(source_sha=data["ref"].removeprefix("sha256:"), status="running",
                   started_at=datetime.now(timezone.utc) - timedelta(hours=2))
    db.add(job)
    db.commit()
    assert av.process_next(db) is False
    db.refresh(job)
    assert job.status == "failed"


# --- Untertitel ------------------------------------------------------------------

def test_vtt_sanitized():
    out = av.sanitize_vtt(VTT).decode()
    assert "NOTE" not in out and "<script>" not in out and "<c." not in out
    assert "<b>Hallo</b>" in out and "Welt" in out
    assert "00:01.500 --> 00:02.000 line:0" in out
    with pytest.raises(av.AVRejected):
        av.sanitize_vtt(b"WEBVTT\n\nkein Eintrag\n")
    with pytest.raises(av.AVRejected):
        av.sanitize_vtt(b"\xff\xfeW\x00E\x00")


def test_media_block_kinds_checked(client, completed_setup, tmp_path):
    cid, lid = _course(client)
    video = _upload(client, _video(tmp_path), "c.mp4", "video/mp4").json()["data"]["ref"]
    vtt = _upload(client, VTT, "de.vtt", "text/vtt").json()["data"]
    assert vtt["mime"] == "text/vtt"
    image = _upload(client, _png()).json()["data"]["ref"]
    block = {"kind": "video", "media": video, "title": "Film", "poster": image,
             "tracks": [{"media": vtt["ref"], "lang": "de", "label": "Deutsch"}], "transcript": "Text"}
    _block(client, cid, lid, block, "media")
    # Bild als Video
    r = client.post(f"/api/v1/courses/{cid}/lessons/{lid}/blocks",
                    json={"type": "media", "data": {**block, "media": image}})
    assert r.status_code == 422 and r.json()["error"]["code"] == "MEDIA_WRONG_KIND"
    # Video als Untertitel
    bad = {**block, "tracks": [{"media": video, "lang": "de", "label": "Deutsch"}]}
    r = client.post(f"/api/v1/courses/{cid}/lessons/{lid}/blocks", json={"type": "media", "data": bad})
    assert r.status_code == 422 and r.json()["error"]["field"] == "data/tracks/0/media"
    # Video als Bild im Bildblock
    r = client.post(f"/api/v1/courses/{cid}/lessons/{lid}/blocks",
                    json={"type": "image", "data": {"media": video, "decorative": True}})
    assert r.status_code == 422


def test_export_with_media_and_math(client, completed_setup, db, tmp_path, fake_player):  # noqa: F811
    (fake_player / "katex" / "fonts").mkdir(parents=True)
    (fake_player / "katex" / "katex.js").write_text("/* katex */")
    (fake_player / "katex" / "katex.css").write_text(
        "@font-face{font-family:KaTeX_Main;src:url(fonts/KaTeX_Main-Regular.woff2) format(\"woff2\")}")
    (fake_player / "katex" / "fonts" / "KaTeX_Main-Regular.woff2").write_bytes(b"wOF2katex")

    cid, lid = _course(client)
    audio = _upload(client, _audio(tmp_path), "t.mp3", "audio/mpeg").json()["data"]["ref"]
    vtt = _upload(client, VTT, "de.vtt", "text/vtt").json()["data"]["ref"]
    _block(client, cid, lid, {"kind": "audio", "media": audio, "title": "Ton",
                              "tracks": [{"media": vtt, "lang": "de", "label": "Deutsch"}]}, "media")
    snapshot = client.get(f"/api/v1/courses/{cid}").json()["data"]["course"]
    files = exporter.package_files(db, snapshot, "scorm12", 1)
    sha_a, sha_v = audio.removeprefix("sha256:"), vtt.removeprefix("sha256:")
    assert f"media/{sha_a}.mp3" in files and f"media/{sha_v}.vtt" in files
    assert "katex/katex.js" not in files  # ohne Formel kein KaTeX

    _block(client, cid, lid, {"latex": "x^2"}, "math")
    snapshot = client.get(f"/api/v1/courses/{cid}").json()["data"]["course"]
    files = exporter.package_files(db, snapshot, "scorm2004", 2)
    assert files["katex/fonts/KaTeX_Main-Regular.woff2"] == b"wOF2katex"
    index = files["index.html"].decode()
    assert 'href="katex/katex.css"' in index and 'src="katex/katex.js"' in index
    assert index.index("katex/katex.js") < index.index("player.js")
    assert "katex/katex.js" in files["imsmanifest.xml"].decode()

    offline = exporter.package_files(db, snapshot, "html", 2)
    css = offline["katex/katex.css"].decode()
    assert "data:font/woff2;base64," in css and "katex/fonts/KaTeX_Main-Regular.woff2" not in offline
    # ZIP lässt sich bauen und ist deterministisch
    assert exporter.zip_bytes(files) == exporter.zip_bytes(exporter.package_files(db, snapshot, "scorm2004", 2))
    with zipfile.ZipFile(io.BytesIO(exporter.zip_bytes(files))) as zf:
        assert zf.testzip() is None


def test_preview_serves_video_with_range_and_katex(client, completed_setup, tmp_path, fake_player):  # noqa: F811
    (fake_player / "katex").mkdir()
    (fake_player / "katex" / "katex.js").write_text("/* katex */")
    (fake_player / "katex" / "katex.css").write_text("/* css */")
    cid, lid = _course(client)
    video = _upload(client, _video(tmp_path), "c.mp4", "video/mp4").json()["data"]["ref"]
    _block(client, cid, lid, {"kind": "video", "media": video, "title": "Film"}, "media")
    _block(client, cid, lid, {"latex": "x"}, "math")
    url = client.post(f"/api/v1/courses/{cid}/preview", json={}).json()["data"]["url"]
    index = client.get(url).text
    assert "katex/katex.js" in index
    assert client.get(url + "katex/katex.js").status_code == 200
    sha = video.removeprefix("sha256:")
    r = client.get(url + f"media/{sha}.mp4", headers={"Range": "bytes=10-19"})
    assert r.status_code == 206 and len(r.content) == 10
    assert "sandbox" in r.headers["content-security-policy"]


def test_course_check_warns_video_without_captions(client, completed_setup, tmp_path):
    cid, lid = _course(client)
    video = _upload(client, _video(tmp_path), "c.mp4", "video/mp4").json()["data"]["ref"]
    _block(client, cid, lid, {"kind": "video", "media": video, "title": "Film"}, "media")
    r = client.post(f"/api/v1/courses/{cid}/validate")
    codes = [p["code"] for p in r.json()["data"]["problems"]]
    assert "MEDIA_NO_CAPTIONS" in codes
