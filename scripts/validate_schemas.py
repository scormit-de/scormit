"""Prüft die JSON Schemas und Beispielkurse.

Aufruf:  python scripts/validate_schemas.py

1. Jedes Schema ist selbst gültig (Draft 2020-12).
2. schema/examples/*.json besteht Hülle + Blockschemas + Zusatzregeln.
3. Absichtlich kaputte Fälle werden abgelehnt.

Die Zusatzregeln (eindeutige IDs) stehen hier, weil JSON Schema sie nicht
ausdrücken kann; im Backend wandern sie in den Validierungs-Service.
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_DIR = ROOT / "schema"


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


COURSE = load(SCHEMA_DIR / "course.schema.json")
BLOCKS = {p.name.removesuffix(".schema.json"): load(p) for p in (SCHEMA_DIR / "blocks").glob("*.schema.json")}


def errors_for(course: dict) -> list[str]:
    errs = [f"Kurs {'/'.join(map(str, e.absolute_path))}: {e.message}" for e in Draft202012Validator(COURSE).iter_errors(course)]
    if errs:
        return errs
    seen_ids: set[str] = set()
    for li, lesson in enumerate(course["lessons"]):
        for ident in [lesson["id"]] + [b["id"] for b in lesson["blocks"]]:
            if ident in seen_ids:
                errs.append(f"ID doppelt: {ident}")
            seen_ids.add(ident)
        for bi, block in enumerate(lesson["blocks"]):
            where = f"lessons/{li}/blocks/{bi}"
            schema = BLOCKS.get(block["type"])
            if schema is None:
                errs.append(f"{where}: unbekannter Blocktyp {block['type']!r}")
                continue
            for e in Draft202012Validator(schema).iter_errors(block["data"]):
                errs.append(f"{where}/data/{'/'.join(map(str, e.absolute_path))}: {e.message}")
            data = block["data"]
            if block["type"] == "choice" and "options" in data:
                ids = [o["id"] for o in data["options"]]
                if len(ids) != len(set(ids)):
                    errs.append(f"{where}: Antwort-IDs doppelt")
            if block["type"] == "gapfill":
                gaps = [s["gap"] for s in data["segments"] if isinstance(s, dict)]
                if len(gaps) != len(set(gaps)):
                    errs.append(f"{where}: Lücken-IDs doppelt")
    return errs


def broken_cases(good: dict):
    """(Beschreibung, kaputter Kurs) – jeder muss abgelehnt werden."""
    def mutate(desc, fn):
        c = copy.deepcopy(good)
        fn(c)
        return desc, c

    b = lambda c, li, bi: c["lessons"][li]["blocks"][bi]["data"]  # noqa: E731
    yield mutate("Bild ohne Alt-Text", lambda c: b(c, 0, 1).pop("alt"))
    yield mutate("Single Choice mit zwei richtigen", lambda c: b(c, 0, 2)["options"][1].update(correct=True))
    yield mutate("Wahr/Falsch mit Optionen", lambda c: b(c, 0, 3).update(options=[{"id": "x", "text": "x", "correct": True}] * 2))
    yield mutate("Lückentext ohne Lücke", lambda c: b(c, 1, 0).update(segments=["nur Text"]))
    yield mutate("Link mit javascript:", lambda c: b(c, 0, 0)["doc"]["content"][1]["content"][3]["marks"][0]["attrs"].update(href="javascript:alert(1)"))
    yield mutate("Überschrift Ebene 1", lambda c: b(c, 0, 0)["doc"]["content"][0]["attrs"].update(level=1))
    yield mutate("unbekannter Textknoten", lambda c: b(c, 0, 0)["doc"]["content"].append({"type": "iframe"}))
    yield mutate("unbekannter Blocktyp", lambda c: c["lessons"][0]["blocks"][0].update(type="storyline"))
    yield mutate("H5P-Bibliothek ohne Version", lambda c: b(c, 1, 1).update(library="H5P.DragQuestion"))
    yield mutate("Block-ID doppelt", lambda c: c["lessons"][1]["blocks"][0].update(id=c["lessons"][0]["blocks"][0]["id"]))
    yield mutate("Lücken-ID doppelt", lambda c: b(c, 1, 0)["segments"][3].update(gap="g1"))
    yield mutate("zusätzliches Feld im Kurs", lambda c: c.update(foo=1))


def main() -> int:
    ok = True
    for name, schema in [("course", COURSE), *BLOCKS.items()]:
        Draft202012Validator.check_schema(schema)
        print(f"Schema gültig: {name}")

    for example in sorted((SCHEMA_DIR / "examples").glob("*.json")):
        course = load(example)
        errs = errors_for(course)
        if errs:
            ok = False
            print(f"FEHLER {example.name}:", *errs, sep="\n  ")
        else:
            print(f"Beispiel gültig: {example.name}")
            for desc, broken in broken_cases(course):
                if errors_for(broken):
                    print(f"  abgelehnt wie erwartet: {desc}")
                else:
                    ok = False
                    print(f"  FEHLER – nicht abgelehnt: {desc}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
