"""Jede mitgelieferte Bibliothek hat ihren Lizenztext (THIRD_PARTY_LICENSES.md).

scripts/fetch-vendor.sh pinnt die Versionen und lädt je Bibliothek den
Lizenztext derselben Version. Diese Prüfung hält Skript, Liste und die
Paketlisten von Editor und H5P-Dienst gleich. Braucht keine Datenbank.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = (REPO / "scripts" / "fetch-vendor.sh").read_text(encoding="utf-8")
LIST = (REPO / "THIRD_PARTY_LICENSES.md").read_text(encoding="utf-8")

# Lizenzen, die ohne weitere Prüfung in Editor, Player und H5P-Dienst stecken dürfen.
ALLOWED = {
    "MIT", "ISC", "0BSD", "BSD-2-Clause", "BSD-3-Clause", "Apache-2.0", "OFL-1.1",
    "Unlicense", "CC0-1.0", "BlueOak-1.0.0", "Python-2.0", "GPL-3.0-or-later",
}


def _versions() -> dict[str, str]:
    return dict(re.findall(r'^([A-Z_]+)_VERSION="([^"]+)"', SCRIPT, re.M))


def _lic_lines() -> list[tuple[str, str]]:
    return re.findall(r'^lic (\S+)\s+"([^"]+)"', SCRIPT, re.M)


def test_every_pinned_library_gets_a_license_text():
    versions = _versions()
    used = {v for _, url in _lic_lines() for v in re.findall(r"\$\{([A-Z_]+)_VERSION\}", url)}
    assert set(versions) == used, f"ohne Lizenztext: {sorted(set(versions) - used)}"


def test_list_names_each_text_with_its_version():
    versions = _versions()
    for target, url in _lic_lines():
        (var,) = re.findall(r"\$\{([A-Z_]+)_VERSION\}", url)
        row = next((line for line in LIST.splitlines() if f"`{target}`" in line), None)
        assert row, f"{target} fehlt in THIRD_PARTY_LICENSES.md"
        assert f"| {versions[var]} |" in row, f"{target}: Version {versions[var]} nicht in der Liste"


def test_license_urls_use_the_pinned_version():
    for target, url in _lic_lines():
        assert url.startswith("https://cdn.jsdelivr.net/"), target
        assert "latest" not in url and re.search(r"@v?\$\{[A-Z_]+_VERSION\}/", url), target


def _runtime_packages(folder: str) -> dict[str, dict]:
    lock = json.loads((REPO / folder / "package-lock.json").read_text(encoding="utf-8"))
    return {path: entry for path, entry in lock["packages"].items() if path and not entry.get("dev")}


def test_runtime_packages_have_known_licenses():
    """Eine neue Abhängigkeit mit anderer Lizenz fällt hier auf, nicht erst beim Release."""
    for folder in ("editor", "h5p-service"):
        for path, entry in _runtime_packages(folder).items():
            lic = entry.get("license")
            if lic is None:
                continue  # steht dann in LICENSES.txt unter „ohne Lizenzdatei“ bzw. im Paket selbst
            parts = set(re.split(r"\s+(?:OR|AND)\s+", lic.strip("()")))
            assert parts & ALLOWED, f"{folder}: {path} hat die Lizenz {lic}"


def test_editor_dependencies_are_listed():
    """Jede direkte Abhängigkeit des Editors steht in der Liste (über ihren Projektnamen)."""
    names = {
        "@dnd-kit/": "dnd-kit", "@fontsource/": "Fontsource", "@tiptap/": "Tiptap", "ajv": "Ajv",
        "h5p-standalone": "h5p-standalone", "katex": "KaTeX", "react": "React", "scorm-again": "scorm-again",
    }
    package = json.loads((REPO / "editor" / "package.json").read_text(encoding="utf-8"))
    for dep in package["dependencies"]:
        label = next((v for k, v in names.items() if dep == k or dep.startswith(k)), None)
        assert label, f"{dep} fehlt in der Zuordnung dieses Tests und in THIRD_PARTY_LICENSES.md"
        assert label in LIST, f"{label} ({dep}) fehlt in THIRD_PARTY_LICENSES.md"


def test_h5p_service_dependencies_are_listed():
    package = json.loads((REPO / "h5p-service" / "package.json").read_text(encoding="utf-8"))
    for dep in package["dependencies"]:
        assert dep in LIST or dep.capitalize() in LIST, f"{dep} fehlt in THIRD_PARTY_LICENSES.md"
