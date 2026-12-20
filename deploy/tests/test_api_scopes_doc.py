"""docs/api-scopes.md nennt genau die Scopes aus app/services/scopes.py."""
from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CODE = (REPO / "app" / "services" / "scopes.py").read_text(encoding="utf-8")
DOC = (REPO / "docs" / "api-scopes.md").read_text(encoding="utf-8")


def _code_scopes() -> dict[str, bool]:
    rows = re.findall(r'^\s*"([a-z]+:[a-z]+)":\s*\{.*"admin_only":\s*(True|False)\}', CODE, re.M)
    assert rows, "Scope-Katalog nicht gefunden"
    return {key: flag == "True" for key, flag in rows}


def _doc_rows() -> dict[str, str]:
    return {m.group(1): m.group(0) for m in re.finditer(r"^\| `([a-z]+:[a-z]+)` \|.*$", DOC, re.M)}


def test_doc_lists_exactly_the_scopes_in_code():
    assert set(_doc_rows()) == set(_code_scopes())


def test_admin_only_scopes_are_not_offered_to_teachers():
    rows = _doc_rows()
    for key, admin_only in _code_scopes().items():
        assert ("Lehrkraft" not in rows[key]) == admin_only, key
