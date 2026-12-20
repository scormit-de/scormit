"""Exporter: Schnappschuss → Paket als ZIP (Stufe 3.4, 3.5).

Formate:

- ``scorm12`` / ``scorm2004``: ``imsmanifest.xml``, ``index.html``, Player,
  ``content.json``, Medien, ggf. Schrift. Der Player meldet an das LMS
  (HTML-Share) über die SCORM-Laufzeit im Elternfenster.
- ``html`` (Offline-HTML, F8): Inhalt in ``index.html`` eingebettet, CSP als
  ``<meta>``, Schrift als ``data:``-URL (Chrome lädt Schriften nicht von
  ``file://``). Öffnet per Doppelklick ohne Netz; Fortschritt nur im Browser.

Reproduzierbar: sortierte Einträge, fester Zeitstempel im ZIP, keine Zeit im
Inhalt. Gleicher Schnappschuss und gleiche Version → byte-gleiches ZIP.

Der Player kommt aus ``editor/`` (``npm run build`` → ``app/player_dist/``).
"""
from __future__ import annotations

import base64
import html
import io
import logging
import os
import re
import zipfile
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy.orm import Session

from ..db import SessionLocal
from ..models import CourseVersion, ExportJob
from . import media as media_service
from . import h5p as h5p_service
from . import h5p_client, package_content, scorm_manifest

log = logging.getLogger(__name__)

ZIP_DATE = (1980, 1, 1, 0, 0, 0)
DOWNLOAD_DAYS = 7
FONTS = {"atkinson-hyperlegible", "open-sans", "andika"}

CSP_PACKAGE = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
    "font-src 'self' data:; connect-src 'self'; media-src 'self'; object-src 'none'; base-uri 'none'; "
    "form-action 'none'"
)
# file:// hat keinen Ursprung; 'self' allein greift dort nicht in jedem Browser.
CSP_OFFLINE = (
    "default-src 'none'; script-src 'self' file:; style-src 'self' file: 'unsafe-inline'; "
    "img-src 'self' file: data:; font-src 'self' file: data:; media-src 'self' file:; connect-src 'none'; "
    "object-src 'none'; base-uri 'none'; form-action 'none'"
)


class PlayerMissing(RuntimeError):
    """Player-Build fehlt (``npm run build`` in ``editor/``)."""


def player_dir() -> Path:
    return Path(os.environ.get("PLAYER_DIR", Path(__file__).resolve().parents[1] / "player_dist"))


def _player_file(name: str) -> bytes:
    path = player_dir() / name
    if not path.is_file():
        raise PlayerMissing(f"Player-Datei fehlt: {name}. Bitte den Editor bauen (npm run build in editor/).")
    return path.read_bytes()


def font_key(course: dict) -> str | None:
    key = course.get("theme", {}).get("font", "system")
    return key if key in FONTS else None


_URL = re.compile(r"url\(\./([A-Za-z0-9._-]+\.woff2)\)")


def font_files(key: str) -> tuple[bytes, dict[str, bytes]]:
    """(CSS, {Dateiname: Bytes}) einer Schrift aus dem Player-Build."""
    folder = player_dir() / "fonts" / key
    css = (folder / f"{key}.css").read_bytes()
    files = {name: (folder / name).read_bytes() for name in sorted(set(_URL.findall(css.decode())))}
    return css, files


_BLOCK = re.compile(r"/\* ([\w-]+) \*/\s*@font-face \{[^}]*\}")


def inline_font_css(key: str) -> bytes:
    """Schrift als data:-URL. Nur ``latin`` (enthält ä, ö, ü, ß): latin-ext
    würde die Datei vervielfachen und fällt auf die Systemschrift zurück."""
    css, files = font_files(key)
    text = "\n".join(m.group(0) for m in _BLOCK.finditer(css.decode()) if "-latin-ext-" not in m.group(1))
    for name, data in files.items():
        uri = "data:font/woff2;base64," + base64.b64encode(data).decode()
        text = text.replace(f"url(./{name})", f"url({uri})")
    return text.encode()


@dataclass
class Page:
    lang: str
    title: str
    csp: str
    font_css: str | None
    embedded: str | None = None
    runtime: str | None = None  # Testlaufzeit der Vorschau: scorm12 / scorm2004
    h5p: bool = False  # h5p-standalone einbinden
    katex: bool = False  # Formeln (Stufe 9a)


