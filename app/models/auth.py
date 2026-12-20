"""User, Session, Invite/Reset-Tokens, API-Tokens, Role-Scope-Matrix.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Index,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..db import Base


class User(Base):
    """Konto einer Lehrkraft, eines Admins oder des Superadmins.

    Scormit ist ein reines Autorensystem: keine Konten für Schüler:innen. Rollen: ``superadmin`` (alles), ``admin``
    (Nutzerverwaltung), ``teacher`` (Autor:in).
    """

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('superadmin','admin','teacher')", name="role"),
        CheckConstraint("theme_pref IN ('light','dark')", name="theme_pref"),
        CheckConstraint("backup_mode IN ('off','remind','auto')", name="backup_mode"),
        CheckConstraint("backup_interval_days IN (7,14,30)", name="backup_interval_days"),
        # Partial unique: Soft-Delete gibt E-Mail und IServ-Kennung wieder frei
        Index("uq_users_email_active", text("lower(email)"), unique=True,
              postgresql_where=text("deleted_at IS NULL")),
        Index("uq_users_iserv_uuid_active", "iserv_uuid", unique=True,
              postgresql_where=text("deleted_at IS NULL AND iserv_uuid IS NOT NULL")),
        Index("ix_users_signup_code", "signup_code_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    # NULL nur bei selbst registrierten Konten ohne Zugangsdaten
    # (Migration 0019, ADR 0006). Eindeutig über ``uq_users_email_active``.
    email: Mapped[str | None] = mapped_column(String, nullable=True)
    # Anzeige-Felder. Siehe docs/adr/0002-email-as-username.md — username
    # wurde durch first_name+last_name (Anzeige) und email (Login) ersetzt.
    first_name: Mapped[str] = mapped_column(String, nullable=False, default="")
    last_name: Mapped[str] = mapped_column(String, nullable=False, default="")
    # System-User (z. B. interne Service-Accounts) werden in Admin-Listen
    # ausgeblendet. Ersetzt die alte _-Prefix-Heuristik.
    is_system: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # NULL solange Invite noch nicht eingelöst (Pending-Login-Sperre).
    password_hash: Mapped[str | None] = mapped_column(String, nullable=True)
    role: Mapped[str] = mapped_column(String, nullable=False, default="teacher")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    must_change_pw: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    theme_pref: Mapped[str | None] = mapped_column(String, nullable=True)
    invited_by: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Zuordnung zu einem HTML-Share-Konto (ADR 0006): ``ref`` aus /api/v1/partner/links.
    htmlshare_link_ref: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Zuletzt bekannter Status (pending/confirmed/rejected/disconnected); Quelle bleibt HTML-Share.
    htmlshare_link_status: Mapped[str | None] = mapped_column(String(16), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    # Nutzungsbedingungen — letzte Zustimmung (Schutz des Betreibers).
    # ``terms_accepted_version`` ist NULL solange der User noch nicht
    # zugestimmt hat; beim nächsten Login schlägt das Modal an.
    terms_accepted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    terms_accepted_version: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # IServ-Verknüpfung (HTMLShare ADR 0003). ``iserv_uuid`` ist der Claim
    # ``iserv:uuid`` — bewusst nicht ``sub``: Die UUID bleibt stabil, auch
    # wenn sich der IServ-Anmeldename ändert. Eindeutig über den
    # Partial-Index ``uq_users_iserv_uuid_active`` (Migration 0013).
    iserv_uuid: Mapped[str | None] = mapped_column(String, nullable=True)
    iserv_linked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    iserv_last_login_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Herkunft selbst registrierter Konten (Migration 0019, ADR 0006).
    signup_code_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("signup_codes.id", ondelete="SET NULL"), nullable=True
    )
    # Zwei-Faktor-Pflicht nur für dieses Konto (Migration 0028): wirkt bei
    # der Richtlinie ``optional`` wie ``required``; bei ``off`` ohne Wirkung.
    mfa_required: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    # Konto-Sicherung (Stufe 9c): aus / erinnern / automatisch, Abstand in Tagen.
    backup_mode: Mapped[str] = mapped_column(String(10), nullable=False, default="off", server_default="off")
    backup_interval_days: Mapped[int] = mapped_column(Integer, nullable=False, default=14, server_default="14")
    backup_notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    @property
    def has_credentials(self) -> bool:
        """Konto kann sich wieder anmelden — per Passwort oder IServ."""
        return self.password_hash is not None or self.iserv_uuid is not None

    @property
    def is_pending(self) -> bool:
        """Einladung noch nicht eingelöst (Pending-Sperre).

        Ein per IServ angelegtes Konto hat ebenfalls kein Passwort, ist aber
        **nicht** ausstehend — es meldet sich über IServ an. Ohne die
        zweite Bedingung stünde jede IServ-Lehrkraft dauerhaft als
        „ausstehend" in der Admin-Liste. Selbst registrierte Konten ohne
        Zugangsdaten sind ebenfalls nicht ausstehend (``is_credentialless``).
        """
        return not self.has_credentials and self.signup_code_id is None

    @property
    def is_credentialless(self) -> bool:
        """Per Einladungscode registriert, ohne E-Mail/Passwort (ADR 0006).

        Solche Konten leben nur in ihrer Sitzung — sie bekommen eine längere,
        gleitende Sitzungsdauer und einen Hinweis „Zugangsdaten nachtragen".
        """
        return not self.has_credentials and self.signup_code_id is not None

    @property
    def is_iserv_linked(self) -> bool:
        """Konto ist an ein IServ-Konto gebunden."""
        return self.iserv_uuid is not None

    @property
    def display_name(self) -> str:
        """Vor- + Nachname zusammengefügt; fällt auf Email bzw. Konto-Nr. zurück."""
        full = f"{self.first_name} {self.last_name}".strip()
        return full or self.email or f"Konto #{self.id}"


class UserSession(Base):
    """Server-seitig gespeicherte Cookie-Session (statt signed cookie).

    Tabellen-Name bleibt ``sessions``; Klassen-Name vermeidet Namenskollision
    mit ``sqlalchemy.orm.Session`` in den Routern.
    """

    __tablename__ = "sessions"

    token: Mapped[str] = mapped_column(String, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ip_hash: Mapped[str | None] = mapped_column(String, nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String, nullable=True)
    # Zwei-Faktor-Bestätigung für den Admin-Bereich (services/mfa.py,
    # Migration 0028): bis dahin gilt die Sitzung als bestätigt; jede
    # Admin-Anfrage verlängert gleitend. NULL = nicht bestätigt.
    mfa_valid_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class UserTotp(Base):
    """TOTP-Secret eines Kontos (Plan 2026-11-06-admin-2fa, Migration 0028).

    Das Secret liegt nur verschlüsselt in ``secret_enc`` (``crypto.encrypt``).
    ``confirmed_at`` NULL = Einrichtung angefangen, noch nicht bestätigt —
    dann gilt 2FA für das Konto noch nicht. ``last_counter`` ist der
    Zeitschritt des zuletzt angenommenen Codes (Replay-Schutz).
    """

    __tablename__ = "user_totp"

    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    secret_enc: Mapped[str] = mapped_column(String, nullable=False)
    confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_counter: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    failed_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    locked_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class UserRecoveryCode(Base):
    """Wiederherstellungscode für die Zwei-Faktor-Anmeldung — nur als SHA-256."""

    __tablename__ = "user_recovery_codes"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class UserToken(Base):
    """Invite- oder Passwort-Reset-Token.

    In DB liegt **nur** der SHA-256-Hex des Klartextes; das Plain-Token
    geht ausschließlich in den Mail-Link bzw. UI-Fallback.
    """

    __tablename__ = "user_tokens"
    __table_args__ = (
        Index("ix_user_tokens_user_kind", "user_id", "kind", postgresql_where=text("used_at IS NULL")),
        CheckConstraint("kind IN ('invite','password_reset')", name="kind"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    kind: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class SignupInvite(Base):
    """Einladung zur Selbstregistrierung (ADR 0006, Migration 0019).

    ``batch`` = Stapel einzelner Codes (je eine Nutzung, Druckbogen),
    ``pool`` = ein Kontingent-Code für bis zu N Registrierungen.
    """

    __tablename__ = "signup_invites"
    __table_args__ = (
        CheckConstraint("kind IN ('batch','pool')", name="kind"),
        CheckConstraint("length(label) > 0", name="label_nonempty"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    kind: Mapped[str] = mapped_column(String, nullable=False)
    label: Mapped[str] = mapped_column(String, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    codes: Mapped[list["SignupCode"]] = relationship(
        back_populates="invite", cascade="all, delete-orphan", order_by="SignupCode.id"
    )


class SignupCode(Base):
    """Einlösbarer Einladungscode. Klartext nur verschlüsselt (``token_enc``)."""

    __tablename__ = "signup_codes"
    __table_args__ = (
        Index("ix_signup_codes_invite", "invite_id"),
        CheckConstraint("max_uses BETWEEN 1 AND 200", name="max_uses"),
        CheckConstraint("used_count >= 0 AND used_count <= max_uses", name="used_count"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    invite_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("signup_invites.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    token_enc: Mapped[str] = mapped_column(String, nullable=False)
    prefix: Mapped[str] = mapped_column(String(12), nullable=False)
    max_uses: Mapped[int] = mapped_column(Integer, nullable=False)
    used_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    invite: Mapped[SignupInvite] = relationship(back_populates="codes")


class ApiToken(Base):
    """M2M-Token mit ``sk_``-Prefix.

    Klartext wird genau einmal beim Erzeugen ausgegeben; in der DB liegt
    nur der SHA-256-Hex. ``scopes`` ist eine JSONB-Liste von Resource:Action-
    Strings aus dem Code-Katalog (``services/scopes.py``). Wildcard ``["*"]``
    markiert Legacy-Tokens aus der Migration. ``revoked_at`` markiert
    Soft-Delete; ``expires_at`` und ``revoked_at`` werden im Auth-Layer
    getrennt geprüft.
    """

    __tablename__ = "api_tokens"
    __table_args__ = (
        Index("ix_api_tokens_user", "user_id", postgresql_where=text("revoked_at IS NULL")),
        Index(
            "ix_api_tokens_oauth_client_id", "oauth_client_id",
            postgresql_where=text("oauth_client_id IS NOT NULL"),
        ),
        CheckConstraint("length(name) > 0", name="name_nonempty"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String, nullable=False)
    token_hash: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    prefix: Mapped[str] = mapped_column(String, nullable=False)
    scopes: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default="[]"
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    use_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0", default=0
    )
    last_used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Ablauf, zu dem zuletzt erinnert wurde (services/reminders.py, Migration 0022).
    reminder_sent_for: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    # OAuth-Verbindung (Stufe 7, Migration 0003; aus HTML-Share): Die Zeile
    # steht für eine verbundene App; ``token_hash``/``expires_at`` gehören zum
    # jeweils aktuellen, kurzlebigen Zugriffstoken und rotieren beim Refresh.
    # ``resource`` bindet das Token an genau diese Ressource (RFC 8707) —
    # ``deps._from_bearer`` lehnt es auf allen anderen Pfaden ab.
    oauth_client_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("oauth_clients.id", ondelete="CASCADE"), nullable=True
    )
    resource: Mapped[str | None] = mapped_column(String, nullable=True)

    @property
    def is_oauth(self) -> bool:
        return self.oauth_client_id is not None


class RoleScope(Base):
    """Welche Rolle welchen Scope nutzen darf.

    Code (``services/scopes.SCOPES``) definiert, was es **gibt**.
    Diese Tabelle definiert, wer was **darf** — Admin pflegt sie im UI
    ``/admin/permissions``. Bootstrap-Seed legt initial admin = alle und
    teacher = alle Nicht-``admin_only`` an.
    """

    __tablename__ = "role_scopes"

    role: Mapped[str] = mapped_column(String, primary_key=True)
    scope: Mapped[str] = mapped_column(String, primary_key=True)
    granted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    granted_by: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
