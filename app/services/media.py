"""Medien: prüfen, bereinigen, nach Hash ablegen, Verweise verwalten (Stufe 2.3).

- Typ per Inhalt, nicht per Endung: Pillow erkennt PNG, JPEG, WebP, GIF;
  SVG wird per Allowlist bereinigt (``svg_sanitize``). Alles andere → 415.
- Metadaten weg: JPEG, PNG und WebP werden neu geschrieben, ohne EXIF/XMP/Text.
  Die Ausrichtung aus EXIF wird vorher auf die Pixel angewendet. Das Farbprofil
  (ICC) bleibt. GIF bleibt unverändert (trägt kein EXIF).
- Ablage: ``<DATA_DIR>/media/<ab>/<sha256>``, Hash über die **bereinigten**
  Bytes. Die Verarbeitung ist deterministisch: gleiche Datei → gleicher Hash →
  ein Eintrag.
- ``course_media`` hält fest, welcher Kurs welches Medium nutzt; damit prüft
  ``GET /media/{sha}`` den Zugriff und das Aufräumen, was noch gebraucht wird.
"""
from __future__ import annotations

import hashlib
import io
import os
import re
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import exists, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from ..models import CourseMedia, CourseMember, CourseVersion, MediaAsset
from . import svg_sanitize

MAX_PIXELS = 40_000_000  # 40 Megapixel; größer ist für einen Kurs nicht sinnvoll
Image.MAX_IMAGE_PIXELS = MAX_PIXELS

FORMATS = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp", "GIF": "image/gif"}
SVG_MIME = "image/svg+xml"
REF = re.compile(r"^sha256:([0-9a-f]{64})$")


class MediaRejected(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


@dataclass
class Processed:
    data: bytes
    mime: str
    width: int | None
    height: int | None

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.data).hexdigest()


def media_dir() -> Path:
    return Path(os.environ.get("DATA_DIR", "/app/data")) / "media"


def path_for(sha: str) -> Path:
    return media_dir() / sha[:2] / sha


def _reencode(img: Image.Image, fmt: str) -> bytes:
    """Neu schreiben ohne Metadaten (EXIF, XMP, Text-Chunks); ICC bleibt."""
    icc = img.info.get("icc_profile")
    kwargs: dict = {"icc_profile": icc} if icc else {}
    orientation = img.getexif().get(0x0112, 1)
    target = ImageOps.exif_transpose(img) if orientation != 1 else img
    out = io.BytesIO()
    if fmt == "JPEG":
        if orientation == 1 and img.mode in ("RGB", "L", "CMYK"):
            # Ausrichtung stimmt: Quantisierung übernehmen, kein zusätzlicher Verlust.
            img.save(out, "JPEG", quality="keep", optimize=True, **kwargs)
        else:
            if target.mode not in ("RGB", "L", "CMYK"):
                target = target.convert("RGB")
            target.save(out, "JPEG", quality=90, optimize=True, **kwargs)
    elif fmt == "PNG":
        target.save(out, "PNG", optimize=True, **kwargs)
    else:  # WEBP
        lossless = bool(img.info.get("lossless"))
        target.save(out, "WEBP", lossless=lossless, quality=90, method=4, **kwargs)
    return out.getvalue()


def process(raw: bytes) -> Processed:
    """Datei prüfen und bereinigen; ``MediaRejected`` (415), wenn nicht erlaubt."""
    if svg_sanitize.looks_like_svg(raw):
        try:
            clean = svg_sanitize.sanitize(raw)
        except svg_sanitize.SvgRejected as exc:
            raise MediaRejected(415, "MEDIA_TYPE", "Diese SVG-Datei lässt sich nicht sicher verwenden.") from exc
        w, h = svg_sanitize.dimensions(clean)
        return Processed(clean, SVG_MIME, w, h)
    try:
        with Image.open(io.BytesIO(raw)) as probe:
            fmt = probe.format
            probe.verify()
        if fmt not in FORMATS:
            raise MediaRejected(415, "MEDIA_TYPE", "Erlaubt sind PNG, JPEG, WebP, GIF und SVG.")
        if fmt == "GIF":
            with Image.open(io.BytesIO(raw)) as img:
                return Processed(raw, FORMATS[fmt], img.width, img.height)
        with Image.open(io.BytesIO(raw)) as img:
            img.load()
            data = _reencode(img, fmt)
        with Image.open(io.BytesIO(data)) as out:
            return Processed(data, FORMATS[fmt], out.width, out.height)
    except MediaRejected:
        raise
    except Image.DecompressionBombError as exc:
        raise MediaRejected(413, "MEDIA_TOO_LARGE", "Das Bild hat zu viele Pixel.") from exc
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
        raise MediaRejected(415, "MEDIA_TYPE", "Erlaubt sind PNG, JPEG, WebP, GIF und SVG.") from exc


def store_file(db: Session, path: Path, mime: str, user_id: int, *, width: int | None = None,
               height: int | None = None, duration_ms: int | None = None) -> tuple[MediaAsset, bool]:
    """Fertige Datei (Video/Audio) übernehmen; ``path`` wird verschoben."""
    from .av import sha256_file

    sha = sha256_file(path)
    target = path_for(sha)
    asset = db.get(MediaAsset, sha)
    if not target.exists() and not (asset is not None and asset.replaced_by):
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(path, target)
    else:
        path.unlink(missing_ok=True)
    if asset is not None:
        return asset, False
    asset = MediaAsset(sha256=sha, mime=mime, bytes=target.stat().st_size, width=width, height=height,
                       duration_ms=duration_ms, uploaded_by=user_id)
    db.add(asset)
    db.flush()
    return asset, True


