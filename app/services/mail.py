"""Mail-Service — liest SMTP-Konfig aus ``app_settings``.

fastapi-mail wird pro Aufruf instanziert, damit der Wizard im laufenden
Container die Konfig ändern kann, ohne Restart.

Bei SMTP-Fehlern wird die Exception nach oben gereicht; der Aufrufer
entscheidet, ob ein Fallback-Link im UI angezeigt wird.

Alle ``send_*``-Funktionen sind durch einen Timeout (Default 8 s)
geschützt, damit ein hängender SMTP-Server keine Web-Requests blockiert.
"""
from __future__ import annotations

import asyncio
from html import escape as html_escape
import logging
from typing import Any, Iterable, Literal

from fastapi_mail import (
    ConnectionConfig,
    FastMail,
    MessageSchema,
    MessageType,
    MultipartSubtypeEnum,
)
from pydantic import EmailStr
from sqlalchemy.orm import Session

from . import settings as settings_repo

log = logging.getLogger(__name__)

SEND_TIMEOUT_SECONDS = 8.0


class MailNotConfigured(RuntimeError):
    """Wird geworfen, wenn SMTP-Werte fehlen — Caller zeigt Fallback-Link."""


class MailSendFailed(RuntimeError):
    """Wird geworfen, wenn der Versand fehlschlägt oder timeoutet."""


# Verschlüsselung der SMTP-Verbindung. ``mail_security`` ersetzt das frühere
# Häkchen ``mail_starttls``; fehlt der neue Schlüssel, gilt die alte Bedeutung
# (true → STARTTLS, false → SSL/TLS), damit bestehende Instanzen nach dem
# Update ohne Migration genauso versenden wie vorher.
MailSecurity = Literal["starttls", "ssl", "none"]
MAIL_SECURITY_VALUES: tuple[str, ...] = ("starttls", "ssl", "none")


def resolve_security(security: Any, starttls: Any = None) -> str:
    """Effektive Verschlüsselung aus ``mail_security`` bzw. ``mail_starttls``."""
    if security in MAIL_SECURITY_VALUES:
        return security
    if starttls is False:
        return "ssl"
    return "starttls"


def credentials_complete(user: Any, password: Any) -> bool:
    """Benutzer und Passwort gibt es nur gemeinsam — oder beide gar nicht."""
    return bool(user) == bool(password)


def _scalar(v):
    return v.get("v") if isinstance(v, dict) and "v" in v else v


def load_settings(db: Session) -> dict[str, Any]:
    """SMTP-Werte aus ``app_settings`` mit effektiver Verschlüsselung."""
    rows = settings_repo.get_many(
        db,
        [
            "mail_host",
            "mail_port",
            "mail_user",
            "mail_password",
            "mail_from",
            "mail_starttls",
            "mail_security",
            "app_name",
        ],
    )
    return {
        "host": _scalar(rows.get("mail_host")),
        "port": _scalar(rows.get("mail_port")),
        "user": _scalar(rows.get("mail_user")),
        # bereits entschlüsselt durch settings.get_many
        "password": _scalar(rows.get("mail_password")),
        "from_addr": _scalar(rows.get("mail_from")),
        "security": resolve_security(
            _scalar(rows.get("mail_security")), _scalar(rows.get("mail_starttls"))
        ),
        "app_name": _scalar(rows.get("app_name")) or "Scormit",
    }


def is_configured(values: dict[str, Any]) -> bool:
    """Reicht das für einen Versand? Zugangsdaten sind optional, aber gepaart."""
    return bool(
        values.get("host")
        and values.get("port")
        and values.get("from_addr")
        and credentials_complete(values.get("user"), values.get("password"))
    )


def build_connection_config(values: dict[str, Any]) -> ConnectionConfig:
    """fastapi-mail-Config aus den geladenen Werten.

    Ohne Benutzer und Passwort meldet sich die App nicht an
    (``USE_CREDENTIALS=False``) — für einen Relay im eigenen Netz, der nach
    Absender-IP annimmt.
    """
    if not is_configured(values):
        raise MailNotConfigured("Mail-Server ist noch nicht eingerichtet.")
    security = values["security"]
    use_credentials = bool(values.get("user"))
    return ConnectionConfig(
        MAIL_USERNAME=values.get("user") or "",
        MAIL_PASSWORD=values.get("password") or "",
        MAIL_FROM=values["from_addr"],
        MAIL_PORT=int(values["port"]),
        MAIL_SERVER=values["host"],
        MAIL_STARTTLS=security == "starttls",
        MAIL_SSL_TLS=security == "ssl",
        MAIL_FROM_NAME=values.get("app_name") or "Scormit",
        USE_CREDENTIALS=use_credentials,
        VALIDATE_CERTS=True,
    )


