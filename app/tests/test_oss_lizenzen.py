"""Lizenztexte der gebündelten Bibliotheken kommen in jedes exportierte Paket."""
from __future__ import annotations

import pytest

from .test_stufe3 import _course_with_content, _export, _zip
from .test_stufe3 import fake_player  # noqa: F401  (autouse-Fixture mitnehmen)


@pytest.mark.parametrize("fmt", ["scorm12", "scorm2004", "html"])
def test_package_carries_license_texts(client, completed_setup, fake_player, fmt):  # noqa: F811
    (fake_player / "LICENSES.txt").write_text("MIT License\n", encoding="utf-8")
    cid, _, _ = _course_with_content(client)
    _, status = _export(client, cid, fmt)
    assert status["status"] == "done", status
    zf = _zip(client.get(status["downloadUrl"]).content)
    assert zf.read("LICENSES.txt") == b"MIT License\n"
    if fmt != "html":
        assert 'href="LICENSES.txt"' in zf.read("imsmanifest.xml").decode("utf-8")


def test_package_without_license_file_still_builds(client, completed_setup):
    """Ein Player-Build ohne LICENSES.txt (alte Images, Tests) bleibt exportierbar."""
    cid, _, _ = _course_with_content(client)
    _, status = _export(client, cid, "scorm2004")
    assert status["status"] == "done", status
    assert "LICENSES.txt" not in _zip(client.get(status["downloadUrl"]).content).namelist()
