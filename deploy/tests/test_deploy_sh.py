"""Tests für scripts/deploy.sh.

Läuft mit echtem ``git`` gegen ein Wegwerf-Repo mit Versions-Tags; ``docker``,
``curl`` und ``sleep`` sind Attrappen aus ``fakebin/``. Fixtures in
``conftest.py``. Braucht POSIX-sh, läuft also in CI und im Test-Container.
"""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from conftest import NEEDS_POSIX, run, seed_repo

pytestmark = NEEDS_POSIX


# --- Versionen ------------------------------------------------------------------


def test_newer_tag_is_deployed(s):
    s.release("v0.11.0")
    s.clone(at="v0.11.0")
    s.release("v0.11.1")
    p = s.deploy("v0.11.1")
    assert p.returncode == 0, p.stdout + p.stderr
    r = s.result(p)
    assert r["state"] == "succeeded" and r["from"] == "v0.11.0" and r["to"] == "v0.11.1"
    assert s.head_tag() == "v0.11.1"
    assert s.running() == "0.11.1"
    backup = Path(r["backup"])
    assert backup.is_dir() and backup.parent == s.backups / "inst"
    assert (backup / "db.sql.gz").exists()


def test_intermediate_versions_may_be_skipped(s):
    s.release("v0.11.0")
    s.clone(at="v0.11.0")
    s.release("v0.11.1")
    s.release("v0.11.2")
    s.release("v0.11.3")
    p = s.deploy("v0.11.2")
    assert p.returncode == 0 and s.head_tag() == "v0.11.2"


@pytest.mark.parametrize("annotated", [True, False], ids=["annotiert", "einfach"])
def test_plain_and_annotated_tags(s, annotated):
    s.release("v0.11.0")
    s.clone(at="v0.11.0")
    s.release("v0.11.1", annotated=annotated)
    p = s.deploy("v0.11.1")
    assert p.returncode == 0, p.stdout + p.stderr
    assert s.head_tag() == "v0.11.1"


def test_downgrade_rejected(s):
    s.release("v0.11.0")
    s.release("v0.11.1")
    s.clone(at="v0.11.1")
    p = s.deploy("v0.11.0")
    assert p.returncode == 2 and "Downgrade" in p.stderr
    assert s.head_tag() == "v0.11.1"
    assert not (s.state / "running_version").exists()


def test_same_version_needs_rebuild(s):
    s.release("v0.11.0")
    s.clone(at="v0.11.0")
    p = s.deploy("v0.11.0")
    assert p.returncode == 2 and "--rebuild" in p.stderr
    p = s.deploy("v0.11.0", "--rebuild")
    assert p.returncode == 0, p.stdout + p.stderr
    assert s.running() == "0.11.0"


def test_rc_needs_rc_channel(s):
    s.release("v0.11.0")
    s.clone(at="v0.11.0")
    s.release("v0.12.0-rc1")
    p = s.deploy("v0.12.0-rc1")
    assert p.returncode == 2 and "Vorabversion" in p.stderr
    s.write_env(UPDATE_CHANNEL="rc")
    p = s.deploy("v0.12.0-rc1")
    assert p.returncode == 0 and s.running() == "0.12.0-rc1"


def test_pinned_instance_rejected(s):
    s.release("v0.11.0")
    s.clone(at="v0.11.0")
    s.release("v0.12.0")
    s.write_env(PINNED_VERSION="v0.11.0")
    p = s.deploy("v0.12.0")
    assert p.returncode == 2 and "festgesetzt" in p.stderr
    p = s.deploy()  # alter Aufruf ohne Version ebenso
    assert p.returncode == 2 and "festgesetzt" in p.stderr
    p = s.deploy("v0.12.0", "--unpin")
    assert p.returncode == 0


def test_step_required(s):
    s.release("v0.11.0")
    s.clone(at="v0.11.0")
    s.release("v0.12.0")
    s.release("v0.13.0", min_from="0.12.0")
    p = s.deploy("v0.13.0")
    assert p.returncode == 2 and "Zwischenstopp nötig: erst v0.12.0" in p.stderr
    assert s.deploy("v0.12.0").returncode == 0
    assert s.deploy("v0.13.0").returncode == 0