def resolve(db: Session, sha: str) -> MediaAsset | None:
    """Das Medium, das tatsächlich ausgeliefert wird (nach dem Umwandeln die neue Datei)."""
    asset = db.get(MediaAsset, sha)
    for _ in range(3):
        if asset is None or not asset.replaced_by:
            break
        asset = db.get(MediaAsset, asset.replaced_by) or asset
        if not asset.replaced_by:
            break
    return asset


def _kind_of(mime: str) -> str:
    if mime == "text/vtt":
        return "vtt"
    return mime.split("/", 1)[0]


def wrong_kind(db: Session, block_type: str, data: dict) -> tuple[str, str] | None:
    """(Feld, Meldung), wenn ein Verweis auf die falsche Dateiart zeigt."""
    checks: list[tuple[str, str, set[str]]] = []
    if block_type == "image" and isinstance(data.get("media"), str):
        checks.append(("data/media", data["media"], {"image"}))
    if block_type == "media":
        want = {"video"} if data.get("kind") == "video" else {"audio"}
        checks.append(("data/media", data["media"], want))
        if data.get("poster"):
            checks.append(("data/poster", data["poster"], {"image"}))
        for i, track in enumerate(data.get("tracks", [])):
            checks.append((f"data/tracks/{i}/media", track["media"], {"vtt"}))
    if block_type == "match":
        for i, pair in enumerate(data.get("pairs", [])):
            if isinstance(pair.get("left", {}).get("image"), dict):
                checks.append((f"data/pairs/{i}/left/image/media", pair["left"]["image"]["media"], {"image"}))
    if block_type == "choice" and isinstance(data.get("image"), dict):
        checks.append(("data/image/media", data["image"]["media"], {"image"}))
    labels = {"image": "ein Bild", "video": "ein Video", "audio": "eine Audiodatei", "vtt": "eine WebVTT-Untertiteldatei"}
    for field, ref, allowed in checks:
        m = REF.match(ref)
        asset = db.get(MediaAsset, m.group(1)) if m else None
        if asset is None:
            continue  # fehlt: meldet _save als MEDIA_NOT_FOUND
        kind = _kind_of(asset.mime)
        if kind not in allowed:
            return field, f"Hier gehört {labels[next(iter(allowed))]} hin, nicht {labels.get(kind, 'diese Datei')}."
    return None


def store(db: Session, processed: Processed, user_id: int) -> tuple[MediaAsset, bool]:
    """Datei ablegen (falls neu) und ``media_assets`` füllen. (Eintrag, neu?)"""
    sha = processed.sha256
    target = path_for(sha)
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(".tmp")
        tmp.write_bytes(processed.data)
        os.replace(tmp, target)
    asset = db.get(MediaAsset, sha)
    if asset is not None:
        return asset, False
    asset = MediaAsset(sha256=sha, mime=processed.mime, bytes=len(processed.data),
                       width=processed.width, height=processed.height, uploaded_by=user_id)
    db.add(asset)
    db.flush()
    return asset, True


# --- Verweise ---------------------------------------------------------------

def refs_in(value) -> set[str]:
    """Alle ``sha256:<hex>``-Verweise in einem Dokument (Hashes ohne Präfix)."""
    found: set[str] = set()

    def walk(v):
        if isinstance(v, str):
            m = REF.match(v)
            if m:
                found.add(m.group(1))
        elif isinstance(v, dict):
            for item in v.values():
                walk(item)
        elif isinstance(v, list):
            for item in v:
                walk(item)

    walk(value)
    return found


def accessible(db: Session, user_id: int, sha: str) -> bool:
    """Selbst hochgeladen oder in einem Kurs, in dem ich Mitglied bin."""
    own = db.execute(
        select(exists().where(MediaAsset.sha256 == sha, MediaAsset.uploaded_by == user_id))
    ).scalar()
    if own:
        return True
    return bool(db.execute(
        select(exists().where(
            CourseMedia.sha256 == sha,
            CourseMedia.course_id == CourseMember.course_id,
            CourseMember.user_id == user_id,
        ))
    ).scalar())


def unusable_refs(db: Session, user_id: int, shas: set[str]) -> list[str]:
    """Verweise, die es nicht gibt oder die ich nicht nutzen darf."""
    return sorted(sha for sha in shas if not accessible(db, user_id, sha))


def link(db: Session, course_id, shas: set[str]) -> None:
    """Fehlende ``course_media``-Zeilen ergänzen (Entfernen macht ``recompute``)."""
    if not shas:
        return
    db.execute(
        pg_insert(CourseMedia)
        .values([{"course_id": course_id, "sha256": sha} for sha in sorted(shas)])
        .on_conflict_do_nothing()
    )


def recompute(db: Session, course) -> None:
    """``course_media`` eines Kurses neu aus Arbeitsstand und allen Versionen."""
    shas = refs_in(course.draft)
    for snapshot in db.execute(
        select(CourseVersion.snapshot).where(CourseVersion.course_id == course.id)
    ).scalars():
        shas |= refs_in(snapshot)
    existing = set(db.execute(
        select(CourseMedia.sha256).where(CourseMedia.course_id == course.id)
    ).scalars())
    for sha in existing - shas:
        db.execute(
            CourseMedia.__table__.delete().where(
                CourseMedia.course_id == course.id, CourseMedia.sha256 == sha
            )
        )
    known = set(db.execute(select(MediaAsset.sha256).where(MediaAsset.sha256.in_(shas))).scalars())
    link(db, course.id, shas & known)
