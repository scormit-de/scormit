"""Repo für ``app_settings`` — Key-Value-Store mit optionaler Verschlüsselung.

Sensible Werte (z. B. ``mail_password``) werden als ``{"enc": "<aes-gcm>"}``
abgelegt; ``get`` und ``set_sensitive`` kümmern sich um die Symmetrie. So
liegt nie Klartext in der DB.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import delete as sa_delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from ..models import AppSetting
from . import crypto

SENSITIVE_KEYS = {"mail_password", "iserv_client_secret", "git_remote_token", "htmlshare_partner_key"}

# Pflicht-Defaults — werden vom Setup-Wizard überschrieben. Der Host ist
# bewusst leer: dieselbe Codebasis läuft auf mehreren Instanzen (Schul- und
# Gäste-Instanz), keine darf die Adresse der anderen erben.
# Schlüssel und Bedeutung: docs/hilfe/admin/konfiguration.md.
DEFAULTS: dict[str, Any] = {
    "setup_complete": False,
    # Öffentlicher Host der App (z. B. scormit.example.org); Name aus HTML-Share übernommen.
    "share_host": "",
    "app_name": "Scormit",
    "theme_color": "#0d6efd",
    "user_token_invite_ttl_hours": 24 * 7,
    "user_token_reset_ttl_hours": 24 * 7,
    "mail_configured": False,
    # IServ-Anmeldung (ADR 0003 in HTML-Share). Aus bis der Superadmin sie
    # einschaltet — eine halb konfigurierte Anbindung zeigt keinen Knopf.
    "iserv_enabled": False,
    "iserv_issuer": "",
    "iserv_client_id": "",
    "iserv_autocreate": False,
    "iserv_teacher_markers": "lehrer,teacher,kollegium",
    # Lokale Konten (Passwort-Anmeldung) für Lehrkräfte. Der Break-Glass-
    # Superadmin kann sich immer lokal anmelden.
    "local_login_enabled": True,
    # Selbstregistrierung per Einladungscode (Gäste-Instanz). Aus, bis der
    # Admin sie einschaltet.
    "signup_codes_enabled": False,
    # Impressum/Datenschutz; leer = keine Seite und kein Link.
    "imprint_text": "",
    "privacy_text": "",
    # Löschfrist für audit_log (IP, User-Agent) in Tagen; 0 = nie löschen.
    "audit_retention_days": 0,
    # API-Tokens instanzweit; aus = keine neuen Tokens, vorhandene werden
    # abgewiesen, aber nicht gelöscht.
    "api_tokens_enabled": True,
    # Admin-Scopes per Token (F4): höchstens so viele Tage gültig, nur mit 2FA.
    "admin_token_max_days": 30,
    # MCP-Endpunkt für KI-Assistenten (Stufe 7, ADR 0004). Aus, bis der
    # Superadmin ihn einschaltet; wirksam nur zusammen mit api_tokens_enabled.
    "mcp_enabled": False,
    # H5P-Block (ADR 0002). Wirksam nur mit H5P_SERVICE_TOKEN in der .env.
    "h5p_enabled": True,
    "h5p_allowed_types": [
        "H5P.MultiChoice", "H5P.TrueFalse", "H5P.Blanks", "H5P.DragQuestion",
        "H5P.DragText", "H5P.MarkTheWords", "H5P.InteractiveVideo", "H5P.Accordion",
        "H5P.Dialogcards", "H5P.ImageHotspots", "H5P.QuestionSet",
    ],
    # Exportformate (Stufe 3).
    "export_formats": ["scorm12", "scorm2004", "html"],
    "media_max_mb": 10,
    # Video/Audio (Stufe 9a): Größe je Datei und ob Umwandeln angeboten wird.
    "media_av_max_mb": 100,
    "media_convert_enabled": True,
    # Konto-Sicherung (Stufe 9c).
    "backups_enabled": True,
    "backup_auto_enabled": True,
    "backup_max_mb": 500,
    "backup_max_per_day": 3,
    "backup_retention_days": 7,
    # Git-Spiegel der Kursversionen (ADR 0003, F10).
    "git_mirror_enabled": True,
    "git_remote_url": "",
    # HTML-Share-Anbindung (ADR 0006, Stufe 6).
    "htmlshare_url": "",
    # Zwei-Faktor-Anmeldung für den Admin-Bereich: off/optional/required.
    # Gültigkeit der Bestätigung in Minuten (5–480), gleitend.
    "admin_2fa_policy": "off",
    "admin_2fa_window_minutes": 30,
}


def _decrypt_if_needed(key: str, value: Any) -> Any:
    """Wenn Wert als ``{"enc": "..."}`` markiert, transparent entschlüsseln."""
    if isinstance(value, dict) and "enc" in value:
        return crypto.decrypt(value["enc"])
    return value


def get(db: Session, key: str, default: Any = None) -> Any:
    """Wert lesen. Default kommt aus ``DEFAULTS`` oder dem expliziten Argument."""
    row = db.execute(select(AppSetting).where(AppSetting.key == key)).scalar_one_or_none()
    if row is None:
        return DEFAULTS.get(key, default)
    return _decrypt_if_needed(key, row.value)


def get_many(db: Session, keys: list[str]) -> dict[str, Any]:
    """Mehrere Keys auf einmal lesen — befüllt fehlende mit ``DEFAULTS``."""
    rows = db.execute(
        select(AppSetting).where(AppSetting.key.in_(keys))
    ).scalars().all()
    out = {key: DEFAULTS.get(key) for key in keys}
    for row in rows:
        out[row.key] = _decrypt_if_needed(row.key, row.value)
    return out


def set_value(
    db: Session,
    key: str,
    value: Any,
    *,
    actor_user_id: int | None = None,
) -> None:
    """Schreibe einen Setting-Wert; verschlüsselt sensible Keys automatisch."""
    if key in SENSITIVE_KEYS and value is not None:
        stored = {"enc": crypto.encrypt(str(value))}
    else:
        stored = value if isinstance(value, dict) else {"v": value}
    # UPSERT (Postgres ON CONFLICT DO UPDATE)
    stmt = (
        pg_insert(AppSetting)
        .values(key=key, value=stored, updated_by=actor_user_id)
        .on_conflict_do_update(
            index_elements=[AppSetting.key],
            set_={"value": stored, "updated_by": actor_user_id},
        )
    )
    db.execute(stmt)


def delete(db: Session, key: str) -> None:
    """Setting entfernen; danach gilt wieder der Default aus ``DEFAULTS``."""
    db.execute(sa_delete(AppSetting).where(AppSetting.key == key))


def get_scalar(db: Session, key: str, default: Any = None) -> Any:
    """Lese einen skalaren Wert, der entweder als ``{"v": x}`` oder direkt abgelegt ist."""
    val = get(db, key, default)
    if isinstance(val, dict) and "v" in val:
        return val["v"]
    return val


def is_setup_complete(db: Session) -> bool:
    """Wird vom Wizard-Redirect und der Nutzungsbedingungs-Prüfung ausgewertet."""
    return bool(get_scalar(db, "setup_complete", False))


def mark_setup_complete(db: Session, actor_user_id: int | None = None) -> None:
    set_value(db, "setup_complete", True, actor_user_id=actor_user_id)