def test_tag_off_main_rejected(s):
    s.release("v0.11.0")
    s.clone(at="v0.11.0")
    s.release("v0.11.1", branch="seitenzweig")
    p = s.deploy("v0.11.1")
    assert p.returncode == 2 and "nicht auf main" in p.stderr


@pytest.mark.parametrize("bad", ["v0.11", "v0.11.1;rm", "v0.11.1-beta", "v0.11.1 x"])
def test_bad_tag_names_rejected(s, bad):
    s.release("v0.11.0")
    s.clone(at="v0.11.0")
    p = s.deploy(bad)
    assert p.returncode == 2 and "Form" in p.stderr
    assert s.head_tag() == "v0.11.0"


def test_unknown_option_rejected(s):
    s.release("v0.11.0")
    s.clone(at="v0.11.0")
    p = s.deploy("--force")
    assert p.returncode == 2 and "Aufruf" in p.stderr


def test_local_changes_rejected(s):
    s.release("v0.11.0")
    s.clone(at="v0.11.0")
    s.release("v0.11.1")
    (s.stack / "app.txt").write_text("von Hand geändert\n")
    p = s.deploy("v0.11.1")
    assert p.returncode == 2 and "lokale Änderungen" in p.stderr
    assert s.head_tag() == "v0.11.0"


def test_from_untagged_main_to_first_tag(s):
    """Übergang: Die Instanz steht auf einem Commit ohne Tag."""
    s.release("v0.10.0")
    s.commit()
    s.clone()
    s.release("v0.11.0")
    p = s.deploy("v0.11.0")
    assert p.returncode == 0, p.stdout + p.stderr
    assert s.result(p)["from"] == "none"
    # Zurück auf v0.10.0 wäre ein Downgrade gegenüber dem Stand ohne Tag.
    p = s.deploy("v0.10.0")
    assert p.returncode == 2


# --- Sicherung und Rückweg -----------------------------------------------------


def test_failed_backup_changes_nothing(s):
    s.release("v0.11.0")
    s.clone(at="v0.11.0")
    s.release("v0.11.1")
    (s.state / "dump_fails").write_text("1")
    p = s.deploy("v0.11.1")
    assert p.returncode == 2 and "Sicherung gescheitert" in p.stderr
    assert s.head_tag() == "v0.11.0"
    assert not (s.state / "running_version").exists()


def test_first_start_without_database_skips_backup(s):
    (s.state / "db_running").unlink()
    s.release("v0.11.0")
    s.clone(at="v0.11.0")
    p = s.deploy("--rebuild")
    assert p.returncode == 0, p.stdout + p.stderr
    assert s.result(p)["backup"] == "(keine)"
    assert not s.backups.exists()


def test_failed_start_without_migration_rolls_back(s):
    s.release("v0.11.0")
    s.clone(at="v0.11.0")
    s.release("v0.11.1")
    (s.state / "broken").write_text("0.11.1")
    p = s.deploy("v0.11.1")
    assert p.returncode == 3, p.stdout + p.stderr
    assert s.result(p)["state"] == "rolled_back"
    assert s.head_tag() == "v0.11.0"
    assert s.running() == "0.11.0"


def test_failed_start_after_migration_no_rollback(s):
    s.release("v0.11.0")
    s.clone(at="v0.11.0")
    s.release("v0.11.1")
    (s.state / "broken").write_text("0.11.1")
    (s.state / "migrate_on").write_text("0.11.1")
    p = s.deploy("v0.11.1")
    assert p.returncode == 1
    r = s.result(p)
    assert r["state"] == "failed" and "Sicherung" in r["message"]
    assert Path(r["backup"]).is_dir()
    assert s.head_tag() == "v0.11.1"


