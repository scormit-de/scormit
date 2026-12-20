"""Stufe 4: Aufgabenblöcke über die API, Hinweise der Prüfung (4.5)."""
from __future__ import annotations

from .test_stufe2 import _course

CHOICE = {"mode": "single", "question": "2 + 2?", "points": 1, "options": [
    {"id": "a", "text": "4", "correct": True}, {"id": "b", "text": "5", "correct": False}]}
GAPS = {"mode": "select", "points": 2, "scoring": "perGap",
        "segments": ["Hauptstadt: ", {"gap": "g1", "answers": ["Berlin"]}, "."]}


def _add(client, cid, lid, type_, data, **extra):
    return client.post(f"/api/v1/courses/{cid}/lessons/{lid}/blocks", json={"type": type_, "data": data, **extra})


def _codes(client, cid):
    return {p["code"]: p for p in client.post(f"/api/v1/courses/{cid}/validate").json()["data"]["problems"]}


def test_task_blocks_follow_schema(client, completed_setup):
    cid, lid = _course(client)
    assert _add(client, cid, lid, "choice", CHOICE).status_code == 201
    two_right = {**CHOICE, "options": [{**o, "correct": True} for o in CHOICE["options"]]}
    assert _add(client, cid, lid, "choice", two_right).json()["error"]["code"] == "BLOCK_INVALID"
    duplicate = {**CHOICE, "options": [CHOICE["options"][0], {**CHOICE["options"][1], "id": "a"}]}
    assert _add(client, cid, lid, "choice", duplicate).json()["error"]["code"] == "BLOCK_INVALID"
    tf_with_options = {**CHOICE, "mode": "truefalse", "answer": True}
    assert _add(client, cid, lid, "choice", tf_with_options).json()["error"]["code"] == "BLOCK_INVALID"
    assert _add(client, cid, lid, "gapfill", GAPS).status_code == 201
    no_gap = {**GAPS, "segments": ["nur Text"]}
    assert _add(client, cid, lid, "gapfill", no_gap).json()["error"]["code"] == "BLOCK_INVALID"


def test_validation_hints_for_tasks(client, completed_setup):
    cid, lid = _course(client)
    client.patch(f"/api/v1/courses/{cid}", json={
        "settings": {"navigation": "free", "completion": "allLessons", "passingScore": 60}})
    client.patch(f"/api/v1/courses/{cid}/lessons/{lid}", json={"gateAfter": True})
    _add(client, cid, lid, "choice", {**CHOICE, "points": 0})
    codes = _codes(client, cid)
    assert codes["PASSING_SCORE_WITHOUT_SCORED_BLOCKS"]["severity"] == "error"
    assert codes["GATE_WITHOUT_REQUIRED"]["severity"] == "warning"

    gap = _add(client, cid, lid, "gapfill", GAPS, requiresCompletion=True).json()["data"]["block"]
    codes = _codes(client, cid)
    assert "PASSING_SCORE_WITHOUT_SCORED_BLOCKS" not in codes
    assert "GATE_WITHOUT_REQUIRED" not in codes
    assert codes["GAPFILL_SELECT_NO_DISTRACTORS"]["blockId"] == gap["id"]

    with_wrong = {**GAPS, "segments": ["Hauptstadt: ", {"gap": "g1", "answers": ["Berlin"], "distractors": ["Bonn"]}, "."]}
    client.patch(f"/api/v1/courses/{cid}/blocks/{gap['id']}", json={"data": with_wrong})
    assert "GAPFILL_SELECT_NO_DISTRACTORS" not in _codes(client, cid)
