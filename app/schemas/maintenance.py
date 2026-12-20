"""Pydantic-Schemata für den Wartungs-Banner."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, model_validator


class MaintenanceBannerIn(BaseModel):
    """Admin-Update für den globalen In-App-Banner.

    Leerer ``text`` deaktiviert den Banner (auch wenn Start/End gesetzt sind).
    Bei nicht-leerem Text müssen Start- und End-Zeit gesetzt sein und
    ``start_at < end_at`` gelten.
    """

    text: str = Field(default="", max_length=500)
    start_at: datetime | None = None
    end_at: datetime | None = None

    @model_validator(mode="after")
    def _check_window(self) -> "MaintenanceBannerIn":
        if self.text.strip():
            if self.start_at is None or self.end_at is None:
                raise ValueError(
                    "Bei nicht-leerem Text sind Start- und End-Zeit Pflicht."
                )
            if self.start_at >= self.end_at:
                raise ValueError("Start muss vor Ende liegen.")
        return self


class MaintenanceBannerOut(BaseModel):
    """Aktueller Banner-State + serverberechnetes Aktiv-Flag."""

    text: str
    start_at: datetime | None
    end_at: datetime | None
    active_now: bool