def test_health_check_waits_for_the_new_version(s):
    """Antwortet noch der alte Stand, gilt der Start nicht als gelungen."""
    s.release("v0.11.0")
    s.clone(at="v0.11.0")
    s.release("v0.11.1")
    docker = s.tmp / "bin" / "docker"
    docker.parent.mkdir()
    # Attrappe, deren `up` nichts startet: /healthz meldet weiter 0.11.0.
    docker.write_text('#!/bin/sh\ncase "$*" in *" up "*|*" up") exit 0 ;; esac\nexec "$REAL_FAKE" "$@"\n')
    docker.chmod(0o755)
    (s.state / "running_version").write_text("0.11.0\n")
    env = s.env()
    env["REAL_FAKE"] = str(Path(__file__).parent / "fakebin" / "docker")
    env["PATH"] = f"{docker.parent}:{env['PATH']}"
    p = run("sh", "scripts/deploy.sh", "v0.11.1", cwd=s.stack, env=env, check=False)
    assert p.returncode == 3, p.stdout + p.stderr
    assert s.head_tag() == "v0.11.0"


# --- Übergang: ohne Version ------------------------------------------------------


def test_without_version_takes_main_with_warning(s):
    s.release("v0.11.0")
    s.clone(at="v0.11.0")
    s.commit("neuer Stand")
    p = s.deploy()
    assert p.returncode == 0, p.stdout + p.stderr
    assert "WARNUNG" in p.stdout and "origin/main" in p.stdout
    assert s.head() == run("git", "rev-parse", "origin/main", cwd=s.stack).stdout.strip()
    assert s.running().startswith("0.11.0-1-g")


def test_without_version_and_nothing_new(s):
    s.release("v0.11.0")
    s.clone(at="v0.11.0")
    p = s.deploy()
    assert p.returncode == 0 and "Schon auf v0.11.0" in p.stdout
    assert s.result(p)["state"] == "unchanged"
    assert not (s.state / "running_version").exists()


def test_arbitrary_ref_is_deployed_without_version_checks(s):
    s.release("v0.11.0")
    s.commit("entwicklung")
    s.clone(at="v0.11.0")
    sha = run("git", "rev-parse", "origin/main", cwd=s.stack).stdout.strip()
    p = s.deploy(sha)
    assert p.returncode == 0, p.stdout + p.stderr
    assert "ohne Versionsprüfung" in p.stdout
    assert s.head() == sha


def test_unknown_ref_rejected(s):
    s.release("v0.11.0")
    s.clone(at="v0.11.0")
    p = s.deploy("gibt-es-nicht")
    assert p.returncode == 2 and "gibt es nicht" in p.stderr


# --- Umzug auf ein Repo mit eigener Historie (--umzug) -------------------------


def _new_origin(s, *tags, min_from=None):
    """Zweites Origin mit frischer Historie (kein gemeinsamer Commit)."""
    origin = s.tmp / "neu.git"
    work = s.tmp / "neu-work"
    run("git", "init", "-q", "--bare", "-b", "main", str(origin), cwd=s.tmp)
    run("git", "init", "-q", "-b", "main", str(work), cwd=s.tmp)
    run("git", "config", "user.email", "release@example.org", cwd=work)
    run("git", "config", "user.name", "Release", cwd=work)
    seed_repo(work, min_from)
    for tag in tags:
        (work / "app.txt").write_text(tag + "\n")
        (work / "CHANGELOG.md").write_text(
            f"## [Unreleased]\n\n## [{tag[1:]}] — 2026-12-20\n\n- {tag}\n", encoding="utf-8"
        )
        run("git", "add", "-A", cwd=work)
        run("git", "commit", "-q", "-m", f"Scormit {tag[1:]}", cwd=work)
        run("git", "tag", "-a", tag, "-m", tag, cwd=work)
    run("git", "remote", "add", "origin", str(origin), cwd=work)
    run("git", "push", "-q", "origin", "main", "--tags", cwd=work)
    run("git", "remote", "set-url", "origin", str(origin), cwd=s.stack)
    return origin


def test_umzug_moves_to_unrelated_history(s):
    s.release("v0.11.0")
    s.clone(at="v0.11.0")
    old = s.head()
    _new_origin(s, "v0.12.0")
    p = s.deploy("v0.12.0", "--umzug")
    assert p.returncode == 0, p.stdout + p.stderr
    r = s.result(p)
    assert r["state"] == "succeeded" and r["from"] == "v0.11.0" and r["to"] == "v0.12.0"
    assert s.head_tag() == "v0.12.0"
    assert s.running() == "0.12.0"
    assert run("git", "rev-parse", "umzug-alt", cwd=s.stack).stdout.strip() == old
    assert Path(r["backup"]).is_dir()


