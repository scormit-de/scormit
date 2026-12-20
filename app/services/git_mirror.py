"""Git-Spiegel der Kursversionen (ADR 0003, Stufe 2.7).

Die Datenbank ist die Quelle der Wahrheit, Git nur Spiegel:

- Jede Version ohne ``git_commit`` wird nacheinander committet:
  ``courses/<id>/course.json`` und ``courses/<id>/VERSION``.
- Autor = die Person, die die Version angelegt hat; Committer = die Instanz.
- Schlägt etwas fehl, bleibt ``git_commit`` leer und der nächste Lauf holt es
  nach (Hintergrundaufgabe nach jeder Version plus Scheduler-Job).
- ``git`` läuft nur mit festen Argumentlisten (kein Shell-String).
- Medien liegen nicht im Git, nur ihre Hashes im JSON.

Push (Stufe 8, F10): Ist ``git_remote_url`` (https) gesetzt, geht der Spiegel nach
jedem Lauf mit neuen Commits – und nach einem gescheiterten Push beim nächsten Lauf –
an das Remote (z. B. die eigene Gitea). Der Zugangs-Token (``git_remote_token``,
verschlüsselt) gelangt nur über die Prozessumgebung als ``http.extraHeader`` in
``git``, nie in die Kommandozeile, die Remote-Adresse oder ein Log. Das Ergebnis
steht in ``git_push_status`` (Admin-Einstellungen).
"""
from __future__ import annotations

import base64
import json
import logging
import os
import subprocess
import threading
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import SessionLocal
from ..models import CourseVersion, User
from . import h5p as h5p_service
from . import h5p_client
from . import settings as settings_service

log = logging.getLogger(__name__)

_LOCK = threading.Lock()
COMMITTER_NAME = "Scormit"
COMMITTER_EMAIL = "scormit@localhost"


def repo_dir() -> Path:
    return Path(os.environ.get("DATA_DIR", "/app/data")) / "git-mirror"


class GitError(RuntimeError):
    pass


def _git(repo: Path, *args: str, env: dict | None = None) -> str:
    full_env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(repo),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_TERMINAL_PROMPT": "0",
        "LC_ALL": "C",
        **(env or {}),
    }
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True, text=True, timeout=60, env=full_env, check=False,
    )
    if proc.returncode != 0:
        raise GitError(f"git {args[0]}: {proc.stderr.strip()[:500]}")
    return proc.stdout.strip()


def ensure_repo(repo: Path) -> None:
    if (repo / ".git").is_dir():
        return
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "commit.gpgsign", "false")


@contextmanager
def _file_lock(repo: Path):
    """Ein Lauf zur Zeit, auch über mehrere Worker-Prozesse."""
    with _LOCK:
        try:
            import fcntl
        except ImportError:  # pragma: no cover — nur Linux im Container
            yield
            return
        lock_path = repo.parent / ".git-mirror.lock"
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        with open(lock_path, "w") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(fh, fcntl.LOCK_UN)


def _author(db: Session, user_id: int | None) -> tuple[str, str]:
    user = db.get(User, user_id) if user_id else None
    if user is None:
        return COMMITTER_NAME, COMMITTER_EMAIL
    name = f"{user.first_name} {user.last_name}".strip() or user.email
    return name, user.email


