"""Video, Audio und Untertitel (Stufe 9a).

- **Prüfen am Inhalt:** ``ffprobe`` liest Container und Codecs aus einer Kopie,
  nur über das ``file``-Protokoll (keine Wiedergabelisten, kein Netz), mit
  Zeitlimit. Erlaubt sind Container MP4/MOV/WebM/Matroska/MP3/OGG.
- **Original behalten:** Die Datei wird ohne Neukodieren neu verpackt
  (``-c copy``): Metadaten (Ort, Gerät, Kapitel) und Nebenspuren fallen weg,
  MP4 bekommt ``faststart``. Nur Codecs, die alle Browser abspielen
  (H.264/VP8/VP9/AV1, AAC/MP3/Opus/Vorbis); sonst nur „Umwandeln“.
- **Umwandeln:** Auftrag in ``media_jobs``; ein Hintergrundjob kodiert nach
  MP4 (H.264, lange Kante höchstens 1280 px, AAC 128 kbit/s) bzw. M4A, mit
  ``nice``, 2 Threads, 30 Minuten Zeitlimit, ein Auftrag gleichzeitig. Das
  Original bekommt ``replaced_by``; Kurse behalten ihren Verweis.
- **WebVTT:** nur Zeitstempel und Text; ``NOTE``/``STYLE``/``REGION`` und alle
  Tags außer ``b``, ``i``, ``u`` fallen weg.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..models import MediaAsset, MediaJob

log = logging.getLogger(__name__)

PROBE_TIMEOUT = 60
REMUX_TIMEOUT = 300
CONVERT_TIMEOUT = 30 * 60
STALE_AFTER = timedelta(hours=1)
VTT_MAX = 2 * 1024 * 1024
VTT_MIME = "text/vtt"

PLAYABLE_VIDEO = {"h264", "vp8", "vp9", "av1"}
PLAYABLE_AUDIO = {"aac", "mp3", "opus", "vorbis"}
# Bitraten für die Schätzung nach dem Umwandeln (Bit/s).
EST_VIDEO_BPS = 1_600_000 + 128_000
EST_AUDIO_BPS = 128_000


class AVRejected(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


@dataclass
class Probe:
    kind: str  # video / audio
    family: str  # mp4 / webm / mp3 / ogg
    vcodec: str | None
    acodec: str | None
    duration_ms: int | None
    width: int | None
    height: int | None

    @property
    def playable(self) -> bool:
        if self.kind == "video":
            ok_v = self.vcodec in PLAYABLE_VIDEO
            ok_a = self.acodec is None or self.acodec in PLAYABLE_AUDIO
            if self.family == "webm":
                return ok_v and self.vcodec != "h264" and (self.acodec in (None, "opus", "vorbis"))
            return ok_v and ok_a and self.vcodec != "vp8"
        if self.family == "mp3":
            return self.acodec == "mp3"
        if self.family == "ogg":
            return self.acodec in ("opus", "vorbis")
        return self.acodec in ("aac", "mp3")

    def estimate(self) -> int | None:
        if not self.duration_ms:
            return None
        bps = EST_VIDEO_BPS if self.kind == "video" else EST_AUDIO_BPS
        return int(self.duration_ms / 1000 * bps / 8)


def available() -> bool:
    return bool(shutil.which("ffprobe") and shutil.which("ffmpeg"))


def _run(cmd: list[str], timeout: int) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(cmd, capture_output=True, timeout=timeout, check=False, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired as exc:
        raise AVRejected(415, "MEDIA_TYPE", "Die Datei ließ sich nicht rechtzeitig prüfen.") from exc
    except FileNotFoundError as exc:  # pragma: no cover - ffmpeg fehlt im Image
        raise AVRejected(503, "MEDIA_AV_UNAVAILABLE", "Video und Audio sind auf diesem Server nicht eingerichtet.") from exc


def _family(format_name: str) -> str | None:
    names = set(format_name.split(","))
    if names & {"mov", "mp4", "m4a", "3gp", "3g2"}:
        return "mp4"
    if names & {"matroska", "webm"}:
        return "webm"
    if names == {"mp3"}:
        return "mp3"
    if names == {"ogg"}:
        return "ogg"
    return None


NOT_AV = "Erlaubt sind Bilder, Videos (MP4, WebM, MOV) und Audio (MP3, M4A, OGG)."


def probe(path: Path) -> Probe:
    res = _run(["ffprobe", "-v", "error", "-protocol_whitelist", "file", "-print_format", "json",
                "-show_format", "-show_streams", "-i", str(path)], PROBE_TIMEOUT)
    if res.returncode != 0:
        raise AVRejected(415, "MEDIA_TYPE", NOT_AV)
    try:
        info = json.loads(res.stdout or b"{}")
    except ValueError as exc:
        raise AVRejected(415, "MEDIA_TYPE", NOT_AV) from exc
    family = _family(str(info.get("format", {}).get("format_name", "")))
    streams = info.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"
                  and not (s.get("disposition") or {}).get("attached_pic")), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if family is None or (video is None and audio is None):
        raise AVRejected(415, "MEDIA_TYPE", NOT_AV)
    if not info.get("format", {}).get("duration"):
        # Einzelbilder wie HEIC/AVIF haben keine Dauer.
        raise AVRejected(415, "MEDIA_TYPE", "Erlaubt sind PNG, JPEG, WebP, GIF, SVG, Videos und Audio. "
                         "Fotos im HEIC-Format bitte vorher als JPEG speichern.")
    try:
        duration = float(info.get("format", {}).get("duration") or 0)
    except ValueError:
        duration = 0
    return Probe(
        kind="video" if video else "audio",
        family=family,
        vcodec=video.get("codec_name") if video else None,
        acodec=audio.get("codec_name") if audio else None,
        duration_ms=int(duration * 1000) if duration > 0 else None,
        width=int(video["width"]) if video and video.get("width") else None,
        height=int(video["height"]) if video and video.get("height") else None,
    )


OUT_FORMAT = {  # (Familie, Art) → (ffmpeg-Format, MIME)
    ("mp4", "video"): ("mp4", "video/mp4"),
    ("webm", "video"): ("webm", "video/webm"),
    ("mp4", "audio"): ("mp4", "audio/mp4"),
    ("mp3", "audio"): ("mp3", "audio/mpeg"),
    ("ogg", "audio"): ("ogg", "audio/ogg"),
    ("webm", "audio"): ("webm", "audio/webm"),
}
BITEXACT = ["-fflags", "+bitexact", "-flags:v", "+bitexact", "-flags:a", "+bitexact"]


def _maps(p: Probe) -> list[str]:
    if p.kind == "video":
        return ["-map", "0:V:0", "-map", "0:a:0?"]
    return ["-map", "0:a:0", "-vn"]


def remux(src: Path, p: Probe, dest: Path) -> str:
    """Ohne Neukodieren neu verpacken, Metadaten weg. Gibt den MIME-Typ zurück."""
    fmt, mime = OUT_FORMAT[(p.family, p.kind)]
    if p.family == "webm" and p.kind == "video" and p.vcodec == "h264":  # pragma: no cover - playable schließt das aus
        fmt, mime = "mp4", "video/mp4"
    extra = ["-movflags", "+faststart"] if fmt == "mp4" else []
    if fmt == "mp3":
        extra = ["-id3v2_version", "0", "-write_id3v1", "0"]
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "file", "-i", str(src), *_maps(p),
           "-c", "copy", "-map_metadata", "-1", "-map_chapters", "-1", "-sn", "-dn", *BITEXACT, *extra,
           "-f", fmt, "-y", str(dest)]
    res = _run(cmd, REMUX_TIMEOUT)
    if res.returncode != 0 or not dest.is_file() or dest.stat().st_size == 0:
        raise AVRejected(415, "MEDIA_TYPE", "Die Datei ließ sich nicht verarbeiten. Versuche „Umwandeln“.")
    return mime


def convert_cmd(src: Path, p: Probe, dest: Path) -> tuple[list[str], str]:
    common = ["ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "file", "-i", str(src), *_maps(p),
              "-map_metadata", "-1", "-map_chapters", "-1", "-sn", "-dn", "-threads", "2",
              "-progress", "pipe:1", "-nostats"]
    audio = ["-c:a", "aac", "-b:a", "128k", "-ac", "2"]
    if p.kind == "video":
        scale = "scale=w='if(gt(iw,ih),min(1280,iw),-2)':h='if(gt(iw,ih),-2,min(1280,ih))'"
        return [*common, "-c:v", "libx264", "-preset", "veryfast", "-crf", "26", "-pix_fmt", "yuv420p",
                "-vf", scale, *audio, *BITEXACT, "-movflags", "+faststart", "-f", "mp4", "-y", str(dest)], "video/mp4"
    return [*common, *audio, *BITEXACT, "-movflags", "+faststart", "-f", "mp4", "-y", str(dest)], "audio/mp4"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


# --- WebVTT -------------------------------------------------------------------

_TIMING = re.compile(
    r"^((?:\d{2,}:)?[0-5]\d:[0-5]\d\.\d{3})\s+-->\s+((?:\d{2,}:)?[0-5]\d:[0-5]\d\.\d{3})((?:\s+[a-z]+:[\w.%-]+)*)\s*$"
)
_TAG = re.compile(r"<[^>]*>")
_KEEP = re.compile(r"^</?(b|i|u)>$")


def looks_like_vtt(head: bytes) -> bool:
    return head.removeprefix(b"\xef\xbb\xbf").startswith(b"WEBVTT")


def sanitize_vtt(raw: bytes) -> bytes:
    if len(raw) > VTT_MAX:
        raise AVRejected(413, "MEDIA_TOO_LARGE", "Untertiteldateien dürfen höchstens 2 MB groß sein.")
    try:
        text = raw.removeprefix(b"\xef\xbb\xbf").decode("utf-8")
    except UnicodeDecodeError as exc:
        raise AVRejected(415, "MEDIA_TYPE", "Die Untertiteldatei muss UTF-8 sein.") from exc
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    blocks = re.split(r"\n{2,}", text.strip("\n"))
    if not blocks or not re.match(r"^WEBVTT([ \t].*)?$", blocks[0].split("\n", 1)[0]):
        raise AVRejected(415, "MEDIA_TYPE", "Das ist keine WebVTT-Untertiteldatei.")
    out = ["WEBVTT"]
    cues = 0
    for block in blocks[1:]:
        lines = block.split("\n")
        if lines[0].startswith(("NOTE", "STYLE", "REGION")):
            continue
        if "-->" not in lines[0] and len(lines) > 1 and "-->" in lines[1]:
            ident = lines[0].replace("-->", "")[:100]
            lines = lines[1:]
        else:
            ident = None
        m = _TIMING.match(lines[0].strip())
        if not m:
            continue
        body = []
        for line in lines[1:]:
            clean = _TAG.sub(lambda t: t.group(0) if _KEEP.match(t.group(0)) else "", line)
            clean = clean.replace("-->", "→").strip()
            if clean:
                body.append(clean[:500])
        if not body:
            continue
        cues += 1
        if cues > 5000:
            raise AVRejected(413, "MEDIA_TOO_LARGE", "Die Untertiteldatei hat zu viele Einträge.")
        cue = ([ident] if ident and ident.strip() else []) + [f"{m.group(1)} --> {m.group(2)}{m.group(3)}"] + body
        out.append("\n".join(cue))
    if cues == 0:
        raise AVRejected(415, "MEDIA_TYPE", "Die Untertiteldatei enthält keine Einträge.")
    return ("\n\n".join(out) + "\n").encode("utf-8")


# --- Umwandeln im Hintergrund ---------------------------------------------------

def _now() -> datetime:
    return datetime.now(timezone.utc)


def _work_dir() -> Path:
    from . import media
    path = media.media_dir() / "work"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _claim(db: Session) -> MediaJob | None:
    db.execute(
        update(MediaJob)
        .where(MediaJob.status == "running", MediaJob.started_at < _now() - STALE_AFTER)
        .values(status="failed", error="Das Umwandeln wurde unterbrochen.", finished_at=_now())
    )
    job = db.execute(
        select(MediaJob).where(MediaJob.status == "queued").order_by(MediaJob.created_at)
        .limit(1).with_for_update(skip_locked=True)
    ).scalar_one_or_none()
    if job is None:
        db.commit()
        return None
    job.status, job.started_at, job.progress = "running", _now(), 0
    db.commit()
    return job


def _fail(db: Session, job_id, message: str) -> None:
    job = db.get(MediaJob, job_id)
    if job:
        job.status, job.error, job.finished_at = "failed", message[:1000], _now()
        db.commit()


def process_next(db: Session) -> bool:
    """Einen Auftrag abarbeiten. ``True``, wenn es einen gab."""
    from . import media

    job = _claim(db)
    if job is None:
        return False
    job_id = job.id
    source = db.get(MediaAsset, job.source_sha)
    src_path = media.path_for(job.source_sha)
    if source is None or not src_path.is_file():
        _fail(db, job_id, "Die Originaldatei fehlt.")
        return True
    try:
        p = probe(src_path)
    except AVRejected as exc:
        _fail(db, job_id, exc.message)
        return True
    tmp = Path(tempfile.mkstemp(dir=_work_dir(), suffix=".part")[1])
    cmd, mime = convert_cmd(src_path, p, tmp)
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
                                text=True, preexec_fn=(lambda: os.nice(10)) if hasattr(os, "nice") else None)
        started = _now()
        last = -1
        assert proc.stdout is not None
        for line in proc.stdout:
            if (_now() - started).total_seconds() > CONVERT_TIMEOUT:
                proc.kill()
                break
            if line.startswith("out_time_us=") and p.duration_ms:
                try:
                    pct = min(99, int(int(line.split("=", 1)[1]) / 1000 / p.duration_ms * 100))
                except ValueError:
                    continue
                if pct >= last + 5:
                    last = pct
                    db.execute(update(MediaJob).where(MediaJob.id == job_id).values(progress=pct))
                    db.commit()
        proc.wait(timeout=60)
        if proc.returncode != 0 or tmp.stat().st_size == 0:
            err = (proc.stderr.read() if proc.stderr else "")[-300:]
            log.warning("Umwandeln %s fehlgeschlagen: %s", job_id, err)
            _fail(db, job_id, "Das Umwandeln hat nicht geklappt. Die Originaldatei bleibt.")
            return True
        size = tmp.stat().st_size
        source = db.get(MediaAsset, job.source_sha)
        job = db.get(MediaJob, job_id)
        if size >= source.bytes:
            # Original ist schon klein: behalten.
            job.status, job.progress, job.result_sha, job.finished_at = "done", 100, source.sha256, _now()
            db.commit()
            return True
        sha = sha256_file(tmp)
        target = media.path_for(sha)
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(tmp, target)
        out = probe(target)
        asset = db.get(MediaAsset, sha)
        if asset is None:
            asset = MediaAsset(sha256=sha, mime=mime, bytes=size, width=out.width, height=out.height,
                               duration_ms=out.duration_ms, uploaded_by=source.uploaded_by)
            db.add(asset)
            db.flush()
        source.replaced_by = sha
        job.status, job.progress, job.result_sha, job.finished_at = "done", 100, sha, _now()
        db.commit()
        src_path.unlink(missing_ok=True)
        return True
    except Exception as exc:  # pragma: no cover - unerwartet
        log.exception("Umwandeln %s: %s", job_id, exc)
        db.rollback()
        _fail(db, job_id, "Das Umwandeln hat nicht geklappt. Die Originaldatei bleibt.")
        return True
    finally:
        tmp.unlink(missing_ok=True)


def run_jobs() -> int:
    """Scheduler-Job: Aufträge abarbeiten, bis keiner mehr wartet."""
    from ..db import SessionLocal

    done = 0
    with SessionLocal() as db:
        while process_next(db):
            done += 1
    return done