def test_unrelated_history_without_umzug_rejected(s):
    s.release("v0.11.0")
    s.clone(at="v0.11.0")
    _new_origin(s, "v0.12.0")
    p = s.deploy("v0.12.0")
    assert p.returncode == 2 and "kein Downgrade" in p.stderr
    assert not (s.state / "running_version").exists()


def test_umzug_rejected_when_history_is_connected(s):
    s.release("v0.11.0")
    s.clone(at="v0.11.0")
    s.release("v0.12.0")
    p = s.deploy("v0.12.0", "--umzug")
    assert p.returncode == 2 and "eigener Historie" in p.stderr
    assert s.head_tag() == "v0.11.0"


def test_umzug_cannot_downgrade(s):
    s.release("v0.11.0")
    s.clone(at="v0.11.0")
    # Ein abgelehnter Versuch hat die Tags schon vom neuen Repo geholt; danach
    # steht auf HEAD kein Tag mehr, und die Version kommt aus /healthz.
    (s.state / "running_version").write_text("0.11.0\n")
    _new_origin(s, "v0.10.0", "v0.11.0")
    for tag in ("v0.10.0", "v0.11.0"):
        p = s.deploy(tag, "--umzug")
        assert p.returncode == 2 and "nicht neuer" in p.stderr, tag


def test_umzug_respects_step(s):
    s.release("v0.11.0")
    s.clone(at="v0.11.0")
    _new_origin(s, "v0.12.0", min_from="0.11.5")
    p = s.deploy("v0.12.0", "--umzug")
    assert p.returncode == 2 and "Zwischenstopp nötig: erst v0.11.5" in p.stderr


def test_umzug_respects_pin_and_channel(s):
    s.release("v0.11.0")
    s.clone(at="v0.11.0")
    (s.state / "running_version").write_text("0.11.0\n")
    _new_origin(s, "v0.12.0-rc1", "v0.12.0")
    p = s.deploy("v0.12.0-rc1", "--umzug")
    assert p.returncode == 2 and "Vorabversion" in p.stderr
    s.write_env(PINNED_VERSION="v0.11.0")
    p = s.deploy("v0.12.0", "--umzug")
    assert p.returncode == 2 and "festgesetzt" in p.stderr


def test_umzug_needs_target(s):
    s.release("v0.11.0")
    s.clone(at="v0.11.0")
    p = s.deploy("--umzug")
    assert p.returncode == 2 and "Zielversion" in p.stderr


def test_umzug_needs_a_known_running_version(s):
    """Stand ohne Tag, /healthz nennt nur einen Commit: erst eine Version ausrollen."""
    s.release("v0.11.0")
    s.commit()
    s.clone()
    (s.state / "running_version").write_text("9d9b2ec\n")
    _new_origin(s, "v0.12.0")
    p = s.deploy("v0.12.0", "--umzug")
    assert p.returncode == 2 and "laufende Version unbekannt" in p.stderr


def test_umzug_reads_running_version_from_healthz_without_tag(s):
    s.release("v0.11.0")
    s.clone()
    run("git", "-c", "advice.detachedHead=false", "checkout", "-q", "--detach", "HEAD~1", cwd=s.stack)
    (s.state / "running_version").write_text("0.11.0\n")
    _new_origin(s, "v0.12.0")
    p = s.deploy("v0.12.0", "--umzug")
    assert p.returncode == 0, p.stdout + p.stderr
    assert s.result(p)["from"] == "v0.11.0"


def test_umzug_failed_start_rolls_back_to_old_commit(s):
    s.release("v0.11.0")
    s.clone(at="v0.11.0")
    old = s.head()
    _new_origin(s, "v0.12.0")
    (s.state / "broken").write_text("0.12.0")
    p = s.deploy("v0.12.0", "--umzug")
    assert p.returncode == 3, p.stdout + p.stderr
    assert s.result(p)["state"] == "rolled_back"
    assert s.head() == old
    assert s.running() == "0.11.0"


