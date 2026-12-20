"""Updates aus dem Admin-Bereich.

``app_updates``: ein Auftrag je Zeile. ``request_id`` ist die Kennung im
Austausch-Ordner mit dem Update-Dienst (``request.json`` / ``status.json``):
bei Aufträgen aus der App die ``uuid``, bei nächtlichen Läufen des Dienstes
``auto-…`` (``kind = 'auto'``, ohne Auslöser). Der Teilindex
``uq_app_updates_one_active`` lässt höchstens einen offenen Auftrag aus der
App zu.

Downgrade löscht die Tabelle samt Verlauf.

Revision ID: 0007
Revises: 0006
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007"
down_revision: Union[str, Sequence[str], None] = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "app_updates",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("uuid", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("request_id", sa.String(100), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False, server_default="manual"),
        sa.Column("target_version", sa.String(40), nullable=False),
        sa.Column("from_version", sa.String(40), nullable=True),
        sa.Column("requested_by_user_id", sa.BigInteger(), nullable=True),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("host_message", sa.String(2000), nullable=True),
        sa.Column("backup_path", sa.String(500), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "status IN ('queued','running','succeeded','failed','rolled_back','rejected')",
            name=op.f("ck_app_updates_status"),
        ),
        sa.CheckConstraint("kind IN ('manual','auto')", name=op.f("ck_app_updates_kind")),
        sa.ForeignKeyConstraint(
            ["requested_by_user_id"], ["users.id"],
            name=op.f("fk_app_updates_requested_by_user_id_users"), ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_app_updates")),
        sa.UniqueConstraint("uuid", name=op.f("uq_app_updates_uuid")),
        sa.UniqueConstraint("request_id", name=op.f("uq_app_updates_request_id")),
    )
    op.create_index("ix_app_updates_requested_at", "app_updates", ["requested_at"])
    # Höchstens ein offener Auftrag aus der App: ``(true)`` macht den Index zu
    # einem Einzelplatz über alle Zeilen, die die Bedingung erfüllen.
    op.execute(
        "CREATE UNIQUE INDEX uq_app_updates_one_active ON app_updates ((true)) "
        "WHERE kind = 'manual' AND status IN ('queued','running')"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_app_updates_one_active")
    op.drop_index("ix_app_updates_requested_at", table_name="app_updates")
    op.drop_table("app_updates")
