"""Stufe 9b: Akkordeon, Zuordnen, Reihenfolge (Schemas, Zusatzregeln, Prüfung, Export)."""
from __future__ import annotations

import pytest

from app.services import course_schema, exporter

from .test_stufe2 import _block, _course, _png, _upload
from .test_stufe3 import fake_player  # noqa: F401 — Fixture

MATCH = {
    "instruction": "Ordne zu", "points": 2, "scoring": "perItem",
    "pairs": [{"id": "p1", "left": {"text": "Hund"}, "right": "bellt"},
              {"id": "p2", "left": {"text": "Katze"}, "right": "miaut"}],
    "distractors": [{"id": "x1", "text": "quakt"}],
}
SORT = {"points": 1, "scoring": "allOrNothing",
        "items": [{"id": "s1", "text": "eins"}, {"id": "s2", "text": "zwei"}]}
ACCORDION = {"items": [{"title": "A", "body": "Text $x^2$"}], "allowMultiple": False}


def test_new_types_listed():
    assert {"accordion", "match", "sort"} <= set(course_schema.block_types())


@pytest.mark.parametrize("block_type, data", [("match", MATCH), ("sort", SORT), ("accordion", ACCORDION)])
def test_valid_blocks(client, completed_setup, block_type, data):
    cid, lid = _course(client)
    assert _block(client, cid, lid, data, block_type)["type"] == block_type


@pytest.mark.parametrize("block_type, data, field_part", [
    ("match", {**MATCH, "pairs": [MATCH["pairs"][0], {**MATCH["pairs"][1], "id": "p1"}]}, "pairs"),
    ("match", {**MATCH, "distractors": [{"id": "x1", "text": "Bellt "}]}, "pairs"),
    ("match", {**MATCH, "pairs": [MATCH["pairs"][0]]}, "pairs"),
    ("match", {**MATCH, "pairs": [MATCH["pairs"][0], {"id": "p2", "left": {}, "right": "x"}]}, "pairs"),
    ("sort", {**SORT, "items": [{"id": "s1", "text": "a"}, {"id": "s1", "text": "b"}]}, "items"),
    ("sort", {**SORT, "items": [{"id": "S 1", "text": "a"}, {"id": "s2", "text": "b"}]}, "items"),
    ("accordion", {"items": []}, "items"),
    ("accordion", {"items": [{"title": "A", "body": "$\\href{https://x}{y}$"}]}, "items"),
])
def test_invalid_blocks(client, completed_setup, block_type, data, field_part):
    cid, lid = _course(client)
    r = client.post(f"/api/v1/courses/{cid}/lessons/{lid}/blocks", json={"type": block_type, "data": data})
    assert r.status_code == 422, r.text
    assert field_part in (r.json()["error"].get("field") or "")


def test_match_image_must_be_image(client, completed_setup, tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    cid, lid = _course(client)
    image = _upload(client, _png()).json()["data"]["ref"]
    vtt = _upload(client, b"WEBVTT\n\n00:00.000 --> 00:01.000\nx\n", "a.vtt", "text/vtt").json()["data"]["ref"]
    ok = {**MATCH, "pairs": [{"id": "p1", "left": {"image": {"media": image, "alt": "Ein Hund"}}, "right": "bellt"},
                             MATCH["pairs"][1]]}
    _block(client, cid, lid, ok, "match")
    bad = {**ok, "pairs": [{"id": "p1", "left": {"image": {"media": vtt, "alt": "x"}}, "right": "bellt"}, MATCH["pairs"][1]]}
    r = client.post(f"/api/v1/courses/{cid}/lessons/{lid}/blocks", json={"type": "match", "data": bad})
    assert r.status_code == 422 and r.json()["error"]["code"] == "MEDIA_WRONG_KIND"


def test_scored_for_passing_score(client, completed_setup):
    cid, lid = _course(client)
    _block(client, cid, lid, SORT, "sort")
    r = client.patch(f"/api/v1/courses/{cid}", json={"settings": {"navigation": "free", "completion": "passingScore", "passingScore": 50}},
                     headers={"If-Match": '"2"'})
    assert r.status_code == 200, r.text
    codes = [p["code"] for p in client.post(f"/api/v1/courses/{cid}/validate").json()["data"]["problems"]]
    assert "PASSING_SCORE_WITHOUT_SCORED_BLOCKS" not in codes


def test_export_contains_blocks(client, completed_setup, db, fake_player):  # noqa: F811
    (fake_player / "katex").mkdir()
    (fake_player / "katex" / "katex.js").write_text("/* katex */")
    (fake_player / "katex" / "katex.css").write_text("/* css */")
    cid, lid = _course(client)
    for t, d in (("match", MATCH), ("sort", SORT), ("accordion", ACCORDION)):
        _block(client, cid, lid, d, t)
    snapshot = client.get(f"/api/v1/courses/{cid}").json()["data"]["course"]
    files = exporter.package_files(db, snapshot, "scorm2004", 1)
    content = files["content.json"].decode()
    assert '"type":"match"' in content and '"type":"sort"' in content and '"type":"accordion"' in content
    assert "katex/katex.js" in files  # $x^2$ im Akkordeon
