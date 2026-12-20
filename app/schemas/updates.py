"""Schemata für Updates aus dem Admin-Bereich (``routers/updates.py``)."""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class UpdateCreateIn(BaseModel):
    target: str = Field(min_length=2, max_length=40, description="Version, z. B. v0.11.1")
    code: str = Field(default="", max_length=20, description="Frischer Code aus der Authenticator-App")


class ReleaseOut(BaseModel):
    tag: str
    version: str
    date: str | None = None
    prerelease: bool
    min_from: str | None = None
    allowed: bool
    blocked_reason: str | None = None
    blocked_message: str | None = None
    notes: str = ""


class UpdateOut(BaseModel):
    uuid: str
    kind: str
    target: str
    from_version: str | None = None
    status: str
    message: str | None = None
    backup: str | None = None
    requested_by: str | None = None
    requested_at: datetime
    finished_at: datetime | None = None
    log_tail: str | None = None


class UpdatesOverviewOut(BaseModel):
    version: str
    commit: str
    updater_installed: bool
    updater_hint: str | None = None
    channel: str | None = None
    pinned: str | None = None
    checked_at: str | None = None
    mfa_ready: bool
    releases: list[ReleaseOut]
    active: UpdateOut | None = None
    history: list[UpdateOut]
