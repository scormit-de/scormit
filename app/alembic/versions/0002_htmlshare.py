"""HTML-Share-Anbindung (Stufe 6, ADR 0006): Zuordnung je Konto, Seite je Kurs.

Revision ID: 0002
Revises: 0001
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: Union[str, Sequence[str], None] = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("htmlshare_link_ref", sa.String(length=64), nullable=True))
    op.add_column("users", sa.Column("htmlshare_link_status", sa.String(length=16), nullable=True))
    op.add_column("courses", sa.Column("htmlshare_page_id", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("courses", "htmlshare_page_id")
    op.drop_column("users", "htmlshare_link_status")
    op.drop_column("users", "htmlshare_link_ref")
