"""Video und Audio (Stufe 9a).

- ``media_assets.duration_ms``: Dauer von Video/Audio.
- ``media_assets.replaced_by``: Nach dem Umwandeln die kleinere Datei; Kurse
  behalten ihren Verweis auf das Original, ausgeliefert wird die neue Datei.
- ``media_jobs``: Umwandel-Aufträge (Warteschlange, Fortschritt, Ergebnis).

Revision ID: 0004
Revises: 0003
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: Union[str, Sequence[str], None] = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("media_assets", sa.Column("duration_ms", sa.Integer(), nullable=True))
    op.add_column("media_assets", sa.Column("replaced_by", sa.String(64), nullable=True))
    op.create_foreign_key(
        op.f("fk_media_assets_replaced_by_media_assets"), "media_assets", "media_assets",
        ["replaced_by"], ["sha256"], ondelete="SET NULL",
    )
    op.create_table(
        "media_jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("source_sha", sa.String(64), sa.ForeignKey("media_assets.sha256", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("progress", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("result_sha", sa.String(64), nullable=True),
        sa.Column("error", sa.String(1000), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('queued','running','done','failed')", name=op.f("ck_media_jobs_status")),
    )
    op.create_index("ix_media_jobs_source_sha", "media_jobs", ["source_sha"])


def downgrade() -> None:
    op.drop_index("ix_media_jobs_source_sha", table_name="media_jobs")
    op.drop_table("media_jobs")
    op.drop_constraint(op.f("fk_media_assets_replaced_by_media_assets"), "media_assets", type_="foreignkey")
    op.drop_column("media_assets", "replaced_by")
    op.drop_column("media_assets", "duration_ms")
