"""Prüfung des Arbeitsstands mit verständlichen Hinweisen (Stufe 2.8).

Über das Schema hinaus: fehlende Medien, nicht freigegebene H5P-Typen,
Kontrast der Primärfarbe (WCAG AA), Bestehensgrenze ohne bewertete Blöcke,
Lektionen ohne (sichtbare) Blöcke, Freischalt-Sperre ohne Pflichtblock,
bewertete Aufgaben ohne Bestehensgrenze (``info``).

Jede Meldung trägt, wo möglich, ``lessonId`` und ``blockId``, damit der Editor
zum Block springen kann. ``severity=error`` verhindert später den Export,
``warning`` und ``info`` nicht. ``info`` ist kein Mangel, nur ein Hinweis auf eine
Einstellung, die man kennen sollte.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import MediaAsset
from . import course_schema, media
from . import h5p as h5p_service
from . import settings as settings_service

SCORED_TYPES = {"choice", "gapfill", "match", "sort"}
_PATH = re.compile(r"^lessons/(\d+)(?:/blocks/(\d+))?(?:/(.*))?$")
_FILENAME = re.compile(r"\.(png|jpe?g|gif|webp|svg)$|^(img|dsc|image|bild)[_-]?\d+", re.IGNORECASE)


@dataclass
class Hint:
    severity: str
    code: str
    message: str
    lessonId: str | None = None
    blockId: str | None = None
    field: str | None = None

    def as_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v is not None}


def _luminance(hex_color: str) -> float:
    def channel(c: int) -> float:
        s = c / 255
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast_with_white(hex_color: str) -> float:
    return 1.05 / (_luminance(hex_color) + 0.05)


def _locate(doc: dict, path: str) -> tuple[str | None, str | None, str | None]:
    m = _PATH.match(path)
    if not m:
        return None, None, path or None
    li, bi, rest = m.group(1), m.group(2), m.group(3)
    try:
        lesson = doc["lessons"][int(li)]
        block = lesson["blocks"][int(bi)] if bi is not None else None
    except (IndexError, KeyError, TypeError):
        return None, None, path
    return lesson.get("id"), (block or {}).get("id"), rest


def _scored(block: dict) -> bool:
    if block.get("hidden"):
        return False
    if block["type"] in SCORED_TYPES:
        return int(block["data"].get("points", 0)) > 0
    if block["type"] == "h5p":
        return int(block["data"].get("points", 0)) > 0
    return False


def check(db: Session, doc: dict, course_id=None) -> list[dict]:
    hints: list[Hint] = []

    for problem in course_schema.validate_course(doc):
        lesson_id, block_id, field = _locate(doc, problem.path)
        hints.append(Hint("error", "SCHEMA_INVALID", _schema_message(problem.message), lesson_id, block_id, field))
    if hints:
        return [h.as_dict() for h in hints]

    # Medien, die es (nicht mehr) gibt
    shas = media.refs_in(doc)
    known = set(db.execute(select(MediaAsset.sha256).where(MediaAsset.sha256.in_(shas))).scalars()) if shas else set()

    h5p_enabled = h5p_service.available(db)
    allowed = set(settings_service.get_scalar(db, "h5p_allowed_types", []) or [])

    any_visible = False
    any_scored = False
    for lesson in doc["lessons"]:
        visible = [b for b in lesson["blocks"] if not b.get("hidden")]
        any_visible = any_visible or bool(visible)
        if not lesson["blocks"]:
            hints.append(Hint("warning", "LESSON_EMPTY",
                              f"Die Lektion „{lesson['title']}“ ist leer. Füge Blöcke hinzu oder lösche die Lektion.",
                              lesson["id"]))
        elif not visible:
            hints.append(Hint("warning", "LESSON_EMPTY",
                              f"In der Lektion „{lesson['title']}“ sind alle Blöcke ausgeblendet. "
                              "Lernende sehen dort nichts.", lesson["id"]))
        if lesson.get("gateAfter") and not any(b.get("requiresCompletion") for b in visible):
            hints.append(Hint("warning", "GATE_WITHOUT_REQUIRED",
                              f"„{lesson['title']}“ sperrt die nächste Lektion, hat aber keinen Pflichtblock. "
                              "Die Sperre wirkt dann nicht.", lesson["id"], field="gateAfter"))
        for block in lesson["blocks"]:
            any_scored = any_scored or _scored(block)
            data = block["data"]
            for sha in media.refs_in(data):
                if sha not in known:
                    hints.append(Hint("error", "MEDIA_MISSING", "Eine Datei in diesem Block fehlt. Lade sie neu hoch.",
                                      lesson["id"], block["id"], "data/media"))
            if block["type"] == "media" and data.get("kind") == "video" \
                    and not data.get("tracks") and not (data.get("transcript") or "").strip():
                hints.append(Hint("warning", "MEDIA_NO_CAPTIONS",
                                  "Das Video hat weder Untertitel noch Transkript. Gehörlose und Menschen ohne Ton "
                                  "verstehen es dann nicht.", lesson["id"], block["id"], "data/tracks"))
            if block["type"] == "media" and data.get("kind") == "audio" and not (data.get("transcript") or "").strip():
                hints.append(Hint("warning", "MEDIA_NO_TRANSCRIPT",
                                  "Die Audiodatei hat kein Transkript. Gehörlose verstehen sie dann nicht.",
                                  lesson["id"], block["id"], "data/transcript"))
            if block["type"] == "image" and not data.get("decorative"):
                alt = (data.get("alt") or "").strip()
                if _FILENAME.search(alt):
                    hints.append(Hint("warning", "IMAGE_ALT_FILENAME",
                                      "Der Alternativtext sieht aus wie ein Dateiname. Beschreibe, was auf dem Bild "
                                      "zu sehen ist.", lesson["id"], block["id"], "data/alt"))
                elif len(alt) < 5:
                    hints.append(Hint("warning", "IMAGE_ALT_SHORT",
                                      "Der Alternativtext ist sehr kurz. Beschreibe, was auf dem Bild zu sehen ist.",
                                      lesson["id"], block["id"], "data/alt"))
            if block["type"] == "gapfill" and data.get("mode") == "select":
                gaps = [g for g in data.get("segments", []) if isinstance(g, dict)]
                if any(not g.get("distractors") for g in gaps):
                    hints.append(Hint("warning", "GAPFILL_SELECT_NO_DISTRACTORS",
                                      "Im Lückentext zum Auswählen hat eine Lücke keine falschen Möglichkeiten. "
                                      "Dann ist die Antwort offensichtlich.", lesson["id"], block["id"], "data/segments"))
            if block["type"] == "h5p":
                library = str(data.get("library", "")).split(" ")[0]
                if course_id is not None and h5p_service.course_of(db, data.get("contentId", "")) != course_id:
                    hints.append(Hint("error", "H5P_CONTENT_MISSING",
                                      "Dieser H5P-Inhalt gehört nicht zu diesem Kurs oder fehlt. Lege ihn neu an.",
                                      lesson["id"], block["id"], "data/contentId"))
                if not h5p_enabled:
                    hints.append(Hint("error", "H5P_DISABLED", "H5P ist auf dieser Instanz ausgeschaltet.",
                                      lesson["id"], block["id"]))
                elif library not in allowed:
                    hints.append(Hint("error", "H5P_LIBRARY_NOT_ALLOWED",
                                      f"Der H5P-Typ {library} ist auf dieser Instanz nicht freigegeben.",
                                      lesson["id"], block["id"], "data/library"))

    if not any_visible:
        hints.append(Hint("error", "COURSE_EMPTY", "Der Kurs hat noch keine sichtbaren Inhalte."))

    settings = doc["settings"]
    if (settings["completion"] == "passingScore" or settings["passingScore"] > 0) and not any_scored:
        hints.append(Hint("error", "PASSING_SCORE_WITHOUT_SCORED_BLOCKS",
                          "Es gibt eine Bestehensgrenze, aber keinen bewerteten Block. Füge eine Frage mit Punkten "
                          "hinzu oder setze die Grenze auf 0.", field="settings/passingScore"))
    if settings["completion"] == "passingScore" and settings["passingScore"] == 0:
        hints.append(Hint("warning", "PASSING_SCORE_ZERO",
                          "Abschluss über Bestehensgrenze ist gewählt, die Grenze ist aber 0 %.",
                          field="settings/passingScore"))

    if any_scored and settings["completion"] == "allLessons" and settings["passingScore"] == 0:
        hints.append(Hint("info", "SCORED_WITHOUT_PASSING_SCORE",
                          "Der Kurs hat bewertete Aufgaben, aber keine Bestehensgrenze (0 %). Er gilt als "
                          "abgeschlossen, sobald alles bearbeitet ist – egal mit wie vielen Punkten. Ist das so "
                          "gewollt, ist nichts zu tun.", field="settings/passingScore"))

    ratio = contrast_with_white(doc["theme"]["primaryColor"])
    if ratio < 4.5:
        hints.append(Hint("warning", "CONTRAST_LOW",
                          f"Die Hauptfarbe hat auf Weiß zu wenig Kontrast ({ratio:.1f} : 1, nötig sind 4,5 : 1). "
                          "Weiße Schrift auf Knöpfen ist dann schlecht lesbar.", field="theme/primaryColor"))

    return [h.as_dict() for h in hints]


def _schema_message(raw: str) -> str:
    """jsonschema-Meldungen sind englisch; die häufigsten übersetzen."""
    if "is a required property" in raw:
        return f"Pflichtangabe fehlt: {raw.split(' is a required')[0]}."
    if "should be non-empty" in raw or "is too short" in raw:
        return "Dieses Feld darf nicht leer sein."
    if "is too long" in raw:
        return "Hier steht zu viel; bitte kürzen."
    if "does not match" in raw:
        return "Die Angabe hat nicht das erwartete Format."
    return f"Ungültige Angabe ({raw[:160]})."
