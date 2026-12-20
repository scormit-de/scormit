"""Konto-Sicherung (Stufe 9c, nach HTML-Share ``user_backups``)."""
from __future__ import annotations

import uuid as uuid_mod
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


class UserBackup(Base):
    """Eine Sicherung (``export``) oder ein hochgeladenes ZIP zum Einspielen (``import``).

    Dateien liegen unter ``<DATA_DIR>/backups/<uuid>.zip`` und sind nur über die
    API für die Eigentümerin erreichbar.
    """

    __tablename__ = "user_backups"
    __table_args__ = (
        CheckConstraint("kind IN ('export','import')", name="kind"),
        CheckConstraint("status IN ('pending','running','ready','failed','expired','applied')", name="status"),
        CheckConstraint("trigger IN ('manual','scheduled')", name="trigger"),
        Index("ix_user_backups_user_kind", "user_id", "kind"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    uuid: Mapped[uuid_mod.UUID] = mapped_column(UUID(as_uuid=True), unique=True, nullable=False, default=uuid_mod.uuid4)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    kind: Mapped[str] = mapped_column(String(10), nullable=False, default="export")
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="pending")
    trigger: Mapped[str] = mapped_column(String(10), nullable=False, default="manual")
    size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    course_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    # Import: Ergebnis des Probelaufs; Export: nichts.
    preview: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ready_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    downloaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
