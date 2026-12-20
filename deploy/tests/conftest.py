"""Gemeinsame Fixtures für die Tests von scripts/deploy.sh.

Wegwerf-Repo (origin + Arbeitskopie) mit Versions-Tags, Klon als
Stack-Verzeichnis, Attrappen für docker/curl/sleep aus ``fakebin/``.
"""
from __future__ import annotations

import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
FAKEBIN = Path(__file__).resolve().parent / "fakebin"
EMAIL = "release@example.org"
SCRIPTS = ("deploy.sh", "lib-env.sh", "lib-versions.sh", "backup.sh", "changelog-section.sh")

NEEDS_POSIX = pytest.mark.skipif(
    shutil.which("sh") is None or os.name == "nt",
    reason="braucht POSIX-sh",
)


def run(*args, cwd, env=None, check=True):
    return subprocess.run(
        args, cwd=cwd, env=env, check=check, text=True, capture_output=True
    )


def seed_repo(work: Path, min_from=None) -> None:
    """Die echten Skripte und deploy/upgrade.json in ein Wegwerf-Repo legen."""
    (work / "scripts").mkdir(exist_ok=True)
    for name in SCRIPTS:
        shutil.copy(REPO / "scripts" / name, work / "scripts" / name)
    (work / "deploy").mkdir(exist_ok=True)
    mf = "null" if min_from is None else f'"{min_from}"'
    (work / "deploy" / "upgrade.json").write_text(f'{{"min_from": {mf}, "reason": null}}\n')


class Stack:
    """Origin-Repo, Klon als Stack-Verzeichnis und Attrappen."""

    def __init__(self, tmp: Path):
        self.tmp = tmp
        self.origin = tmp / "origin.git"
        self.work = tmp / "work"
        self.stack = tmp / "stack"
        self.state = tmp / "state"
        self.backups = tmp / "backups"
        self.state.mkdir()
        for f in FAKEBIN.iterdir():
            f.chmod(f.stat().st_mode | stat.S_IEXEC)
        self.settings: dict[str, str] = {}
        self.conf: dict[str, str] = {}

        run("git", "init", "-q", "--bare", "-b", "main", str(self.origin), cwd=tmp)
        run("git", "init", "-q", "-b", "main", str(self.work), cwd=tmp)
        self.git("config", "user.email", EMAIL)
        self.git("config", "user.name", "Release")
        seed_repo(self.work)
        (self.work / "app.txt").write_text("0\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "start")
        self.git("remote", "add", "origin", str(self.origin))
        self.git("push", "-q", "origin", "main")

    # --- Hilfen -------------------------------------------------------------

    def git(self, *args):
        return run("git", *args, cwd=self.work)

    def write_env(self, **kw):
        """Einstellungen der Instanz in der .env (nicht eingecheckt)."""
        self.settings.update(kw)
        values = {
            "COMPOSE_PROJECT_NAME": "inst",
            "APP_PORT": "8000",
            "APP_BIND": "0.0.0.0",
            "BACKUP_DIR": str(self.backups),
            "HEALTH_TIMEOUT": "6",
        }
        values.update(self.settings)
        (self.stack / ".env").write_text("".join(f"{k}={v}\n" for k, v in values.items()))

    def release(self, tag: str, *, min_from=None, branch=None, annotated=True):
        """Commit auf main (oder einem Zweig), Tag setzen, pushen."""
        if branch:
            self.git("checkout", "-q", "-B", branch)
        seed_repo(self.work, min_from)
        (self.work / "app.txt").write_text(tag + "\n")
        version = tag[1:]
        if "-rc" in version:
            log = f"## [Unreleased]\n\n### Neu\n\n- Vorab {tag}\n"
        else:
            log = f"## [Unreleased]\n\n## [{version}] — 2026-12-20\n\n### Behoben\n\n- Fix in {tag}\n"
        (self.work / "CHANGELOG.md").write_text(log, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", f"release {tag}")
        if annotated:
            self.git("tag", "-a", tag, "-m", tag)
        else:
            self.git("tag", tag)
        self.git("push", "-q", "origin", "HEAD:" + (branch or "main"), tag)
        if branch:
            self.git("checkout", "-q", "main")

    def commit(self, message="main ohne tag"):
        """Commit auf main ohne Tag."""
        (self.work / "more.txt").write_text(message + "\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)
        self.git("push", "-q", "origin", "main")

    def clone(self, at: str | None = None):
        run("git", "clone", "-q", str(self.origin), str(self.stack), cwd=self.tmp)
        if at:
            run("git", "-c", "advice.detachedHead=false", "checkout", "-q", "--detach", at, cwd=self.stack)
        self.write_env()

    def env(self) -> dict:
        env = dict(os.environ)
        env.update(PATH=f"{FAKEBIN}:{env['PATH']}", FAKE_STATE=str(self.state), HOME=str(self.tmp))
        return env

    def deploy(self, *args):
        return run("sh", "scripts/deploy.sh", *args, cwd=self.stack, env=self.env(), check=False)

    def write_conf(self, **kw):
        """Konfiguration des Update-Dienstes (sonst /etc/scormit-updater/<instanz>.conf)."""
        self.conf.update(kw)
        values = {
            "STACK_DIR": str(self.stack),
            "STATE_DIR": str(self.tmp / "updater-state"),
            "QUEUE_DIR": str(self.tmp / "queue"),
        }
        values.update(self.conf)
        (self.tmp / "inst.conf").write_text("".join(f'{k}="{v}"\n' for k, v in values.items()))

    def updater(self, cmd: str):
        self.write_conf()
        lib = self.tmp / "updater-lib"
        lib.mkdir(exist_ok=True)
        for name in ("lib-versions.sh", "changelog-section.sh"):
            shutil.copy(REPO / "scripts" / name, lib / name)
        env = self.env()
        env.update(SCORMIT_UPDATER_LIB=str(lib), SCORMIT_UPDATER_CONF=str(self.tmp / "inst.conf"))
        return run(
            "sh", str(REPO / "deploy" / "updater" / "scormit-updater"), "inst", cmd,
            cwd=self.tmp, env=env, check=False,
        )

    def head(self) -> str:
        return run("git", "rev-parse", "HEAD", cwd=self.stack).stdout.strip()

    def head_tag(self) -> str:
        return run("git", "describe", "--tags", "--exact-match", "HEAD", cwd=self.stack, check=False).stdout.strip()

    def running(self) -> str:
        return (self.state / "running_version").read_text().strip()

    def result(self, proc) -> dict:
        line = [l for l in proc.stdout.splitlines() if l.startswith("[deploy] RESULT")][-1]
        head, _, message = line.partition(" message=")
        out = dict(p.split("=", 1) for p in head.split()[2:])
        out["message"] = message
        return out


@pytest.fixture
def s(tmp_path) -> Stack:
    st = Stack(tmp_path)
    (st.state / "db_running").write_text("1")
    (st.state / "alembic").write_text("rev-1\n")
    return st
