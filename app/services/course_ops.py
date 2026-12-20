"""Operationen auf dem Kurs-Dokument (ADR 0003).

Reine Funktionen auf einer Kopie von ``courses.draft``: kein Datenbankzugriff,
keine Rechteprüfung. Der Router sperrt die Zeile (``FOR UPDATE``), ruft eine
Operation auf, prüft das Ergebnis gegen das Schema und speichert.

Fehler kommen als ``OpError`` mit stabilem Code; der Router macht daraus die
HTTP-Antwort. Revisionen: Das Dokument trägt ``revision`` (jede Operation +1,
setzt ``bump``), jeder Block ``rev`` (+1 bei jeder Änderung des Blocks).
"""
from __future__ import annotations

import copy
import uuid
from dataclasses import dataclass


class OpError(Exception):
    """Operation nicht möglich. ``status`` und ``code`` gehen in die API-Antwort."""

    def __init__(self, status: int, code: str, message: str, field: str | None = None, current=None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.field = field
        self.current = current


@dataclass
class BlockPlace:
    lesson_index: int
    block_index: int

    def lesson(self, doc: dict) -> dict:
        return doc["lessons"][self.lesson_index]

    def block(self, doc: dict) -> dict:
        return self.lesson(doc)["blocks"][self.block_index]


def parse_if_match(value: str | None) -> int | None:
    """``"7"``, ``W/"7"`` oder ``7`` → 7; fehlend → None; Unsinn → 400."""
    if value is None or value.strip() in ("", "*"):
        return None
    raw = value.strip()
    if raw.startswith("W/"):
        raw = raw[2:]
    raw = raw.strip('"')
    if not raw.isdigit():
        raise OpError(400, "IF_MATCH_INVALID", 'If-Match muss eine Revision sein, z. B. "7".')
    return int(raw)


def _clamp(position: int | None, length: int) -> int:
    if position is None or position > length:
        return length
    return max(0, position)


def _new_id() -> str:
    return str(uuid.uuid4())


def bump(doc: dict) -> None:
    doc["revision"] = int(doc.get("revision", 0)) + 1


# --- Suche ------------------------------------------------------------------

def find_lesson(doc: dict, lesson_id: str) -> int:
    for i, lesson in enumerate(doc["lessons"]):
        if lesson["id"] == lesson_id:
            return i
    raise OpError(404, "LESSON_NOT_FOUND", "Diese Lektion gibt es nicht (mehr).")


def find_block(doc: dict, block_id: str) -> BlockPlace:
    for li, lesson in enumerate(doc["lessons"]):
        for bi, block in enumerate(lesson["blocks"]):
            if block["id"] == block_id:
                return BlockPlace(li, bi)
    raise OpError(404, "BLOCK_NOT_FOUND", "Diesen Block gibt es nicht (mehr).")


def check_block_rev(doc: dict, place: BlockPlace, expected: int | None) -> None:
    """If-Match gegen die Block-Revision; veraltet → 409 mit aktuellem Block."""
    block = place.block(doc)
    if expected is not None and expected != block["rev"]:
        raise OpError(
            409,
            "BLOCK_CONFLICT",
            "Diesen Block hat inzwischen jemand anderes geändert. Lade neu und übernimm deine Änderung.",
            current={"lessonId": place.lesson(doc)["id"], "position": place.block_index, "block": block},
        )


def check_course_revision(doc: dict, expected: int | None) -> None:
    if expected is not None and expected != doc["revision"]:
        raise OpError(
            409,
            "REVISION_CONFLICT",
            "Der Kurs wurde inzwischen geändert. Lade neu und übernimm deine Änderung.",
            current={"revision": doc["revision"]},
        )


# --- Kurs -------------------------------------------------------------------

COURSE_FIELDS = ("title", "description", "language", "settings", "theme")


def patch_course(doc: dict, changes: dict) -> None:
    for key, value in changes.items():
        if key not in COURSE_FIELDS:  # pragma: no cover — Pydantic lässt nichts anderes durch
            raise OpError(422, "FIELD_INVALID", f"Feld {key} gibt es nicht.", key)
        if key == "description" and value == "":
            doc.pop("description", None)
        else:
            doc[key] = copy.deepcopy(value)


def renew_ids(doc: dict) -> None:
    """Neue IDs für Lektionen und Blöcke, Revisionen auf 1 (Kurs kopieren)."""
    for lesson in doc["lessons"]:
        lesson["id"] = _new_id()
        for block in lesson["blocks"]:
            block["id"] = _new_id()
            block["rev"] = 1


# --- Lektionen --------------------------------------------------------------

def add_lesson(doc: dict, title: str, gate_after: bool = False, position: int | None = None) -> dict:
    lesson = {"id": _new_id(), "title": title, "blocks": []}
    if gate_after:
        lesson["gateAfter"] = True
    doc["lessons"].insert(_clamp(position, len(doc["lessons"])), lesson)
    return lesson


def update_lesson(doc: dict, lesson_id: str, changes: dict) -> dict:
    lesson = doc["lessons"][find_lesson(doc, lesson_id)]
    if "title" in changes:
        lesson["title"] = changes["title"]
    if "gateAfter" in changes:
        if changes["gateAfter"]:
            lesson["gateAfter"] = True
        else:
            lesson.pop("gateAfter", None)
    return lesson


def delete_lesson(doc: dict, lesson_id: str) -> None:
    if len(doc["lessons"]) == 1:
        raise OpError(409, "LAST_LESSON", "Ein Kurs braucht mindestens eine Lektion.")
    del doc["lessons"][find_lesson(doc, lesson_id)]


def move_lesson(doc: dict, lesson_id: str, position: int) -> None:
    lesson = doc["lessons"].pop(find_lesson(doc, lesson_id))
    doc["lessons"].insert(_clamp(position, len(doc["lessons"])), lesson)


# --- Blöcke -----------------------------------------------------------------

def _apply_flags(block: dict, changes: dict) -> None:
    for flag in ("hidden", "requiresCompletion"):
        if flag in changes:
            if changes[flag]:
                block[flag] = True
            else:
                block.pop(flag, None)


def add_block(doc: dict, lesson_id: str, block_type: str, data: dict, flags: dict,
              position: int | None = None) -> BlockPlace:
    li = find_lesson(doc, lesson_id)
    blocks = doc["lessons"][li]["blocks"]
    block = {"id": _new_id(), "type": block_type, "rev": 1, "data": copy.deepcopy(data)}
    _apply_flags(block, flags)
    index = _clamp(position, len(blocks))
    blocks.insert(index, block)
    return BlockPlace(li, index)


def update_block(doc: dict, block_id: str, changes: dict, expected_rev: int | None) -> BlockPlace:
    place = find_block(doc, block_id)
    check_block_rev(doc, place, expected_rev)
    block = place.block(doc)
    if "data" in changes:
        block["data"] = copy.deepcopy(changes["data"])
    _apply_flags(block, changes)
    block["rev"] += 1
    return place


def delete_block(doc: dict, block_id: str, expected_rev: int | None) -> dict:
    place = find_block(doc, block_id)
    check_block_rev(doc, place, expected_rev)
    return place.lesson(doc)["blocks"].pop(place.block_index)


def move_block(doc: dict, block_id: str, lesson_id: str, position: int) -> BlockPlace:
    target = find_lesson(doc, lesson_id)
    place = find_block(doc, block_id)
    block = place.lesson(doc)["blocks"].pop(place.block_index)
    blocks = doc["lessons"][target]["blocks"]
    index = _clamp(position, len(blocks))
    blocks.insert(index, block)
    return BlockPlace(target, index)


def duplicate_block(doc: dict, block_id: str) -> BlockPlace:
    """Kopie direkt darunter. H5P-Inhalte sind unveränderlich (ADR 0002), die
    Kopie darf dieselbe ``contentId`` nutzen; der H5P-Editor erzeugt beim
    nächsten Speichern ohnehin eine neue."""
    place = find_block(doc, block_id)
    original = place.block(doc)
    clone = copy.deepcopy(original)
    clone["id"] = _new_id()
    clone["rev"] = 1
    blocks = place.lesson(doc)["blocks"]
    blocks.insert(place.block_index + 1, clone)
    return BlockPlace(place.lesson_index, place.block_index + 1)


# --- Wiederherstellen -------------------------------------------------------

def restored_document(current: dict, snapshot: dict) -> dict:
    """Schnappschuss als neuer Arbeitsstand.

    Revisionen laufen weiter (nie zurück), damit ein Editor mit altem
    ``If-Match`` nicht zufällig auf eine wieder gleiche Zahl trifft.
    """
    doc = copy.deepcopy(snapshot)
    current_revs = {
        b["id"]: b["rev"] for lesson in current["lessons"] for b in lesson["blocks"]
    }
    for lesson in doc["lessons"]:
        for block in lesson["blocks"]:
            block["rev"] = max(current_revs.get(block["id"], 0), block["rev"]) + 1
    doc["id"] = current["id"]
    doc["revision"] = current["revision"]
    bump(doc)
    return doc


def iter_blocks(doc: dict):
    """(lesson, block) für alle Blöcke in Reihenfolge."""
    for lesson in doc["lessons"]:
        for block in lesson["blocks"]:
            yield lesson, block
