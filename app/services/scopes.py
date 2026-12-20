"""Code-Katalog der Scormit-Scopes.

Quelle der Wahrheit für Scope-Schlüssel, Labels und ``admin_only``-Flags.
Die DB-Tabelle ``role_scopes`` (Service ``role_scopes``) entscheidet, wer
diese Scopes nutzen darf.
"""
from __future__ import annotations

# Pflicht-Konvention: ``<resource>:<action>``, lowercase, Actions read/write/admin.
SCOPES: dict[str, dict] = {
    "courses:read":   {"label": "Kurse auflisten & lesen",                        "admin_only": False},
    "courses:write":  {"label": "Kurse, Lektionen, Blöcke anlegen und ändern",    "admin_only": False},
    "courses:export": {"label": "Kurse exportieren (SCORM, Offline-HTML)",        "admin_only": False},
    "media:write":    {"label": "Bilder und Medien hochladen",                    "admin_only": False},
    # ADR 0007: Stand lesen, anfordern, Automatik. Download/Einspielen nur im Browser.
    "backups:write":  {"label": "Konto-Sicherung: Stand lesen, anfordern, Automatik", "admin_only": False},
    "audit:read":     {"label": "Audit-Log einsehen",                             "admin_only": True},
    "users:admin":    {"label": "Nutzerverwaltung (Einladen, Sperren, Rollen)",   "admin_only": True},
    # Systemeinstellungen: nur Superadmin (F3), siehe default_scopes_for_role.
    "settings:admin": {"label": "Systemeinstellungen ändern (nur Superadmin)",    "admin_only": True},
}

# Wildcard ist reserviert für Legacy-/Migrations-Tokens.
# Die UI bietet ``*`` NICHT zur Neu-Erstellung an.
WILDCARD = "*"


def all_scope_keys() -> set[str]:
    return set(SCOPES.keys())


def admin_only_scopes() -> set[str]:
    return {k for k, v in SCOPES.items() if v["admin_only"]}


SUPERADMIN_ONLY = {"settings:admin"}


def default_scopes_for_role(role: str) -> set[str]:
    """Bootstrap-Default für ``seed_initial`` (F3).

    - ``superadmin`` bekommt **alle** Scopes
    - ``admin`` alle außer den Systemeinstellungen
    - ``teacher`` alle Nicht-``admin_only``-Scopes; der Kurs-Mitglieder-Filter
      schützt fremde Kurse
    """
    if role == "superadmin":
        return all_scope_keys()
    if role == "admin":
        return all_scope_keys() - SUPERADMIN_ONLY
    if role == "teacher":
        return all_scope_keys() - admin_only_scopes()
    return set()


def is_known(scope: str) -> bool:
    return scope in SCOPES


def label_of(scope: str) -> str:
    entry = SCOPES.get(scope)
    return entry["label"] if entry else scope