def _commit_version(db: Session, repo: Path, version: CourseVersion) -> str:
    folder = repo / "courses" / str(version.course_id)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "course.json").write_text(
        json.dumps(version.snapshot, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    h5p_dir = folder / "h5p"
    ids = h5p_service.content_ids(version.snapshot) if h5p_client.configured() else set()
    for cid in sorted(ids):
        try:
            params = h5p_client.get_content(cid)
        except (h5p_client.H5PUnavailable, h5p_client.H5PError) as exc:
            raise GitError(f"H5P-Inhalt {cid}: {exc}") from exc
        h5p_dir.mkdir(exist_ok=True)
        (h5p_dir / f"{cid}.json").write_text(
            json.dumps({"library": params["library"], "title": params["title"], "params": params["params"]},
                       ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    note = (version.note or "").replace("\r", "").strip()
    (folder / "VERSION").write_text(f"{version.number}\n{note}\n", encoding="utf-8")
    rel = f"courses/{version.course_id}"
    _git(repo, "add", "--", rel)
    name, email = _author(db, version.created_by)
    title = str(version.snapshot.get("title", ""))[:120]
    message = f"{title}: Version {version.number}"
    if note:
        message += f"\n\n{note}"
    _git(
        repo, "commit", "-q", "--allow-empty", "-m", message,
        env={
            "GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": email,
            "GIT_COMMITTER_NAME": COMMITTER_NAME, "GIT_COMMITTER_EMAIL": COMMITTER_EMAIL,
        },
    )
    return _git(repo, "rev-parse", "HEAD")


def _redact(text: str, secret: str | None) -> str:
    return text.replace(secret, "***") if secret else text


def push_to(repo: Path, url: str, token: str | None = None) -> None:
    """Spiegel nach ``url`` schieben (``main``). Wirft ``GitError``."""
    env = {"GIT_CONFIG_COUNT": "0"}
    if token:
        basic = base64.b64encode(f"scormit:{token}".encode()).decode()
        env = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "http.extraHeader",
               "GIT_CONFIG_VALUE_0": f"Authorization: Basic {basic}"}
    try:
        _git(repo, "push", "--quiet", url, "HEAD:refs/heads/main", env=env)
    except GitError as exc:
        raise GitError(_redact(str(exc), token)) from None


def _push_if_needed(db: Session, repo: Path, new_commits: int) -> None:
    url = str(settings_service.get_scalar(db, "git_remote_url", "") or "").strip()
    if not url:
        return
    last = settings_service.get(db, "git_push_status", {}) or {}
    if new_commits == 0 and last.get("ok"):
        return
    if not url.startswith("https://"):
        status = {"ok": False, "message": "Die Remote-Adresse muss mit https:// beginnen."}
    else:
        token = str(settings_service.get_scalar(db, "git_remote_token", "") or "").strip() or None
        try:
            if not (repo / ".git").is_dir() or not _git(repo, "rev-parse", "--verify", "-q", "HEAD"):
                return
            push_to(repo, url, token)
            status = {"ok": True, "message": "Übertragen."}
        except (GitError, OSError, subprocess.SubprocessError) as exc:
            log.warning("Git-Spiegel: Push fehlgeschlagen (%s), nächster Versuch beim nächsten Lauf", exc)
            status = {"ok": False, "message": str(exc)[:300]}
    from datetime import datetime, timezone
    status["at"] = datetime.now(timezone.utc).isoformat()
    settings_service.set_value(db, "git_push_status", status)
    db.commit()


def sync_pending(db: Session, repo: Path | None = None) -> int:
    """Alle Versionen ohne Commit spiegeln. Gibt die Anzahl neuer Commits zurück.

    Bricht beim ersten Fehler ab (Reihenfolge der Commits bleibt so erhalten).
    """
    if not settings_service.get_scalar(db, "git_mirror_enabled", True):
        return 0
    repo = repo or repo_dir()
    done = 0
    with _file_lock(repo):
        try:
            ensure_repo(repo)
            pending = db.execute(
                select(CourseVersion).where(CourseVersion.git_commit.is_(None)).order_by(CourseVersion.id)
            ).scalars().all()
            for version in pending:
                version.git_commit = _commit_version(db, repo, version)
                db.commit()
                done += 1
        except (GitError, OSError, subprocess.SubprocessError) as exc:
            db.rollback()
            log.warning("Git-Spiegel: %s (wird beim nächsten Lauf nachgeholt)", exc)
        _push_if_needed(db, repo, done)
    return done


def run_sync() -> int:
    """Einstieg für Hintergrundaufgabe und Scheduler (eigene DB-Sitzung)."""
    try:
        with SessionLocal() as db:
            return sync_pending(db)
    except Exception:  # noqa: BLE001 — Spiegel darf nie den Prozess stören
        log.exception("Git-Spiegel: unerwarteter Fehler")
        return 0
