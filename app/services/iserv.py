"""Fachlogik der IServ-Anmeldung — Konten, Verknüpfung, Selbstanlage.

Abgrenzung: ``services/oidc.py`` beherrscht das Protokoll (Discovery, PKCE,
Token-Tausch, Claims). Dieses Modul entscheidet, was aus den Claims wird —
und kennt dafür das HTMLShare-Datenmodell.

**Vier Wege, eine OIDC-Rundreise** (HTMLShare ADR 0003):

1. *Lokal anlegen* — unverändert Sache des Admins (Einladung + Passwort).
2. *Verknüpfen* — die angemeldete Person bindet ihr IServ-Konto an das
   bestehende Konto. Doppelt autorisiert: aktive Sitzung **und** erfolgreiche
   IServ-Anmeldung. Ohne das Erste könnte man mit einem beliebigen
   IServ-Konto fremde Konten übernehmen, indem man deren E-Mail behauptet.
3. *Anmelden* — Rückkehr von IServ, Konto über die UUID finden.
4. *Selbstanlage* — wer eine Lehrkraft-Kennung mitbringt, bekommt ein Konto
   ohne Passwort (Rolle immer ``teacher``, nie ``admin``).

Trifft die E-Mail aus IServ ein bestehendes, noch unverknüpftes Konto, wird
**nicht** automatisch verbunden und auch kein zweites Konto angelegt —
stattdessen fragt die App einmalig nach dem bisherigen Passwort. Das ist der
Migrationsweg für den Bestand, ohne Übernahme-Risiko.
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from datetime import datetime, timezone

from fastapi import Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import User
from . import crypto, oidc
from . import settings as settings_repo

logger = logging.getLogger(__name__)

# --- Ergebniscodes der Anmeldung -------------------------------------------
OK = "ok"                          # Konto gefunden, Sitzung darf entstehen
NEEDS_PASSWORD = "needs_password"  # E-Mail-Treffer, Bestätigung nötig
PROVISIONED = "provisioned"        # Konto neu angelegt
NOT_LINKED = "not_linked"          # unbekannt, Selbstanlage aus
NO_TEACHER_ROLE = "no_teacher_role"
INACTIVE = "inactive"
NO_EMAIL = "no_email"

# --- Flow-Cookies -----------------------------------------------------------
# Zwei kurzlebige, AES-GCM-verschlüsselte Cookies tragen den Zustand über die
# Weiterleitung. Kein Server-State, keine Tabelle, kein Cleanup-Lauf.
# ``SameSite=Lax`` ist Pflicht: Die Rückkehr von IServ ist eine
# Top-Level-GET-Navigation — ``Strict`` würde das Cookie verwerfen und jede
# Anmeldung mit "state ungültig" abbrechen.
FLOW_COOKIE = "iserv_flow"
PENDING_COOKIE = "iserv_pending_link"
# Das Flow-Cookie wird nur beim Rücksprung gebraucht und bleibt deshalb auf
# ``/auth/iserv`` beschränkt. Das Pending-Cookie muss zusätzlich den
# Bestätigungs-Endpunkt unter ``/api/v1/...`` erreichen — ein Cookie wird nur
# an Pfade gesendet, die mit seinem ``Path`` beginnen, also gilt hier ``/``.
FLOW_COOKIE_PATH = "/auth/iserv"
PENDING_COOKIE_PATH = "/"
COOKIE_TTL_SECONDS = 600


@dataclass(frozen=True)
class IservConfig:
    """Momentaufnahme der IServ-Einstellungen aus ``app_settings``."""

    enabled: bool
    issuer: str
    client_id: str
    client_secret: str
    autocreate: bool
    markers: list[str]

    @property
    def missing(self) -> list[str]:
        """Welche Pflichtangaben fehlen — für die Prüfschaltfläche im Admin-UI."""
        fehlt = []
        if not self.issuer:
            fehlt.append("die IServ-Adresse")
        if not self.client_id:
            fehlt.append("die Client-ID")
        if not self.client_secret:
            fehlt.append("das Client-Secret")
        return fehlt

    @property
    def configured(self) -> bool:
        return not self.missing

    @property
    def login_available(self) -> bool:
        """Darf der Anmelde-Knopf erscheinen?"""
        return self.enabled and self.configured


def load_config(db: Session) -> IservConfig:
    """Einstellungen lesen; das Secret wird dabei entschlüsselt."""
    raw_markers = str(
        settings_repo.get_scalar(db, "iserv_teacher_markers", "") or ""
    )
    markers = [m.strip().lower() for m in raw_markers.split(",") if m.strip()]
    return IservConfig(
        enabled=bool(settings_repo.get_scalar(db, "iserv_enabled", False)),
        issuer=str(settings_repo.get_scalar(db, "iserv_issuer", "") or "").rstrip("/"),
        client_id=str(settings_repo.get_scalar(db, "iserv_client_id", "") or "").strip(),
        client_secret=str(settings_repo.get(db, "iserv_client_secret", "") or ""),
        autocreate=bool(settings_repo.get_scalar(db, "iserv_autocreate", False)),
        markers=markers,
    )


def redirect_uri(db: Session, request: Request) -> str:
    """Weiterleitungs-URI, exakt wie sie in IServ hinterlegt sein muss.

    Quelle ist ``share_host`` — nicht der Host-Header des Requests. Sonst
    würde ein manipulierter Header eine fremde Rücksprungadresse erzeugen,
    und im Dev-Setup entstünde je nach Aufruf eine andere URI (IServ
    verlangt exakte Übereinstimmung).
    """
    host = str(settings_repo.get_scalar(db, "share_host", "") or "").strip()
    if not host:
        # Vor dem Setup bzw. im lokalen Test: aus dem Request ableiten.
        return str(request.url_for("iserv_callback"))
    schema = "http" if host.startswith("localhost") else "https"
    return f"{schema}://{host}/auth/iserv/callback"


# --- Flow-Cookies: packen und auspacken -------------------------------------

def pack(payload: dict) -> str:
    """Zustand für ein Flow-Cookie verschlüsseln (inkl. eigener Ablaufzeit).

    ``exp`` steckt **im** Klartext und wird beim Auspacken geprüft. Auf
    ``Max-Age`` allein ist kein Verlass — ein zurückgespieltes Cookie käme
    sonst beliebig spät wieder an.
    """
    data = {**payload, "exp": int(time.time()) + COOKIE_TTL_SECONDS}
    return crypto.encrypt(json.dumps(data, separators=(",", ":")))


def unpack(blob: str | None) -> dict | None:
    """Flow-Cookie entschlüsseln; ``None`` bei ungültig oder abgelaufen."""
    if not blob:
        return None
    try:
        data = json.loads(crypto.decrypt(blob))
    except Exception:
        # Falscher Schlüssel, manipuliert, kein JSON — in jedem Fall wertlos.
        return None
    if not isinstance(data, dict) or int(data.get("exp", 0)) < int(time.time()):
        return None
    return data


# --- Konten finden ----------------------------------------------------------

def find_by_uuid(db: Session, uuid: str) -> User | None:
    """Aktives Konto zu einer IServ-Kennung."""
    return db.execute(
        select(User).where(User.iserv_uuid == uuid, User.deleted_at.is_(None))
    ).scalar_one_or_none()


def find_by_email(db: Session, email: str) -> User | None:
    """Aktives Konto zu einer E-Mail-Adresse (case-insensitiv)."""
    if not email:
        return None
    return db.execute(
        select(User).where(
            func.lower(User.email) == email.lower(), User.deleted_at.is_(None)
        )
    ).scalar_one_or_none()


def uuid_taken_by_other(db: Session, uuid: str, user_id: int) -> bool:
    """Hängt diese IServ-Kennung schon an einem anderen Konto?"""
    other = find_by_uuid(db, uuid)
    return other is not None and other.id != user_id


# --- Anmeldung auflösen -----------------------------------------------------

@dataclass
class LoginResult:
    """Ergebnis der Kette aus HTMLShare ADR 0003 §2.3."""

    status: str
    user: User | None = None


def resolve_login(db: Session, claims: dict, cfg: IservConfig) -> LoginResult:
    """Entscheiden, was aus einer IServ-Anmeldung wird.

    Reihenfolge ist wesentlich: Ein E-Mail-Treffer schlägt die Selbstanlage.
    Andernfalls entstünde neben dem vorhandenen Konto ein zweites — und der
    Unique-Index auf ``email`` würde die Anmeldung mit einem Datenbankfehler
    statt einer Erklärung beenden.
    """
    uuid = oidc.subject_of(claims)
    if not uuid:
        return LoginResult(NOT_LINKED)

    user = find_by_uuid(db, uuid)
    if user is not None:
        if not user.is_active:
            return LoginResult(INACTIVE, user)
        return LoginResult(OK, user)

    bestehend = find_by_email(db, oidc.email_of(claims))
    if bestehend is not None:
        # Auch inaktive Konten laufen hier durch: Die Bestätigungsseite
        # verlangt das Passwort, und der Login-Pfad danach prüft is_active
        # wie bei jeder anderen Anmeldung.
        return LoginResult(NEEDS_PASSWORD, bestehend)

    if not cfg.autocreate:
        return LoginResult(NOT_LINKED)
    if not oidc.looks_like_teacher(claims, cfg.markers):
        return LoginResult(NO_TEACHER_ROLE)
    if not oidc.email_of(claims):
        # Ohne Adresse gäbe es keinen Weg für Einladungen, Passwort-Reset
        # oder Rundmails. Eine erfundene Adresse wie <uuid>@iserv.local würde
        # das still und leise brechen — lieber einmal deutlich scheitern.
        return LoginResult(NO_EMAIL)

    return LoginResult(PROVISIONED, provision_teacher(db, claims, cfg))


def provision_teacher(db: Session, claims: dict, cfg: IservConfig) -> User:
    """Konto per Selbstanlage erzeugen.

    Kein Passwort: Wer so entsteht, meldet sich über IServ an. Ein Passwort
    lässt sich später über den Admin-Reset nachtragen. Rolle ist immer
    ``teacher`` — IServ vergibt keine Admin-Rechte.
    """
    first, last = oidc.name_parts(claims)
    user = User(
        email=oidc.email_of(claims),
        first_name=first[:80],
        last_name=last[:80],
        password_hash=None,
        role="teacher",
        is_active=True,
        iserv_uuid=oidc.subject_of(claims),
        iserv_linked_at=datetime.now(timezone.utc),
    )
    db.add(user)
    db.flush()  # ID für Audit-Einträge des Aufrufers
    return user


# --- Verknüpfen und Lösen ---------------------------------------------------

def link(user: User, uuid: str) -> None:
    """IServ-Kennung an ein bestehendes Konto binden."""
    user.iserv_uuid = uuid
    user.iserv_linked_at = datetime.now(timezone.utc)


def can_unlink(user: User) -> bool:
    """Bliebe nach dem Lösen ein Weg ins Konto?

    Ohne Passwort wäre die Verknüpfung der einzige Zugang — das Lösen würde
    die Person aussperren.
    """
    return user.password_hash is not None


def unlink(user: User) -> None:
    """Verknüpfung entfernen (Aufrufer prüft vorher ``can_unlink``)."""
    user.iserv_uuid = None
    user.iserv_linked_at = None
    user.iserv_last_login_at = None


def touch_login(user: User) -> None:
    """Zeitpunkt der letzten IServ-Anmeldung festhalten."""
    user.iserv_last_login_at = datetime.now(timezone.utc)
