"""Tests für deploy/updater/scormit-updater.

Echtes git, jq und flock; docker/curl als Attrappen. Der Dienst ruft das echte
scripts/deploy.sh im Wegwerf-Stack auf.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from conftest import NEEDS_POSIX, REPO

pytestmark = [
    NEEDS_POSIX,
    pytest.mark.skipif(shutil.which("jq") is None or shutil.which("flock") is None,
                       reason="braucht jq und flock"),
]

RID = "3f6c1a52-9d4e-4b8e-a1f0-6c2b7e9d1a55"


def releases(s) -> dict:
    return json.loads((s.tmp / "queue" / "releases.json").read_text())


def status(s) -> dict:
    return json.loads((s.tmp / "queue" / "status.json").read_text())


def request(s, target: str, rid: str = RID) -> None:
    (s.tmp / "queue" / "request.json").write_text(json.dumps(
        {"format": 1, "request_id": rid, "target": target,
         "requested_at": "2026-12-20T12:00:00+00:00"}
    ))


@pytest.fixture
def u(s):
    (s.tmp / "queue").mkdir()
    s.release("v0.11.0")
    s.clone(at="v0.11.0")
    return s


def test_refresh_lists_newer_versions(u):
    u.release("v0.11.1")
    u.release("v0.12.0-rc1")                  # Vorabversion → fehlt bei stable
    u.release("v0.19.0", branch="nebenzweig")  # nicht auf main → fehlt
    p = u.updater("refresh")
    assert p.returncode == 0, p.stdout + p.stderr
    r = releases(u)
    assert r["instance"] == "inst" and r["channel"] == "stable" and r["current"] == "v0.11.0"
    assert [x["tag"] for x in r["releases"]] == ["v0.11.1"]
    rel = r["releases"][0]
    assert rel["allowed"] is True and rel["prerelease"] is False and rel["min_from"] is None
    assert "Fix in v0.11.1" in rel["notes"]


def test_refresh_rc_channel_newest_first(u):
    u.write_env(UPDATE_CHANNEL="rc")
    u.release("v0.11.1")
    u.release("v0.12.0-rc1")
    u.release("v0.12.0-rc2")
    assert u.updater("refresh").returncode == 0
    r = releases(u)
    assert [x["tag"] for x in r["releases"]] == ["v0.12.0-rc2", "v0.12.0-rc1", "v0.11.1"]
    assert r["releases"][0]["prerelease"] is True
    assert "Vorab v0.12.0-rc2" in r["releases"][0]["notes"]


def test_refresh_marks_step_and_pin(u):
    u.release("v0.12.0")
    u.release("v0.13.0", min_from="0.12.0")
    assert u.updater("refresh").returncode == 0
    by_tag = {x["tag"]: x for x in releases(u)["releases"]}
    assert by_tag["v0.12.0"]["allowed"] is True
    assert by_tag["v0.13.0"]["allowed"] is False
    assert by_tag["v0.13.0"]["blocked_reason"] == "step_required:v0.12.0"
    u.write_env(PINNED_VERSION="v0.11.0")
    assert u.updater("refresh").returncode == 0
    r = releases(u)
    assert r["pinned"] == "v0.11.0"
    assert all(x["allowed"] is False and x["blocked_reason"] == "pinned" for x in r["releases"])


def test_run_executes_request(u):
    u.release("v0.11.1")
    u.release("v0.11.2")
    request(u, "v0.11.1")
    p = u.updater("run")
    assert p.returncode == 0, p.stdout + p.stderr
    st = status(u)
    assert st["request_id"] == RID and st["state"] == "succeeded"
    assert st["from"] == "v0.11.0" and st["to"] == "v0.11.1" and st["backup"]
    assert u.head_tag() == "v0.11.1"
    assert not (u.tmp / "queue" / "request.json").exists()
    # Liste ist danach neu: nur noch v0.11.2.
    r = releases(u)
    assert r["current"] == "v0.11.1" and [x["tag"] for x in r["releases"]] == ["v0.11.2"]


@pytest.mark.parametrize("target", ["v0.19.0", "v0.10.9", "v0.12.0-rc1"])
def test_run_rejects_targets_outside_the_list(u, target):
    u.release("v0.11.1")
    u.release("v0.19.0", branch="nebenzweig")
    u.release("v0.12.0-rc1")
    request(u, target)
    assert u.updater("run").returncode == 0
    st = status(u)
    assert st["state"] == "rejected" and st["request_id"] == RID
    assert u.head_tag() == "v0.11.0"
    assert not u.backups.exists()


def test_run_rejects_step_with_hint(u):
    u.release("v0.12.0")
    u.release("v0.13.0", min_from="0.12.0")
    request(u, "v0.13.0")
    assert u.updater("run").returncode == 0
    st = status(u)
    assert st["state"] == "rejected" and "erst v0.12.0" in st["message"]


@pytest.mark.parametrize(
    "payload",
    [
        {"request_id": RID, "target": "v0.11.1;reboot"},
        {"request_id": "../../etc", "target": "v0.11.1"},
        {"target": "v0.11.1"},
        "kein json",
    ],
)
def test_run_rejects_malformed_requests(u, payload):
    u.release("v0.11.1")
    raw = payload if isinstance(payload, str) else json.dumps(payload)
    (u.tmp / "queue" / "request.json").write_text(raw)
    assert u.updater("run").returncode == 0
    assert status(u)["state"] == "rejected"
    assert u.head_tag() == "v0.11.0"
    assert not (u.tmp / "queue" / "request.json").exists()


def test_run_without_request_does_nothing(u):
    assert u.updater("run").returncode == 0
    assert not (u.tmp / "queue" / "status.json").exists()


def test_run_reports_rollback(u):
    u.release("v0.11.1")
    (u.state / "broken").write_text("0.11.1")
    request(u, "v0.11.1")
    assert u.updater("run").returncode == 0
    st = status(u)
    assert st["state"] == "rolled_back" and "läuft wieder" in st["message"]
    assert "[deploy] RESULT" in st["log_tail"]
    assert u.head_tag() == "v0.11.0"


def test_auto_respects_switch_and_step(u):
    u.release("v0.12.0")
    u.release("v0.13.0", min_from="0.12.0")
    assert u.updater("auto").returncode == 0
    assert u.head_tag() == "v0.11.0"          # AUTO_UPDATE=0
    u.write_conf(AUTO_UPDATE="1")
    assert u.updater("auto").returncode == 0
    assert u.head_tag() == "v0.12.0"          # erst der Zwischenstopp
    assert status(u)["request_id"].startswith("auto-")
    assert u.updater("auto").returncode == 0
    assert u.head_tag() == "v0.13.0"


def test_units_and_install_script_name_the_same_paths():
    """Units, Skript und install.sh müssen dieselben Namen und Pfade nennen."""
    base = REPO / "deploy" / "updater"
    units = sorted(p.name for p in (base / "systemd").iterdir())
    assert units == [
        "scormit-updater-auto@.service", "scormit-updater-auto@.timer",
        "scormit-updater-refresh@.service", "scormit-updater-refresh@.timer",
        "scormit-updater@.path", "scormit-updater@.service",
    ]
    install = (base / "install.sh").read_text(encoding="utf-8")
    for name in units:
        text = (base / "systemd" / name).read_text(encoding="utf-8")
        if name.endswith(".service"):
            assert "User=scormupd" in text and "/usr/local/bin/scormit-updater %i" in text
            assert "NoNewPrivileges=yes" in text and "ProtectSystem=strict" in text
    path_unit = (base / "systemd" / "scormit-updater@.path").read_text(encoding="utf-8")
    assert "/var/lib/scormit-updater/%i/queue/request.json" in path_unit
    assert "HOME_DIR=/var/lib/scormit-updater" in install and "QUEUE_DIR=$STATE_DIR/queue" in install
    assert Path(base / "scormit-updater").read_text(encoding="utf-8").count("/var/lib/scormit-updater/$INSTANCE") == 1
