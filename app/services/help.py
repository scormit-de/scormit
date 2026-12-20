"""Rollenbezogene Hilfe aus ``docs/hilfe`` (Markdown mit Frontmatter).

Aufbau des Ordners (Skill „app-hilfe-doku“):

- ``<bereich>/<seite>.md`` mit Frontmatter ``titel``, ``rolle``, ``routen``,
  ``stand`` (und im Bereich ``admin`` optional ``nur_superadmin``)
- ``hilfe-index.json``: Route → Hilfeseite je Bereich (für „Hilfe zu dieser
  Seite“); erzeugt von ``scripts/doku-index.py`` aus dem Frontmatter
- ``neuigkeiten.md``: ``## Datum`` mit ``### <Bereichsname>`` darunter
- ``bilder/<bereich>/…png`` (Bildschirmfotos aus dem Demo-Stapel)

Übernommen aus HTML-Share (docs/herkunft.md), ohne Erklärvideos.

Die Seiten gehören zum Repo und sind vertrauenswürdig; sie werden einmal
gelesen und im Prozess gehalten (``reload()`` für Tests). Rohes HTML im
Markdown ist trotzdem abgeschaltet.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from markdown_it import MarkdownIt

from ..models import User

HELP_DIR = Path("docs/hilfe")

# Bereich → Anzeigename. Reihenfolge = Reihenfolge in der Übersicht.
AREAS: dict[str, str] = {
    "lehrkraefte": "Lehrkräfte",
    "admin": "Administration",
}
# Wer welchen Bereich sieht: Lehrkräfte nur ihren, Admins beide.
_AREAS_BY_ROLE: dict[str, tuple[str, ...]] = {
    "teacher": ("lehrkraefte",),
    "admin": ("lehrkraefte", "admin"),
    "superadmin": ("lehrkraefte", "admin"),
}

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
_MEDIA_RE = re.compile(r"^[a-z0-9][a-z0-9.-]*\.(png|jpg)$")
_MEDIA_TYPES = {"png": "image/png", "jpg": "image/jpeg"}


@dataclass(frozen=True)
class HelpPage:
    area: str
    slug: str
    title: str
    routes: tuple[str, ...]
    superadmin_only: bool
    updated: str
    html: str

    @property
    def url(self) -> str:
        return f"/hilfe/themen/{self.area}/{self.slug}"


@dataclass(frozen=True)
class NewsEntry:
    date: str
    html_by_area: dict[str, str]


@dataclass
class _Store:
    pages: dict[tuple[str, str], HelpPage] = field(default_factory=dict)
    index: dict[str, dict[str, str]] = field(default_factory=dict)
    news: list[NewsEntry] = field(default_factory=list)


_store: _Store | None = None


# --- Markdown -----------------------------------------------------------------


def _md() -> MarkdownIt:
    md = MarkdownIt("commonmark", {"html": False}).enable("table")

    def _open_table(tokens, idx, options, env):
        return '<div class="table-responsive"><table class="table table-sm align-middle">'

    def _close_table(tokens, idx, options, env):
        return "</table></div>"

    def _open_blockquote(tokens, idx, options, env):
        return '<blockquote class="help-note">'

    default_image = md.renderer.rules["image"]

    def _image(tokens, idx, options, env):
        tokens[idx].attrSet("class", "img-fluid rounded border help-img")
        tokens[idx].attrSet("loading", "lazy")
        return default_image(tokens, idx, options, env)

    md.renderer.rules["table_open"] = _open_table
    md.renderer.rules["table_close"] = _close_table
    md.renderer.rules["blockquote_open"] = _open_blockquote
    md.renderer.rules["image"] = _image
    return md


def _resolve(area: str, target: str) -> str:
    """Relative Verweise aus dem Markdown auf App-Adressen umschreiben."""
    if re.match(r"^(https?:|mailto:|/|#)", target):
        return target
    path, _, anchor = target.partition("#")
    parts = [p for p in path.split("/") if p not in ("", ".")]
    cur = [area]
    for p in parts:
        if p == "..":
            if cur:
                cur.pop()
        else:
            cur.append(p)
    suffix = f"#{anchor}" if anchor else ""
    if cur and cur[0] == "bilder":
        return "/hilfe/" + "/".join(cur)
    if cur == ["neuigkeiten.md"]:
        return "/hilfe/neu" + suffix
    if len(cur) == 2 and cur[1].endswith(".md"):
        slug = cur[1][:-3]
        if slug == "index":
            return "/hilfe/themen" + (suffix or f"#{cur[0]}")
        return f"/hilfe/themen/{cur[0]}/{slug}{suffix}"
    return target


def _render(md: MarkdownIt, area: str, text: str) -> str:
    tokens = md.parse(text)
    for tok in tokens:
        for child in tok.children or []:
            if child.type == "link_open":
                child.attrSet("href", _resolve(area, child.attrGet("href") or ""))
            elif child.type == "image":
                child.attrSet("src", _resolve(area, child.attrGet("src") or ""))
    return md.renderer.render(tokens, md.options, {})


def split_frontmatter(raw: str) -> tuple[dict, str]:
    """``---``-Kopf lesen: ``schlüssel: wert``, Werte als JSON, sonst Text."""
    raw = raw.replace("\r\n", "\n").lstrip("﻿")
    if not raw.startswith("---\n"):
        return {}, raw
    head, sep, body = raw[4:].partition("\n---\n")
    if not sep:
        return {}, raw
    meta: dict = {}
    for line in head.splitlines():
        key, colon, value = line.partition(":")
        if not colon or not key.strip():
            continue
        value = value.strip()
        try:
            meta[key.strip()] = json.loads(value)
        except ValueError:
            meta[key.strip()] = value.strip("\"'")
    return meta, body


# --- Laden ----------------------------------------------------------------------


def _load() -> _Store:
    store = _Store()
    if not HELP_DIR.is_dir():
        return store
    md = _md()
    for area in AREAS:
        for path in sorted((HELP_DIR / area).glob("*.md")):
            meta, body = split_frontmatter(path.read_text(encoding="utf-8"))
            slug = path.stem
            routes = meta.get("routen") or []
            store.pages[(area, slug)] = HelpPage(
                area=area,
                slug=slug,
                title=str(meta.get("titel") or slug),
                routes=tuple(str(r) for r in routes) if isinstance(routes, list) else (),
                superadmin_only=bool(meta.get("nur_superadmin")),
                updated=str(meta.get("stand") or ""),
                html=_render(md, area, body),
            )
    index_path = HELP_DIR / "hilfe-index.json"
    if index_path.is_file():
        store.index = json.loads(index_path.read_text(encoding="utf-8"))
    news_path = HELP_DIR / "neuigkeiten.md"
    if news_path.is_file():
        store.news = _parse_news(md, news_path.read_text(encoding="utf-8"))
    return store


def _parse_news(md: MarkdownIt, raw: str) -> list[NewsEntry]:
    _, body = split_frontmatter(raw)
    by_name = {name: area for area, name in AREAS.items()}
    entries: list[NewsEntry] = []
    for block in re.split(r"(?m)^## ", body)[1:]:
        date, _, rest = block.partition("\n")
        html_by_area: dict[str, str] = {}
        for part in re.split(r"(?m)^### ", rest)[1:]:
            name, _, text = part.partition("\n")
            area = by_name.get(name.strip())
            if area and text.strip():
                # Verweise in den Neuigkeiten stehen relativ zu docs/hilfe.
                html_by_area[area] = _render(md, "", text).replace(
                    'href="//', 'href="/'
                )
        if html_by_area:
            entries.append(NewsEntry(date=date.strip(), html_by_area=html_by_area))
    return entries


def _get() -> _Store:
    global _store
    if _store is None:
        _store = _load()
    return _store


def reload() -> None:
    global _store
    _store = None


# --- Abfragen -------------------------------------------------------------------


def areas_for(user: User) -> tuple[str, ...]:
    return _AREAS_BY_ROLE.get(user.role, ())


def pages_in(area: str) -> list[HelpPage]:
    """Seiten eines Bereichs: Schnellstart zuerst, Häufige Fragen zuletzt."""
    order = {"schnellstart": 0, "installation": 0, "haeufige-fragen": 2}
    pages = [p for (a, s), p in _get().pages.items() if a == area and s != "index"]
    return sorted(pages, key=lambda p: (order.get(p.slug, 1), p.title.lower()))


def get_page(area: str, slug: str) -> HelpPage | None:
    if not _SLUG_RE.match(slug):
        return None
    return _get().pages.get((area, slug))


def _route_pattern(route: str) -> re.Pattern[str]:
    parts = re.split(r"\{[^}]+\}", route)
    return re.compile("^" + "[^/]+".join(re.escape(p) for p in parts) + "/?$")


def page_for_route(path: str, areas: tuple[str, ...]) -> HelpPage | None:
    """Hilfeseite zur aktuellen Adresse. Für Admins gewinnt der Admin-Bereich."""
    path = path.split("?", 1)[0] or "/"
    index = _get().index
    for area in sorted(areas, key=lambda a: a != "admin"):
        for route, slug in index.get(area, {}).items():
            if _route_pattern(route).match(path):
                page = get_page(area, slug)
                if page is not None:
                    return page
    return None


def news_for(areas: tuple[str, ...]) -> list[tuple[str, list[tuple[str, str]]]]:
    """``[(Datum, [(Bereichsname, HTML), …]), …]`` — nur die eigenen Bereiche."""
    out = []
    for entry in _get().news:
        parts = [(AREAS[a], entry.html_by_area[a]) for a in areas if a in entry.html_by_area]
        if parts:
            out.append((entry.date, parts))
    return out


def build_index() -> dict[str, dict[str, str]]:
    """Route → Seite je Bereich, aus dem Frontmatter (für ``hilfe-index.json``)."""
    index: dict[str, dict[str, str]] = {}
    for area in AREAS:
        routes: dict[str, str] = {}
        # Zwei Durchgänge: Die erste Route einer Seite ist ihre Hauptroute und
        # schlägt Nennungen an zweiter Stelle auf anderen Seiten.
        for first in (True, False):
            for page in pages_in(area):
                for i, route in enumerate(page.routes):
                    if (i == 0) == first:
                        routes.setdefault(route, page.slug)
        index[area] = dict(sorted(routes.items()))
    return index


# --- Bilder --------------------------------------------------------------------


def media_path(kind: str, *parts: str) -> tuple[Path, str] | None:
    """Datei unter ``bilder`` mit Medientyp — oder ``None``."""
    if kind != "bilder" or not parts:
        return None
    name = parts[-1]
    if not _MEDIA_RE.match(name) or any(not _SLUG_RE.match(p) for p in parts[:-1]):
        return None
    path = HELP_DIR.joinpath(kind, *parts)
    if not path.is_file():
        return None
    return path, _MEDIA_TYPES[name.rsplit(".", 1)[1]]
