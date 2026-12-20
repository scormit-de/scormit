"""App-Version und Build-Stand.

``APP_VERSION`` kommt aus dem Build-Argument gleichen Namens (Git-Tag
``v0.1.0`` → ``0.1.0``). Ohne Tag gilt ``DEV_VERSION``.
``GIT_COMMIT`` setzt der Build ebenso; ohne Build-Argument steht dort ``unknown``.
"""
from __future__ import annotations

import os

from sqlalchemy import text
from sqlalchemy.orm import Session

DEV_VERSION = "0.1.0-dev"


def _app_version() -> str:
    value = (os.environ.get("APP_VERSION") or "").strip()
    if value.startswith("v"):
        value = value[1:]
    return value or DEV_VERSION


APP_VERSION = _app_version()


def git_commit() -> str:
    """Kurzer Commit-Hash des laufenden Images oder ``unknown``."""
    value = (os.environ.get("GIT_COMMIT") or "").strip()
    return value[:12] if value else "unknown"


def alembic_revision(db: Session) -> str | None:
    """Aktuelle Migrations-Revision aus der Datenbank."""
    try:
        return db.execute(text("SELECT version_num FROM alembic_version")).scalar()
    except Exception:  # noqa: BLE001 — Tabelle fehlt nur vor der ersten Migration
        db.rollback()
        return None


def info(db: Session | None = None) -> dict:
    out = {"version": APP_VERSION, "commit": git_commit()}
    if db is not None:
        out["alembic_revision"] = alembic_revision(db)
    return out
