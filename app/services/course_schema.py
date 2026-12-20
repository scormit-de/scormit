"""Validierung von Kurs-Dokumenten gegen ``schema/`` (Stufe 1.9, ADR 0003).

Hülle (``course.schema.json``) plus je Block das Schema des Blocktyps
(``schema/blocks/<typ>.schema.json``) plus Zusatzregeln, die JSON Schema nicht
ausdrücken kann (eindeutige IDs). Gleiche Regeln wie ``scripts/validate_schemas.py``.

Neue Blocktypen: Datei in ``schema/blocks/`` ablegen, fertig (Plugin-Registry).
"""
from __future__ import annotations

import json
import os
import uuid
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from jsonschema import Draft202012Validator

from . import math_text

SCHEMA_DIR = Path(os.environ.get("SCHEMA_DIR", Path(__file__).resolve().parents[2] / "schema"))
SCHEMA_VERSION = 1


@dataclass(frozen=True)
class Problem:
    """Ein Fehler mit Pfad im Dokument (für ``error.field`` bzw. ``/validate``)."""

    path: str
    message: str


@lru_cache
def _course_validator() -> Draft202012Validator:
    schema = json.loads((SCHEMA_DIR / "course.schema.json").read_text(encoding="utf-8"))
    return Draft202012Validator(schema)


@lru_cache
def block_validators() -> dict[str, Draft202012Validator]:
    out = {}
    for path in sorted((SCHEMA_DIR / "blocks").glob("*.schema.json")):
        schema = json.loads(path.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
        out[path.name.removesuffix(".schema.json")] = Draft202012Validator(schema)
    return out


def block_types() -> list[str]:
    return sorted(block_validators())


def _path(parts) -> str:
    return "/".join(str(p) for p in parts)


def validate_block_data(block_type: str, data: dict, prefix: str = "data") -> list[Problem]:
    validator = block_validators().get(block_type)
    if validator is None:
        return [Problem(prefix.rsplit("/", 1)[0] + "/type", f"Unbekannter Blocktyp „{block_type}“.")]
    problems = [
        Problem(_path([prefix, *e.absolute_path]), e.message)
        for e in validator.iter_errors(data)
    ]
    if problems:
        # Zusatzregeln erst, wenn die Form stimmt (sonst z. B. options als Zahl → Absturz).
        return problems
    if block_type == "choice" and "options" in data:
        ids = [o.get("id") for o in data["options"]]
        if len(ids) != len(set(ids)):
            problems.append(Problem(f"{prefix}/options", "Die Kennungen der Antworten müssen eindeutig sein."))
    if block_type == "gapfill":
        gaps = [s.get("gap") for s in data.get("segments", []) if isinstance(s, dict)]
        if len(gaps) != len(set(gaps)):
            problems.append(Problem(f"{prefix}/segments", "Die Kennungen der Lücken müssen eindeutig sein."))
    if block_type == "match":
        ids = [p["id"] for p in data["pairs"]] + [d["id"] for d in data.get("distractors", [])]
        if len(ids) != len(set(ids)):
            problems.append(Problem(f"{prefix}/pairs", "Die Kennungen der Einträge müssen eindeutig sein."))
        rights = [p["right"].strip().lower() for p in data["pairs"]] + \
                 [d["text"].strip().lower() for d in data.get("distractors", [])]
        if len(rights) != len(set(rights)):
            problems.append(Problem(f"{prefix}/pairs", "Rechte Einträge dürfen nicht doppelt vorkommen."))
    if block_type == "sort":
        ids = [i["id"] for i in data["items"]]
        if len(ids) != len(set(ids)):
            problems.append(Problem(f"{prefix}/items", "Die Kennungen der Einträge müssen eindeutig sein."))
    if block_type == "math" and (msg := math_text.latex_problem(data["latex"])):
        problems.append(Problem(f"{prefix}/latex", msg))
    if block_type == "media" and data["kind"] == "audio" and "poster" in data:
        problems.append(Problem(f"{prefix}/poster", "Ein Vorschaubild gibt es nur bei Videos."))
    problems += [Problem(p, msg) for p, msg in math_text.problems_in(data, prefix)]
    return problems


def validate_course(doc: dict) -> list[Problem]:
    """Alle Probleme eines Kurs-Dokuments; leer = gültig."""
    problems = [Problem(_path(e.absolute_path), e.message) for e in _course_validator().iter_errors(doc)]
    if problems:
        return problems
    seen: set[str] = set()
    for li, lesson in enumerate(doc["lessons"]):
        for ident in [lesson["id"], *(b["id"] for b in lesson["blocks"])]:
            if ident in seen:
                problems.append(Problem(f"lessons/{li}", f"Die ID {ident} kommt doppelt vor."))
            seen.add(ident)
        for bi, block in enumerate(lesson["blocks"]):
            problems += validate_block_data(block["type"], block["data"], f"lessons/{li}/blocks/{bi}/data")
    return problems


def new_course_document(course_id: uuid.UUID, title: str, language: str = "de", description: str = "") -> dict:
    """Leerer Kurs mit einer Lektion (OpenAPI: ``POST /courses``)."""
    doc = {
        "schemaVersion": SCHEMA_VERSION,
        "id": str(course_id),
        "revision": 1,
        "title": title,
        "language": language,
        "settings": {"navigation": "sequential", "completion": "allLessons", "passingScore": 0},
        "theme": {"primaryColor": "#0d6efd", "font": "system"},
        "lessons": [{"id": str(uuid.uuid4()), "title": "Lektion 1", "blocks": []}],
    }
    if description:
        doc["description"] = description
    return doc
