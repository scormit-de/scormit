"""Konto-Sicherung (Stufe 9c).

- ``user_backups``: Sicherungen und hochgeladene ZIPs zum Einspielen.
- ``users.backup_mode`` (off/remind/auto), ``backup_interval_days`` (7/14/30),
  ``backup_notified_at`` (letzte Erinnerung).

Revision ID: 0005
Revises: 0004
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: Union[str, Sequence[str], None] = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("backup_mode", sa.String(10), nullable=False, server_default="off"))
    op.add_column("users", sa.Column("backup_interval_days", sa.Integer(), nullable=False, server_default="14"))
    op.add_column("users", sa.Column("backup_notified_at", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(op.f("ck_users_backup_mode"), "users", "backup_mode IN ('off','remind','auto')")
    op.create_check_constraint(op.f("ck_users_backup_interval_days"), "users", "backup_interval_days IN (7,14,30)")
    op.create_table(
        "user_backups",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("uuid", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("trigger", sa.String(10), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("course_count", sa.Integer(), nullable=True),
        sa.Column("error", sa.String(1000), nullable=True),
        sa.Column("preview", postgresql.JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ready_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("downloaded_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("kind IN ('export','import')", name=op.f("ck_user_backups_kind")),
        sa.CheckConstraint("status IN ('pending','running','ready','failed','expired','applied')",
                           name=op.f("ck_user_backups_status")),
        sa.CheckConstraint("trigger IN ('manual','scheduled')", name=op.f("ck_user_backups_trigger")),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_user_backups_user_id_users"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_backups")),
        sa.UniqueConstraint("uuid", name=op.f("uq_user_backups_uuid")),
    )
    op.create_index("ix_user_backups_user_kind", "user_backups", ["user_id", "kind"])


def downgrade() -> None:
    op.drop_index("ix_user_backups_user_kind", table_name="user_backups")
    op.drop_table("user_backups")
    op.drop_constraint(op.f("ck_users_backup_interval_days"), "users", type_="check")
    op.drop_constraint(op.f("ck_users_backup_mode"), "users", type_="check")
    op.drop_column("users", "backup_notified_at")
    op.drop_column("users", "backup_interval_days")
    op.drop_column("users", "backup_mode")
