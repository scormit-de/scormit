"""Vorschau unter ``/preview/{token}/`` (Stufe 3.6, ADR 0005).

- Ein Vorschau-Link gilt 2 Stunden für genau den Arbeitsstand, der beim Anlegen
  bestand (``revision``). Der Inhalt wird dafür als Datei abgelegt; spätere
  Änderungen im Editor ändern diese Vorschau nicht.
- Das Token ist zufällig (192 Bit) und serverseitig gespeichert statt signiert:
  gleich sicher, aber einzeln löschbar. Wer den Link hat, sieht die Vorschau –
  ohne Sitzung, ohne Cookies.
- Medien werden nur ausgeliefert, wenn sie in genau diesem Inhalt stehen.
"""
from __future__ import annotations

import json
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy.orm import Session

from . import exporter, package_content
from . import h5p as h5p_service

TTL = timedelta(hours=2)
RUNTIMES = ("none", "scorm12", "scorm2004")
_TOKEN = re.compile(r"^[A-Za-z0-9_-]{32}$")


def preview_dir() -> Path:
    return Path(os.environ.get("DATA_DIR", "/app/data")) / "previews"


def create(db: Session, course_id: str, revision: int, draft: dict, runtime: str) -> tuple[str, datetime]:
    token = secrets.token_urlsafe(24)
    expires = datetime.now(timezone.utc) + TTL
    content, media = package_content.build(db, draft, runtime, None)
    record = {
        "course_id": course_id,
        "revision": revision,
        "runtime": runtime,
        "expires": expires.isoformat(),
        "content": content,
        "files": {path: [file_sha, mime] for _sha, (path, mime, file_sha) in media.items()},
        "font": exporter.font_key(content["course"]),
        "h5p": sorted(h5p_service.content_ids(content["course"])),
    }
    folder = preview_dir()
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / f"{token}.tmp"
    tmp.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, folder / f"{token}.json")
    return token, expires


def load(token: str) -> dict | None:
    if not _TOKEN.match(token):
        return None
    path = preview_dir() / f"{token}.json"
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return None
    if datetime.fromisoformat(record["expires"]) < datetime.now(timezone.utc):
        path.unlink(missing_ok=True)
        return None
    return record


def cleanup(now: datetime) -> int:
    removed = 0
    folder = preview_dir()
    if not folder.is_dir():
        return 0
    for path in folder.glob("*.json"):
        try:
            expires = datetime.fromisoformat(json.loads(path.read_text(encoding="utf-8"))["expires"])
        except (ValueError, KeyError, OSError):
            expires = now - timedelta(seconds=1)
        if expires < now:
            path.unlink(missing_ok=True)
            removed += 1
    return removed
