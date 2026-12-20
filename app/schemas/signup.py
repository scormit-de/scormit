"""Schemata für Einladungscodes (ADR 0006)."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field


class SignupInviteIn(BaseModel):
    kind: Literal["batch", "pool"]
    label: str = Field(..., min_length=1, max_length=120)
    # Stapel: Zahl der Codes. Kontingent-Code: Zahl der Registrierungen.
    count: int = Field(..., ge=1, le=200)
    expires_at: datetime | None = None


class SignupCodeOut(BaseModel):
    id: int
    prefix: str
    max_uses: int
    used_count: int
    status: str
    # Nur für den Admin: Klartext-Link zum Einlösen (aus ``token_enc``).
    url: str | None = None


class SignupAccountOut(BaseModel):
    id: int
    display_name: str
    has_credentials: bool
    is_active: bool
    created_at: datetime


class SignupInviteOut(BaseModel):
    id: int
    kind: str
    label: str
    expires_at: datetime | None
    created_at: datetime
    revoked_at: datetime | None
    status: str
    used: int
    capacity: int


class SignupInviteDetail(SignupInviteOut):
    codes: list[SignupCodeOut]
    accounts: list[SignupAccountOut]


class CredentialsIn(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=10, max_length=200)
    password_repeat: str = Field(..., min_length=1, max_length=200)
