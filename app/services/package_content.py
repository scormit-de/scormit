"""Inhalt eines Pakets aus einem Kurs-Schnappschuss (Stufe 3).

Der Player liest ``content.json`` (SCORM, Vorschau) bzw. denselben Inhalt
eingebettet in ``index.html`` (Offline-HTML):

```
{"format": 1, "course": {...}, "media": {"<sha>": "media/<sha>.png"},
 "tracking": "scorm12" | "scorm2004" | "none", "version": 3,
 "legal": {"imprint": "https://…/impressum", "privacy": "https://…/datenschutz"}}
```

- Ausgeblendete Blöcke fallen weg (``hidden``: nur im Editor sichtbar).
- Medien bekommen Dateinamen mit Endung; der Player ersetzt ``sha256:<hex>``
  über ``media``.
- Keine Zeitstempel: gleicher Schnappschuss → gleicher Inhalt.
"""
from __future__ import annotations

import copy
import json

from sqlalchemy.orm import Session

from . import math_text
from . import media as media_service
from . import settings as settings_service

FORMAT = 1
EXTENSIONS = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/webp": "webp",
    "image/gif": "gif",
    "image/svg+xml": "svg",
    "video/mp4": "mp4",
    "video/webm": "webm",
    "audio/mp4": "m4a",
    "audio/mpeg": "mp3",
    "audio/ogg": "ogg",
    "audio/webm": "weba",
    "text/vtt": "vtt",
}
TRACKING = {"scorm12": "scorm12", "scorm2004": "scorm2004", "html": "none", "preview": None}


def visible_course(snapshot: dict) -> dict:
    """Kopie ohne ausgeblendete Blöcke."""
    course = copy.deepcopy(snapshot)
    for lesson in course["lessons"]:
        lesson["blocks"] = [b for b in lesson["blocks"] if not b.get("hidden")]
    return course


def media_files(db: Session, course: dict) -> dict[str, tuple[str, str, str]]:
    """``sha → (Paketpfad, MIME, Datei-sha)`` für alle Medien im (sichtbaren) Kurs.
    Nach dem Umwandeln liegt unter dem alten Verweis die neue Datei (``replaced_by``)."""
    shas = media_service.refs_in(course)
    if not shas:
        return {}
    out = {}
    for sha in sorted(shas):
        asset = media_service.resolve(db, sha)
        if asset is not None:
            out[sha] = (f"media/{sha}.{EXTENSIONS.get(asset.mime, 'bin')}", asset.mime, asset.sha256)
    return out


def legal_links(db: Session) -> dict[str, str]:
    host = str(settings_service.get_scalar(db, "share_host", "") or "").strip()
    if not host:
        return {}
    out = {}
    if str(settings_service.get_scalar(db, "imprint_text", "") or "").strip():
        out["imprint"] = f"https://{host}/impressum"
    if str(settings_service.get_scalar(db, "privacy_text", "") or "").strip():
        out["privacy"] = f"https://{host}/datenschutz"
    return out


def build(db: Session, snapshot: dict, tracking: str, version: int | None,
          h5p: bool = True) -> tuple[dict, dict[str, tuple[str, str, str]]]:
    """(Inhalt, Medien) für ein Paket. ``h5p=False``: H5P-Blöcke zeigen einen
    Hinweis statt des Inhalts (Offline-HTML; h5p-standalone lädt nicht über file://)."""
    course = visible_course(snapshot)
    files = media_files(db, course)
    content = {
        "format": FORMAT,
        "course": course,
        "media": {sha: path for sha, (path, _, _) in sorted(files.items())},
        "katex": math_text.course_uses_math(course),
        "tracking": tracking,
        "version": version,
        "legal": legal_links(db),
        "h5p": "h5p" if h5p else None,
    }
    return content, files


def dumps(content: dict) -> str:
    """Stabil serialisiert (sortierte Schlüssel) für reproduzierbare Pakete."""
    return json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def script_json(content: dict) -> str:
    """Für ``<script type="application/json">``: ``<`` maskieren, damit kein
    ``</script>`` aus Kurstext den Block beenden kann."""
    return dumps(content).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