def _build_config(db: Session) -> ConnectionConfig:
    """Lade SMTP-Werte aus ``app_settings`` und baue eine fastapi-mail-Config."""
    return build_connection_config(load_settings(db))


async def send(
    db: Session,
    *,
    subject: str,
    recipients: Iterable[EmailStr],
    body_html: str,
    body_text: str | None = None,
    timeout: float = SEND_TIMEOUT_SECONDS,
) -> None:
    """Verschicke eine Mail mit Timeout.

    - ``MailNotConfigured`` wenn SMTP-Werte fehlen
    - ``MailSendFailed`` wenn Timeout oder Connection-Fehler

    Mit ``body_text`` geht die Mail als ``multipart/alternative`` raus.
    fastapi-mail hängt ``alternative_body`` *hinter* ``body`` an, und in
    ``multipart/alternative`` gilt der letzte Teil als der bevorzugte —
    deshalb steht der Text in ``body`` und das HTML in ``alternative_body``.
    """
    config = _build_config(db)
    if body_text:
        message = MessageSchema(
            subject=subject,
            recipients=list(recipients),
            body=body_text,
            alternative_body=body_html,
            subtype=MessageType.plain,
            multipart_subtype=MultipartSubtypeEnum.alternative,
        )
    else:
        message = MessageSchema(
            subject=subject,
            recipients=list(recipients),
            body=body_html,
            subtype=MessageType.html,
        )
    try:
        await asyncio.wait_for(
            FastMail(config).send_message(message), timeout=timeout
        )
    except MailNotConfigured:
        raise
    except asyncio.TimeoutError as exc:
        log.warning(
            "Mail-Versand an %s nach %ss abgebrochen", list(recipients), timeout
        )
        raise MailSendFailed(f"SMTP-Server hat nicht innerhalb von {timeout}s geantwortet.") from exc
    except Exception as exc:
        log.warning("Mail-Versand an %s fehlgeschlagen: %s", list(recipients), exc)
        raise MailSendFailed(str(exc)[:200]) from exc


def _name(db: Session) -> str:
    return str(settings_repo.get_scalar(db, "app_name", "Scormit") or "Scormit")


def _valid_for(db: Session, key: str) -> str:
    """„7 Tage“ bzw. „48 Stunden“ aus der eingestellten Gültigkeit der Links."""
    hours = int(settings_repo.get_scalar(db, key, 168) or 168)
    if hours % 24 == 0:
        days = hours // 24
        return f"{days} Tag{'e' if days != 1 else ''}"
    return f"{hours} Stunde{'n' if hours != 1 else ''}"


async def send_test(db: Session, *, recipient: EmailStr) -> None:
    """SMTP-Live-Test-Mail mit kurzer Standard-Nachricht."""
    name = html_escape(_name(db))
    html = (
        f"<p>Diese Test-Mail bestätigt, dass {name} deinen SMTP-Server "
        "korrekt erreichen kann.</p>"
        "<p>Wenn du sie erhältst, ist die Mail-Integration funktionsfähig.</p>"
    )
    await send(db, subject=f"{_name(db)} — SMTP-Test", recipients=[recipient], body_html=html)


async def send_invite(
    db: Session, *, recipient: EmailStr, first_name: str, invite_url: str
) -> None:
    """Einladungsmail mit Token-Link."""
    name = _name(db)
    subject = f"Einladung zu {name}"
    greeting = html_escape(first_name.strip() or "zusammen")
    html = f"""<p>Hallo {greeting},</p>
<p>du wurdest zu {html_escape(name)} eingeladen. Klicke auf den folgenden Link,
um dein Passwort festzulegen:</p>
<p><a href="{invite_url}">{invite_url}</a></p>
<p>Der Link ist {_valid_for(db, "user_token_invite_ttl_hours")} gültig. Wenn du diese Einladung nicht erwartet hast,
kannst du sie ignorieren.</p>
"""
    await send(db, subject=subject, recipients=[recipient], body_html=html)


