"""Dateien des Editor-Builds finden (Stufe 2b).

``editor/`` baut mit Vite nach ``app/static/editor/``; welche gehashten Dateien
zum Einstieg gehören, steht in ``.vite/manifest.json``. Fehlt der Build (z. B.
in den Python-Tests), liefert ``entry()`` ``None`` und die Seite zeigt einen
Hinweis statt des Editors.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

STATIC_DIR = Path(__file__).resolve().parents[1] / "static" / "editor"
MANIFEST = STATIC_DIR / ".vite" / "manifest.json"
URL_PREFIX = "/static/editor/"

_cache: tuple[float, "Entry | None"] | None = None


@dataclass
class Entry:
    js: str
    css: list[str] = field(default_factory=list)


def entry() -> Entry | None:
    global _cache
    try:
        mtime = MANIFEST.stat().st_mtime
    except FileNotFoundError:
        return None
    if _cache and _cache[0] == mtime:
        return _cache[1]
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    main = manifest.get("src/main.tsx")
    result = None
    if main:
        result = Entry(js=URL_PREFIX + main["file"], css=[URL_PREFIX + c for c in main.get("css", [])])
    _cache = (mtime, result)
    return result
