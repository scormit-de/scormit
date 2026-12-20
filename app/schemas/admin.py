"""Admin-Endpunkt-Schemata."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class AdminStats(BaseModel):
    user_count: int
    course_count: int
    version_count: int


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    occurred_at: datetime
    actor_user_id: int | None
    action: str
    target_type: str | None
    target_id: int | None
    payload: dict[str, Any] | None = None
    ip: str | None = None


class AppSettingsOut(BaseModel):
    """Instanz-Einstellungen für Admin-UI und API.

    Geheimnisse (Mail-Passwort, IServ-Secret, Git-Zugang, Partner-Schlüssel)
    stehen nie im Klartext darin — nur, *ob* eines hinterlegt ist.
    """

    share_host: str
    app_name: str
    theme_color: str
    # Anmeldung
    iserv_enabled: bool
    iserv_issuer: str
    iserv_client_id: str
    iserv_client_secret_set: bool
    iserv_autocreate: bool
    iserv_teacher_markers: str
    iserv_configured: bool = False
    iserv_redirect_uri: str | None = None
    iserv_scopes: str | None = None
    local_login_enabled: bool
    signup_codes_enabled: bool
    admin_2fa_policy: str
    admin_2fa_window_minutes: int
    admin_2fa_self_ready: bool = False
    # Mail
    mail_configured: bool
    mail_host: str | None = None
    mail_port: int | None = None
    mail_user: str | None = None
    mail_from: str | None = None
    mail_security: str | None = None
    mail_starttls: bool = True
    mail_auth: bool = False
    user_token_invite_ttl_hours: int = 168
    user_token_reset_ttl_hours: int = 168
    api_token_default_ttl_days: int = 365
    setup_complete: bool = False
    # Rechtliches
    imprint_text: str
    privacy_text: str
    audit_retention_days: int
    # Funktionen
    api_tokens_enabled: bool
    admin_token_max_days: int
    mcp_enabled: bool
    h5p_enabled: bool
    h5p_available: bool  # H5P_SERVICE_TOKEN in der .env gesetzt
    h5p_allowed_types: list[str]
    export_formats: list[str]
    media_max_mb: int
    media_av_max_mb: int
    media_convert_enabled: bool
    backups_enabled: bool
    backup_auto_enabled: bool
    backup_max_mb: int
    backup_max_per_day: int
    backup_retention_days: int
    git_mirror_enabled: bool
    git_remote_url: str
    git_remote_token_set: bool
    git_push_status: dict | None = None
    htmlshare_url: str
    htmlshare_partner_key_set: bool


class AppSettingsUpdate(BaseModel):
    """Partial-Update: nur gesetzte Felder werden geschrieben (``PATCH``).

    Leere Strings bei Text- und Geheimnis-Feldern = unverändert lassen
    (Verhalten aus HTML-Share); ``mail_auth=false`` löscht die Mail-Zugangsdaten.
    """

    model_config = ConfigDict(extra="forbid")

    share_host: str | None = Field(default=None, max_length=200)
    confirm_host_mismatch: bool = False
    app_name: str | None = Field(default=None, max_length=80)
    theme_color: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    iserv_enabled: bool | None = None
    iserv_issuer: str | None = Field(default=None, max_length=300)
    iserv_client_id: str | None = Field(default=None, max_length=200)
    iserv_client_secret: str | None = Field(default="", max_length=500)
    iserv_autocreate: bool | None = None
    iserv_teacher_markers: str | None = Field(default=None, max_length=300)
    local_login_enabled: bool | None = None
    signup_codes_enabled: bool | None = None
    admin_2fa_policy: Literal["off", "optional", "required"] | None = None
    admin_2fa_window_minutes: int | None = Field(default=None, ge=5, le=480)
    mail_host: str | None = Field(default=None, max_length=200)
    mail_port: int | None = Field(default=None, ge=1, le=65535)
    mail_user: str | None = Field(default=None, max_length=200)
    mail_password: str | None = Field(default="", max_length=500)
    mail_from: str | None = Field(default=None, max_length=200)
    mail_security: Literal["starttls", "ssl", "none"] | None = None
    mail_starttls: bool | None = None
    # False = ohne Anmeldung (Benutzer und Passwort werden gelöscht)
    mail_auth: bool | None = None
    user_token_invite_ttl_hours: int | None = None
    user_token_reset_ttl_hours: int | None = None
    api_token_default_ttl_days: int | None = None
    imprint_text: str | None = Field(default=None, max_length=20000)
    privacy_text: str | None = Field(default=None, max_length=50000)
    audit_retention_days: int | None = Field(default=None, ge=0, le=3650)
    api_tokens_enabled: bool | None = None
    admin_token_max_days: int | None = Field(default=None, ge=1, le=30)
    mcp_enabled: bool | None = None
    h5p_enabled: bool | None = None
    h5p_allowed_types: list[str] | None = Field(default=None, max_length=100)
    export_formats: list[Literal["scorm12", "scorm2004", "html"]] | None = Field(default=None, min_length=1)
    media_max_mb: int | None = Field(default=None, ge=1, le=100)
    media_av_max_mb: int | None = Field(default=None, ge=1, le=500)
    media_convert_enabled: bool | None = None
    backups_enabled: bool | None = None
    backup_auto_enabled: bool | None = None
    backup_max_mb: int | None = Field(default=None, ge=10, le=5000)
    backup_max_per_day: int | None = Field(default=None, ge=1, le=20)
    backup_retention_days: int | None = Field(default=None, ge=1, le=60)
    git_mirror_enabled: bool | None = None
    git_remote_url: str | None = Field(default=None, max_length=500)
    git_remote_token: str | None = Field(default="", max_length=500)
    htmlshare_url: str | None = Field(default=None, max_length=300)
    htmlshare_partner_key: str | None = Field(default="", max_length=500)


class IservTestResult(BaseModel):
    """Ergebnis der Erreichbarkeits-Prüfung (kein Login-Versuch)."""

    ok: bool
    message: str
    authorization_endpoint: str | None = None
    userinfo_endpoint: str | None = None
    jwks_ok: bool = False
    scope_warning: str | None = None
