"""Formeln in Texten (Stufe 9a): ``$…$`` erkennen und LaTeX prüfen.

Gleiche Regeln wie ``editor/src/math/inline.ts`` (gemeinsame Fälle in
``editor/src/math/cases.json``):

- ``\\$`` ist ein Dollarzeichen.
- Eine Formel beginnt mit ``$``, auf das kein Leerzeichen und kein zweites ``$``
  folgt, und endet am nächsten ``$`` (``\\$`` darin zählt nicht), vor dem kein
  Leerzeichen steht und hinter dem keine Ziffer folgt. Sonst ist das ``$`` normaler
  Text. So bleiben „5 $ und 10 $“ oder „$5 und $10“ Text.

KaTeX läuft im Player mit ``trust: false``; die Sperrliste hier ist die zweite
Schicht und gibt der Lehrkraft eine verständliche Meldung.
"""
from __future__ import annotations

import re

MAX_LATEX = 4000
FORBIDDEN = re.compile(r"\\(href|url|includegraphics|htmlClass|htmlId|htmlStyle|htmlData)(?![A-Za-z])")


def split(text: str) -> list[tuple[str, str]]:
    """``[("text", …), ("math", latex), …]``; benachbarte Texte zusammengefasst."""
    out: list[tuple[str, str]] = []
    buf: list[str] = []
    i, n = 0, len(text)

    def flush() -> None:
        if buf:
            out.append(("text", "".join(buf)))
            buf.clear()

    while i < n:
        c = text[i]
        if c == "\\" and i + 1 < n and text[i + 1] == "$":
            buf.append("$")
            i += 2
            continue
        if c == "$" and i + 1 < n and not text[i + 1].isspace() and text[i + 1] != "$":
            k = i + 1
            end = -1
            while k < n:
                if text[k] == "\\":
                    k += 2
                    continue
                if text[k] == "$":
                    if not text[k - 1].isspace() and not (k + 1 < n and text[k + 1].isdigit()):
                        end = k
                    break
                k += 1
            if end > 0:
                flush()
                out.append(("math", text[i + 1:end]))
                i = end + 1
                continue
        buf.append(c)
        i += 1
    flush()
    return out


def has_math(text: str) -> bool:
    return "$" in text and any(kind == "math" for kind, _ in split(text))


def latex_problem(latex: str) -> str | None:
    """Fehlermeldung für eine Formel oder ``None``."""
    if len(latex) > MAX_LATEX:
        return f"Die Formel ist länger als {MAX_LATEX} Zeichen."
    m = FORBIDDEN.search(latex)
    if m:
        return f"Der Befehl \\{m.group(1)} ist in Formeln nicht erlaubt."
    return None


def problems_in(value, path: str) -> list[tuple[str, str]]:
    """(Pfad, Meldung) für alle verbotenen Formeln in Zeichenketten eines Blocks."""
    found: list[tuple[str, str]] = []

    def walk(v, p: str) -> None:
        if isinstance(v, str):
            if "$" in v:
                for kind, latex in split(v):
                    if kind == "math" and (msg := latex_problem(latex)):
                        found.append((p, msg))
        elif isinstance(v, dict):
            for key, item in v.items():
                walk(item, f"{p}/{key}")
        elif isinstance(v, list):
            for idx, item in enumerate(v):
                walk(item, f"{p}/{idx}")

    walk(value, path)
    return found


def course_uses_math(course: dict) -> bool:
    """Braucht das Paket KaTeX? (Formel-Block oder ``$…$`` in irgendeinem Text.)"""
    found = False

    def walk(v) -> None:
        nonlocal found
        if found:
            return
        if isinstance(v, str):
            found = has_math(v)
        elif isinstance(v, dict):
            for item in v.values():
                walk(item)
        elif isinstance(v, list):
            for item in v:
                walk(item)

    for lesson in course.get("lessons", []):
        for block in lesson.get("blocks", []):
            if block.get("type") == "math":
                return True
            walk(block.get("data"))
            if found:
                return True
    return False