def index_html(page: Page) -> bytes:
    parts = [
        "<!doctype html>",
        f'<html lang="{html.escape(page.lang)}">',
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f'<meta http-equiv="Content-Security-Policy" content="{html.escape(page.csp)}">',
        '<meta name="referrer" content="no-referrer">',
        f"<title>{html.escape(page.title)}</title>",
        '<link rel="stylesheet" href="player.css">',
    ]
    if page.font_css:
        parts.append(f'<link rel="stylesheet" href="{html.escape(page.font_css)}">')
    if page.katex:
        parts.append('<link rel="stylesheet" href="katex/katex.css">')
    parts += [
        "</head>",
        "<body>",
        '<div id="scormit-player"></div>',
        "<noscript><p>Dieser Kurs braucht JavaScript.</p></noscript>",
    ]
    if page.embedded is not None:
        parts.append(f'<script id="scormit-content" type="application/json">{page.embedded}</script>')
    if page.h5p:
        parts.append('<link rel="stylesheet" href="h5p-standalone/styles/h5p.css">')
        parts.append('<script src="h5p-standalone/main.bundle.js"></script>')
    if page.katex:
        parts.append('<script src="katex/katex.js"></script>')
    if page.runtime in ("scorm12", "scorm2004"):
        parts.append(f'<script src="runtime.js" data-runtime="{page.runtime}"></script>')
    parts += ['<script src="player.js"></script>', "</body>", "</html>", ""]
    return "\n".join(parts).encode("utf-8")


_KATEX_URL = re.compile(r"url\((fonts/[A-Za-z0-9_-]+\.woff2)\)")


def katex_files(inline_fonts: bool = False) -> dict[str, bytes]:
    """KaTeX (MIT) aus dem Player-Build: ``katex/katex.js``, ``katex/katex.css``,
    ``katex/fonts/*.woff2``. Offline-HTML: Schriften als data:-URL, weil
    Browser Schriften über file:// oft sperren."""
    root = player_dir() / "katex"
    if not (root / "katex.js").is_file():
        raise PlayerMissing("KaTeX fehlt im Player-Build (npm run build in editor/).")
    css = (root / "katex.css").read_text(encoding="utf-8")
    out = {"katex/katex.js": (root / "katex.js").read_bytes()}
    fonts = sorted(set(_KATEX_URL.findall(css)))
    if inline_fonts:
        for name in fonts:
            uri = "data:font/woff2;base64," + base64.b64encode((root / name).read_bytes()).decode()
            css = css.replace(f"url({name})", f"url({uri})")
    else:
        for name in fonts:
            out[f"katex/{name}"] = (root / name).read_bytes()
    out["katex/katex.css"] = css.encode("utf-8")
    return out


class H5PMissing(RuntimeError):
    """H5P-Inhalte ließen sich beim Dienst nicht holen."""


def standalone_files() -> dict[str, bytes]:
    """h5p-standalone aus dem Player-Build (``h5p-standalone/…``)."""
    root = player_dir() / "h5p-standalone"
    if not (root / "main.bundle.js").is_file():
        raise PlayerMissing("h5p-standalone fehlt im Player-Build (npm run build in editor/).")
    return {f"h5p-standalone/{p.relative_to(root).as_posix()}": p.read_bytes()
            for p in sorted(root.rglob("*")) if p.is_file()}


def h5p_files(content_ids: set[str]) -> dict[str, bytes]:
    """Je Inhalt ``h5p/content/<id>/…``, jede Bibliothek einmal unter ``h5p/libraries/…``.
    Editor-Bibliotheken (``H5PEditor.*``) braucht der Player nicht."""
    out: dict[str, bytes] = {}
    for cid in sorted(content_ids):
        try:
            data = h5p_client.export_package(cid)
        except (h5p_client.H5PUnavailable, h5p_client.H5PError) as exc:
            raise H5PMissing(f"H5P-Inhalt {cid} ließ sich nicht holen: {exc}") from exc
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            for name in zf.namelist():
                if name.endswith("/") or ".." in name.split("/"):
                    continue
                top = name.split("/", 1)[0]
                if name == "h5p.json" or top == "content":
                    out[f"h5p/content/{cid}/{name}"] = zf.read(name)
                elif top.startswith("H5PEditor."):
                    continue
                else:
                    out.setdefault(f"h5p/libraries/{name}", zf.read(name))
    return out


