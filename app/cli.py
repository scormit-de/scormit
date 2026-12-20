"""Kommandozeile für den Betrieb (Notzugang).

Aufruf im Container::

    docker compose exec app python -m app.cli reset-2fa <email>

``reset-2fa`` setzt die Zwei-Faktor-Anmeldung eines Kontos zurück (Secret und
Wiederherstellungscodes gelöscht, Bestätigung aller Sitzungen aufgehoben) —
für den Fall, dass der Superadmin sein Handy und seine Codes verloren hat
(Plan docs/plans/2026-11-06-admin-2fa.md, §5 „Notzugang“). Audit
``user.2fa.reset`` mit ``via: "cli"``.
"""
from __future__ import annotations

import argparse
import sys


def _reset_2fa(email: str) -> int:
    from .db import SessionLocal
    from .services import mfa

    with SessionLocal() as db:
        user, existed = mfa.reset_by_email(db, email)
        if user is None:
            print(f"Kein aktives Konto mit der E-Mail {email!r} gefunden.", file=sys.stderr)
            return 1
        db.commit()
    if existed:
        print(
            f"Zwei-Faktor-Anmeldung für {email} zurückgesetzt. "
            "Das Konto kann sie im Profil neu einrichten."
        )
    else:
        print(f"Für {email} war keine Zwei-Faktor-Anmeldung eingerichtet. Nichts geändert.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    reset = sub.add_parser(
        "reset-2fa", help="Zwei-Faktor-Anmeldung eines Kontos zurücksetzen (Notzugang)"
    )
    reset.add_argument("email", help="E-Mail-Adresse des Kontos")
    args = parser.parse_args(argv)
    if args.command == "reset-2fa":
        return _reset_2fa(args.email)
    return 2  # pragma: no cover — argparse verhindert das


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
