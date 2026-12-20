"""Schemata für User-Verwaltung (Admin + Self-Service)."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from .api_token import CallerTokenOut

Role = Literal["superadmin", "admin", "teacher"]


class UserOut(BaseModel):
    """Selbst-Stammdaten und Admin-Listenelemente.

    Login-Identifier ist die Email (siehe docs/adr/0002-email-as-username.md).
    ``display_name`` wird aus ``first_name`` + ``last_name`` gebildet und
    fällt auf Email zurück.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    # ``None`` nur bei selbst registrierten Konten ohne Zugangsdaten (ADR 0006).
    email: EmailStr | None = None
    first_name: str
    last_name: str
    display_name: str
    role: Role
    is_active: bool
    is_system: bool
    # True solange Invite-Link noch nicht eingelöst wurde. Wird aus
    # ``User.password_hash IS NULL`` abgeleitet (Property auf dem Model).
    # Das Frontend braucht das, weil ``password_hash`` aus Sicherheits-
    # gründen nicht im Output landet.
    is_pending: bool
    # Selbstregistrierung per Einladungscode (ADR 0006).
    has_credentials: bool = True
    is_credentialless: bool = False
    signup_code_id: int | None = None
    must_change_pw: bool
    # Eigener Wert; None = folgt der app-weiten Vorgabe (Migration 0030).
    theme_pref: str | None = None
    # IServ-Verknüpfung (HTMLShare ADR 0003). Die UUID selbst bleibt serverseitig —
    # das Frontend braucht nur zu wissen, *ob* und *seit wann*.
    is_iserv_linked: bool = False
    iserv_linked_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None = None


class AdminUserOut(UserOut):
    """Eintrag der Admin-Benutzerliste: zusätzlich der Zwei-Faktor-Stand.

    Das Secret und die Codes verlassen den Server nie; die Liste erfährt
    nur, *ob* eingerichtet und ob 2FA für das Konto Pflicht ist.
    """

    mfa_enabled: bool = False
    mfa_required: bool = False
    # Recht „Updates“ (nur Anzeige; gesetzt nur per CLI ``grant-updates``,
    # wirksam nur mit der Rolle ``admin``).
    can_update: bool = False


class MeOut(UserOut):
    """Antwort von ``GET /api/v1/me``: Profil plus aufrufender Token.

    ``token`` ist nur bei Bearer-Auth gesetzt, bei Cookie-Session ``null``.
    So kann ein externes Werkzeug vorab prüfen, was es darf, statt erst an
    einer 403 zu scheitern.
    """

    token: CallerTokenOut | None = None


class AdminUserCreate(BaseModel):
    """Admin legt neuen User an. Zwei Modi.

    Vor- und Nachname sind Pflicht, damit jeder User einen anzeigbaren
    Namen hat (siehe ADR 0002).
    """

    first_name: str = Field(..., min_length=1, max_length=80)
    last_name: str = Field(..., min_length=1, max_length=80)
    email: EmailStr
    role: Role = "teacher"
    mode: Literal["invite", "initial"] = "invite"
    # Nur für mode='initial' relevant — Klartext-Initial-Passwort.
    initial_password: str | None = Field(default=None, min_length=10, max_length=200)


class AdminUserUpdate(BaseModel):
    """Partial-Update auf einen User (alle Felder optional).

    ``first_name``/``last_name``/``email`` können vom Admin geändert werden
    (ADR 0002 — Email bleibt Admin-Recht). Email wird case-insensitive auf
    Duplikate geprüft.
    """

    first_name: str | None = Field(default=None, min_length=1, max_length=80)
    last_name: str | None = Field(default=None, min_length=1, max_length=80)
    email: EmailStr | None = None
    role: Role | None = None
    is_active: bool | None = None
    must_change_pw: bool | None = None
    # Zwei-Faktor-Pflicht nur für dieses Konto (Plan 2026-11-06-admin-2fa).
    mfa_required: bool | None = None


class InviteIssued(BaseModel):
    """Antwort beim Anlegen / Neusenden einer Einladung."""

    user: UserOut
    mail_sent: bool
    invite_link: str | None = None  # Fallback bei SMTP-Fehler
    expires_at: datetime


class ResetIssued(BaseModel):
    """Antwort beim Ausloesen eines Passwort-Resets."""

    mail_sent: bool
    reset_link: str | None = None
    # Konto ohne E-Mail (ADR 0006): Link als QR zum Abscannen (data:-URI).
    reset_qr: str | None = None
    expires_at: datetime


class ThemeIn(BaseModel):
    pref: Literal["light", "dark"]


class ProfileUpdate(BaseModel):
    """Self-Service-Update der eigenen Stammdaten.

    Nur first_name + last_name änderbar. Email bleibt Admin-Recht
    (ADR 0002), Rolle/Storage sind ebenfalls Admin-Felder.
    """

    first_name: str = Field(..., min_length=1, max_length=80)
    last_name: str = Field(..., min_length=1, max_length=80)