def package_files(db: Session, snapshot: dict, fmt: str, version: int | None) -> dict[str, bytes]:
    """Alle Dateien eines Pakets (Pfad → Bytes)."""
    tracking = package_content.TRACKING[fmt]
    content, media = package_content.build(db, snapshot, tracking, version, h5p=fmt != "html")
    course = content["course"]
    h5p_ids = h5p_service.content_ids(course) if fmt != "html" else set()
    out: dict[str, bytes] = {
        "player.js": _player_file("player.js"),
        "player.css": _player_file("player.css"),
    }
    # Lizenztexte der gebündelten Bibliotheken (THIRD_PARTY_LICENSES.md).
    licenses = player_dir() / "LICENSES.txt"
    if licenses.is_file():
        out["LICENSES.txt"] = licenses.read_bytes()
    for _sha, (path, _mime, file_sha) in media.items():
        source = media_service.path_for(file_sha)
        if source.is_file():
            out[path] = source.read_bytes()
    key = font_key(course)
    font_css = None
    if key:
        font_css = f"fonts/{key}.css"
        if fmt == "html":
            out[font_css] = inline_font_css(key)
        else:
            css, files = font_files(key)
            out[font_css] = css
            for name, data in files.items():
                out[f"fonts/{name}"] = data

    katex = bool(content.get("katex"))
    if katex:
        out.update(katex_files(inline_fonts=fmt == "html"))

    if fmt == "html":
        out["index.html"] = index_html(Page(course["language"], course["title"], CSP_OFFLINE, font_css,
                                            embedded=package_content.script_json(content), katex=katex))
        return out

    if h5p_ids:
        out.update(standalone_files())
        out.update(h5p_files(h5p_ids))
    out["content.json"] = package_content.dumps(content).encode("utf-8")
    out["index.html"] = index_html(Page(course["language"], course["title"], CSP_PACKAGE, font_css,
                                        h5p=bool(h5p_ids), katex=katex))
    listed = sorted(out)
    if fmt == "scorm12":
        out["imsmanifest.xml"] = scorm_manifest.scorm12(course, version, listed)
    else:
        out["imsmanifest.xml"] = scorm_manifest.scorm2004(course, version, listed)
    return out


def zip_bytes(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name in sorted(files):
            info = zipfile.ZipInfo(name, date_time=ZIP_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o644 << 16
            zf.writestr(info, files[name], compresslevel=6)
    return buf.getvalue()


def build(db: Session, version: CourseVersion, fmt: str) -> bytes:
    return zip_bytes(package_files(db, version.snapshot, fmt, version.number))


# --- Aufträge ---------------------------------------------------------------

def export_dir() -> Path:
    return Path(os.environ.get("DATA_DIR", "/app/data")) / "exports"


def export_path(job_id) -> Path:
    return export_dir() / f"{job_id}.zip"


def run_job(job_id) -> None:
    """Hintergrundaufgabe: Auftrag bauen, Datei ablegen, Status setzen."""
    with SessionLocal() as db:
        job = db.get(ExportJob, job_id)
        if job is None or job.status != "queued":
            return
        job.status = "running"
        db.commit()
        try:
            version = db.query(CourseVersion).filter_by(course_id=job.course_id, number=job.version_number).one()
            data = build(db, version, job.format)
            target = export_path(job.id)
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_suffix(".tmp")
            tmp.write_bytes(data)
            os.replace(tmp, target)
            now = datetime.now(timezone.utc)
            job.status = "done"
            job.bytes = len(data)
            job.finished_at = now
            job.expires_at = now + timedelta(days=DOWNLOAD_DAYS)
        except (PlayerMissing, H5PMissing) as exc:
            job.status, job.error = "failed", str(exc)
        except Exception:  # noqa: BLE001 — Fehler landet im Auftrag, nicht im Prozess
            log.exception("Export %s fehlgeschlagen", job_id)
            job.status, job.error = "failed", "Export fehlgeschlagen. Bitte erneut versuchen."
        job.finished_at = job.finished_at or datetime.now(timezone.utc)
        db.commit()


def cleanup(db: Session, now: datetime) -> int:
    """Abgelaufene Exporte samt Datei löschen; hängende Aufträge als fehlgeschlagen markieren."""
    expired = db.query(ExportJob).filter(ExportJob.expires_at.is_not(None), ExportJob.expires_at < now).all()
    for job in expired:
        export_path(job.id).unlink(missing_ok=True)
        db.delete(job)
    stale = db.query(ExportJob).filter(
        ExportJob.status.in_(("queued", "running")), ExportJob.created_at < now - timedelta(hours=1)
    ).all()
    for job in stale:
        job.status, job.error, job.finished_at = "failed", "Abgebrochen (Neustart).", now
    return len(expired)