# --- Fertige Images (PULL_IMAGES, IMAGE_BASE) ----------------------------------


def test_images_are_built_by_default(s):
    s.release("v0.11.0")
    s.clone(at="v0.11.0")
    s.release("v0.11.1")
    assert s.deploy("v0.11.1").returncode == 0
    assert not (s.state / "pulls").exists()
    assert (s.state / "builds").read_text().strip() == "build v0.11.1"


def test_pull_uses_default_image_base(s):
    s.release("v0.11.0")
    s.clone(at="v0.11.0")
    s.release("v0.11.1")
    s.write_env(PULL_IMAGES="1")
    assert s.deploy("v0.11.1").returncode == 0
    assert (s.state / "pulls").read_text().strip() == (
        "pull ghcr.io/scormit-de/scormit ghcr.io/scormit-de/scormit-h5p v0.11.1"
    )
    assert not (s.state / "builds").exists()


def test_pull_uses_image_base_of_a_fork(s):
    s.release("v0.11.0")
    s.clone(at="v0.11.0")
    s.release("v0.11.1")
    s.write_env(PULL_IMAGES="1", IMAGE_BASE="ghcr.io/example/kurswerkstatt")
    assert s.deploy("v0.11.1").returncode == 0
    assert (s.state / "pulls").read_text().strip() == (
        "pull ghcr.io/example/kurswerkstatt ghcr.io/example/kurswerkstatt-h5p v0.11.1"
    )


def test_failed_pull_falls_back_to_building(s):
    s.release("v0.11.0")
    s.clone(at="v0.11.0")
    s.release("v0.11.1")
    s.write_env(PULL_IMAGES="1")
    (s.state / "pull_fails").write_text("1")
    p = s.deploy("v0.11.1")
    assert p.returncode == 0, p.stdout + p.stderr
    assert "baue aus dem Tag" in p.stdout
    assert (s.state / "builds").read_text().strip() == "build v0.11.1"
    assert s.running() == "0.11.1"


# --- Hilfsskripte ----------------------------------------------------------------


def test_changelog_section(tmp_path):
    log = tmp_path / "CHANGELOG.md"
    log.write_text(
        "# Changelog\n\n## [Unreleased]\n\n## [0.11.1] — 2026-12-21\n\n### Behoben\n\n- B\n\n"
        "## [0.11.0] — 2026-12-20\n\n- A\n",
        encoding="utf-8",
    )
    script = str(Path(__file__).resolve().parents[2] / "scripts" / "changelog-section.sh")
    p = run("sh", script, "0.11.1", str(log), cwd=tmp_path, check=False)
    assert p.returncode == 0 and "- B" in p.stdout and "- A" not in p.stdout
    assert run("sh", script, "Unreleased", str(log), cwd=tmp_path, check=False).returncode == 1
    assert run("sh", script, "0.9.9", str(log), cwd=tmp_path, check=False).returncode == 1


def test_repo_changelog_and_upgrade_file_are_well_formed():
    import json

    repo = Path(__file__).resolve().parents[2]
    data = json.loads((repo / "deploy" / "upgrade.json").read_text(encoding="utf-8"))
    assert set(data) <= {"min_from", "reason"}
    assert shutil.which("sh")
    # Direkt nach einem Release ist [Unreleased] leer; dann muss es den Abschnitt
    # der jüngsten Version geben (release.yml prüft denselben beim Tag).
    import re

    text = (repo / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "## [Unreleased]" in text
    versions = re.findall(r"^## \[(\d+\.\d+\.\d+)\] — \d{4}-\d{2}-\d{2}$", text, flags=re.M)
    unreleased = run("sh", "scripts/changelog-section.sh", "Unreleased", cwd=repo, check=False)
    assert unreleased.returncode == 0 or versions, "CHANGELOG.md hat weder Neues noch eine Version"
    for version in versions[:1]:
        p = run("sh", "scripts/changelog-section.sh", version, cwd=repo, check=False)
        assert p.returncode == 0, f"Abschnitt [{version}] ist leer"
