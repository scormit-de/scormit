"""App-weite Konfigurations- und Audit-Tabellen."""
from __future__ import annotations

from datetime import datetime

import uuid as uuid_lib

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, String, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


class AppSetting(Base):
    """Key-Value-Store für Wizard-Ergebnisse + Laufzeit-Konfiguration.

    Sensible Werte (z. B. ``smtp_password``) werden als ``{"enc": "<aes-gcm>"}``
    abgelegt; der Service-Layer ver- und entschlüsselt sie.
    """

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String, primary_key=True)
    value: Mapped[dict] = mapped_column(JSONB, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_by: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id"), nullable=True
    )


class AuditLog(Base):
    """Sicherheits- und Aktionslog.

    ``payload`` darf KEINE Secrets enthalten — nur Username, Rolle, IP, UA.
    """

    __tablename__ = "audit_log"
    __table_args__ = (
        Index("ix_audit_log_actor_user_id", "actor_user_id", text("occurred_at DESC")),
        Index("ix_audit_log_action", "action", text("occurred_at DESC")),
        Index("ix_audit_log_occurred_at", "occurred_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    actor_user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    action: Mapped[str] = mapped_column(String, nullable=False)
    target_type: Mapped[str | None] = mapped_column(String, nullable=True)
    target_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    payload: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    ip: Mapped[str | None] = mapped_column(String, nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String, nullable=True)


class AppUpdate(Base):
    """Ein Update-Auftrag aus dem Admin-Bereich oder ein nächtlicher Lauf des Dienstes.

    ``request_id`` ist die Kennung im Austausch-Ordner (``request.json`` /
    ``status.json``): bei Aufträgen aus der App die ``uuid``, bei nächtlichen
    Läufen ``auto-…`` (``kind = 'auto'``, ohne Auslöser). Ein Teilindex lässt
    höchstens einen offenen Auftrag aus der App zu.
    """

    __tablename__ = "app_updates"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued','running','succeeded','failed','rolled_back','rejected')",
            name="status",
        ),
        CheckConstraint("kind IN ('manual','auto')", name="kind"),
        Index("ix_app_updates_requested_at", "requested_at"),
        Index(
            "uq_app_updates_one_active",
            text("(true)"),
            unique=True,
            postgresql_where=text("kind = 'manual' AND status IN ('queued','running')"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    uuid: Mapped[uuid_lib.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False, unique=True, default=uuid_lib.uuid4
    )
    request_id: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    kind: Mapped[str] = mapped_column(String(10), nullable=False, server_default="manual")
    target_version: Mapped[str] = mapped_column(String(40), nullable=False)
    from_version: Mapped[str | None] = mapped_column(String(40), nullable=True)
    requested_by_user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    host_message: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    backup_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
