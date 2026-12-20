"""Kurse, Mitglieder, Versionen, Medien, H5P-Verweise, Exporte (ADR 0002, 0003).

Der Kursinhalt (Lektionen, Blöcke, Einstellungen, Theme) steht als ein
JSON-Dokument in ``courses.draft`` (schema/course.schema.json). Es gibt bewusst
keine Tabellen für Lektionen und Blöcke.
"""
from __future__ import annotations

import uuid as uuid_mod
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base

COURSE_ROLES = ("owner", "editor", "viewer")
VERSION_SOURCES = ("manual", "export", "restore", "mcp")
EXPORT_FORMATS = ("scorm12", "scorm2004", "html")
EXPORT_STATUSES = ("queued", "running", "done", "failed")


class Course(Base):
    """Kopfzeile eines Kurses; der Inhalt steht in ``draft``."""

    __tablename__ = "courses"
    __table_args__ = (
        Index("ix_courses_active", "deleted_at", postgresql_where=text("deleted_at IS NULL")),
    )

    id: Mapped[uuid_mod.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid_mod.uuid4)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    # Arbeitsstand (Autosave), überschreibbar. Enthält ``revision`` und je Block ``rev``.
    draft: Mapped[dict] = mapped_column(JSONB, nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    created_by: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Seite in HTML-Share, an die neue Versionen gehen (ADR 0006).
    htmlshare_page_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class CourseMember(Base):
    """Rolle einer Person an einem Kurs (owner / editor / viewer)."""

    __tablename__ = "course_members"
    __table_args__ = (CheckConstraint("role IN ('owner','editor','viewer')", name="role"),)

    course_id: Mapped[uuid_mod.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("courses.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    role: Mapped[str] = mapped_column(String(10), nullable=False)
    added_by: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class CourseVersion(Base):
    """Unveränderlicher Schnappschuss; wird nach Git gespiegelt (ADR 0003)."""

    __tablename__ = "course_versions"
    __table_args__ = (
        UniqueConstraint("course_id", "number", name="course_number"),
        CheckConstraint("source IN ('manual','export','restore','mcp')", name="source"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    course_id: Mapped[uuid_mod.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("courses.id", ondelete="CASCADE"), nullable=False
    )
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False)
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    source: Mapped[str] = mapped_column(String(10), nullable=False, default="manual")
    created_by: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    # Leer, solange der Commit im Git-Spiegel aussteht.
    git_commit: Mapped[str | None] = mapped_column(String(40), nullable=True)


class MediaAsset(Base):
    """Hochgeladenes Medium, benannt nach SHA-256 (gleicher Inhalt = ein Eintrag)."""

    __tablename__ = "media_assets"

    sha256: Mapped[str] = mapped_column(String(64), primary_key=True)
    mime: Mapped[str] = mapped_column(String(100), nullable=False)
    bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    uploaded_by: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # Video/Audio: Dauer; nach dem Umwandeln zeigt ``replaced_by`` auf die kleinere
    # Datei, die Kurse behalten ihren Verweis (Stufe 9a).
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    replaced_by: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("media_assets.sha256", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class MediaJob(Base):
    """Umwandeln eines Videos/Audios im Hintergrund (Stufe 9a)."""

    __tablename__ = "media_jobs"
    __table_args__ = (
        CheckConstraint("status IN ('queued','running','done','failed')", name="status"),
    )

    id: Mapped[uuid_mod.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid_mod.uuid4)
    source_sha: Mapped[str] = mapped_column(
        String(64), ForeignKey("media_assets.sha256", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="queued")
    progress: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    result_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CourseMedia(Base):
    """Welche Medien ein Kurs (Arbeitsstand oder Version) nutzt – fürs Aufräumen."""

    __tablename__ = "course_media"

    course_id: Mapped[uuid_mod.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("courses.id", ondelete="CASCADE"), primary_key=True
    )
    sha256: Mapped[str] = mapped_column(
        String(64), ForeignKey("media_assets.sha256", ondelete="RESTRICT"), primary_key=True, index=True
    )


class H5PContent(Base):
    """Verweis auf einen unveränderlichen Inhalt im H5P-Dienst (ADR 0002)."""

    __tablename__ = "h5p_contents"

    content_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    course_id: Mapped[uuid_mod.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    library: Mapped[str] = mapped_column(String(100), nullable=False)
    created_by: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ExportJob(Base):
    """Export-Auftrag (SCORM 1.2/2004, Offline-HTML); Download 7 Tage."""

    __tablename__ = "export_jobs"
    __table_args__ = (
        CheckConstraint("format IN ('scorm12','scorm2004','html')", name="format"),
        CheckConstraint("status IN ('queued','running','done','failed')", name="status"),
    )

    id: Mapped[uuid_mod.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid_mod.uuid4)
    course_id: Mapped[uuid_mod.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    format: Mapped[str] = mapped_column(String(10), nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="queued")
    bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    error: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    requested_by: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
