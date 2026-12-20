"""Scope ``backups:write`` für bestehende Instanzen (ADR 0007).

Neue Scopes bekommt beim Start sonst nur ``superadmin``
(``role_scopes.sync_code_to_db``). Die Konto-Sicherung stand in der Oberfläche
aber schon allen Rollen offen; damit Tokens und MCP dasselbe können, bekommt
jede Rolle, die in der Matrix schon vorkommt, den Scope dazu. Admins können
ihn in der Rechte-Matrix wieder entziehen.

Auf einer leeren Tabelle passiert nichts: Dort legt ``seed_initial`` die
Vorgaben an (und würde übersprungen, stünde hier schon eine Zeile).

Revision ID: 0006
Revises: 0005
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "0006"
down_revision: Union[str, Sequence[str], None] = "0005"
branch_labels = None
depends_on = None

SCOPE = "backups:write"


UPGRADE_SQL = f"""
    INSERT INTO role_scopes (role, scope)
    SELECT DISTINCT role, '{SCOPE}' FROM role_scopes
    ON CONFLICT (role, scope) DO NOTHING
"""


def upgrade() -> None:
    op.execute(UPGRADE_SQL)


def downgrade() -> None:
    op.execute(f"DELETE FROM role_scopes WHERE scope = '{SCOPE}'")
    # Tokens behalten den Eintrag in ihrer Liste; ohne Katalog-Scope ist er wirkungslos.