async def send_reset(
    db: Session, *, recipient: EmailStr, first_name: str, reset_url: str
) -> None:
    """Passwort-Reset-Mail."""
    name = _name(db)
    subject = f"Passwort zurücksetzen — {name}"
    greeting = html_escape(first_name.strip() or "zusammen")
    html = f"""<p>Hallo {greeting},</p>
<p>für dein Konto bei {html_escape(name)} wurde ein Passwort-Reset ausgelöst. Klicke auf
den folgenden Link, um ein neues Passwort festzulegen:</p>
<p><a href="{reset_url}">{reset_url}</a></p>
<p>Der Link ist {_valid_for(db, "user_token_reset_ttl_hours")} gültig. Wenn du dies nicht angefordert hast, melde
dich bitte umgehend beim Administrator deiner Schule.</p>
"""
    await send(db, subject=subject, recipients=[recipient], body_html=html)


# --- Maintenance-Broadcast --------------------------------------------------

import asyncio as _asyncio

from fastapi.templating import Jinja2Templates as _Jinja2Templates

_mail_templates = _Jinja2Templates(directory="app/templates")


def render_maintenance(
    db: Session,
    *,
    subject: str,
    window_start_local: str,
    window_end_local: str,
    note: str | None,
) -> tuple[str, str]:
    """Rendere HTML+Plain-Body aus dem Maintenance-Template.

    Die ``*_local``-Zeiten kommen bereits formatiert vom Caller (z. B. als
    ``21.05.2026 18:00 Uhr (UTC+02:00)``) — die Mail kennt keine Zeitzone des
    Empfängers, daher fällt die Verantwortung dem Admin zu.
    """
    app_name = _name(db)
    ctx = {
        "subject": subject,
        "window_start_local": window_start_local,
        "window_end_local": window_end_local,
        "note": (note or "").strip() or None,
        "app_name": app_name,
    }
    env = _mail_templates.env
    html_tpl = env.get_template("mail/maintenance.html")
    text_tpl = env.get_template("mail/maintenance.txt")
    return html_tpl.render(**ctx), text_tpl.render(**ctx)


def render_changelog(
    db: Session,
    *,
    subject: str,
    body: str,
) -> tuple[str, str]:
    """Rendere HTML+Plain-Body der Update-Info-Mail (Changelog).

    Jede nicht-leere Zeile von ``body`` wird als Aufzählungspunkt
    interpretiert. Enthält ``body`` keine verwertbaren Zeilen, fällt das
    Template auf einen normalen Absatz zurück.
    """
    app_name = _name(db)
    items = [line.strip() for line in body.splitlines() if line.strip()]
    ctx = {
        "subject": subject,
        "body": body.strip(),
        "items": items,
        "app_name": app_name,
    }
    env = _mail_templates.env
    html_tpl = env.get_template("mail/changelog.html")
    text_tpl = env.get_template("mail/changelog.txt")
    return html_tpl.render(**ctx), text_tpl.render(**ctx)


async def send_broadcast(
    db: Session,
    *,
    subject: str,
    recipients: list[str],
    body_html: str,
    batch_size: int = 30,
    pause_seconds: float = 1.0,
    max_retries: int = 3,
) -> dict:
    """Verschicke die identische Mail in BCC-Batches an viele Empfänger.

    Personalisierung pro Empfänger ist bewusst nicht implementiert — die
    Mail nutzt eine neutrale Anrede ("Hallo zusammen"). Pro Batch bis zu
    ``max_retries`` Versuche mit Exponential-Backoff (2/4/8 s). Bei
    persistentem Fehler zählen alle Empfänger des Batches als ``failed``.

    Returns ``{sent, failed, errors[:5]}``.
    """
    sent = 0
    failed = 0
    errors: list[str] = []
    config = _build_config(db)
    fm = FastMail(config)

    for i in range(0, len(recipients), batch_size):
        batch = recipients[i : i + batch_size]
        message = MessageSchema(
            subject=subject,
            recipients=[],
            bcc=batch,
            body=body_html,
            subtype=MessageType.html,
        )
        delivered = False
        for attempt in range(max_retries):
            try:
                await _asyncio.wait_for(
                    fm.send_message(message), timeout=SEND_TIMEOUT_SECONDS * 4
                )
                delivered = True
                break
            except Exception as exc:  # noqa: BLE001 — Mail-Fehler aller Art
                if attempt + 1 == max_retries:
                    if len(errors) < 5:
                        errors.append(str(exc)[:200])
                else:
                    await _asyncio.sleep(2 ** (attempt + 1))
        if delivered:
            sent += len(batch)
        else:
            failed += len(batch)
        # Pause zwischen Batches, um SMTP-Server zu schonen.
        if i + batch_size < len(recipients):
            await _asyncio.sleep(pause_seconds)

    return {"sent": sent, "failed": failed, "errors": errors}
