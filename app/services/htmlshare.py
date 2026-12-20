"""HTML-Share-Anbindung (Stufe 6, ADR 0006): Partner-Schnittstelle ``/api/v1/partner/*``.

- Instanz: Adresse ``htmlshare_url`` und Partner-Schlüssel ``htmlshare_partner_key``
  (verschlüsselt in ``app_settings``), eingetragen vom Superadmin.
- Konto: ``users.htmlshare_link_ref`` aus dem Vorschlag ``POST /partner/links``.
  Gültig erst, wenn der HTML-Share-Admin bestätigt hat (Status ``confirmed``).
- Senden: neue Seite ``POST /partner/pages`` oder neue Version
  ``POST /partner/pages/{id}/versions``; ``courses.htmlshare_page_id`` merkt die Seite.

Alle Fehler kommen als ``HtmlShareError`` mit verständlicher deutscher Meldung.
"""
from __future__ import annotations

from dataclasses import dataclass

import httpx
from sqlalchemy.orm import Session

from . import settings as settings_service

TIMEOUT = httpx.Timeout(120.0, connect=10.0)

# Vom Test ersetzbar (httpx.MockTransport mit nachgebautem HTML-Share).
transport: httpx.BaseTransport | None = None

MESSAGES = {
    "PARTNER_APPS_DISABLED": "In HTML-Share sind Partner-Apps ausgeschaltet. Der HTML-Share-Admin muss sie einschalten.",
    "PARTNER_KEY_INVALID": "Der Partner-Schlüssel stimmt nicht. Bitte in HTML-Share einen neuen erzeugen und hier eintragen.",
    "PARTNER_KEY_EXPIRED": "Der Partner-Schlüssel ist abgelaufen. Bitte in HTML-Share erneuern und hier eintragen.",
    "PARTNER_USER_MISSING": "Dein Konto ist noch nicht mit HTML-Share verbunden.",
    "PARTNER_LINK_INVALID": "Die Verbindung zu HTML-Share gibt es nicht mehr. Bitte den Admin um eine neue Zuordnung.",
    "PARTNER_LINK_PENDING": "Die Verbindung zu HTML-Share wartet noch auf die Freigabe durch den HTML-Share-Admin.",
    "PARTNER_LINK_DISCONNECTED": "Die Verbindung zu HTML-Share wurde getrennt. Bitte den Admin um eine neue Zuordnung.",
    "PARTNER_ACTION_DENIED": "HTML-Share erlaubt Scormit diese Aktion nicht.",
    "SCOPE_DENIED": "Dein HTML-Share-Konto darf das nicht.",
    "RATE_LIMITED": "Zu viele Anfragen an HTML-Share. Bitte kurz warten und erneut versuchen.",
    "SCORM_DISABLED": "In HTML-Share sind SCORM-Pakete ausgeschaltet.",
    "SCORM_INVALID": "HTML-Share hat das Paket nicht als gültiges SCORM-Paket erkannt.",
    "SCORM_TOO_LARGE": "Das Paket ist für HTML-Share zu groß.",
    "FILE_TOO_LARGE": "Das Paket ist für HTML-Share zu groß.",
    "FILE_EMPTY": "Das Paket ist leer.",
    "QUOTA_EXCEEDED": "Dein Speicherplatz in HTML-Share reicht nicht. Lösche dort alte Seiten oder frag nach mehr Platz.",
    "EMAIL_INVALID": "Diese E-Mail-Adresse nimmt HTML-Share nicht an.",
    "NOT_FOUND": "HTML-Share kennt diese Seite oder Zuordnung nicht (mehr).",
}


class HtmlShareError(RuntimeError):
    def __init__(self, status: int, code: str, message: str | None = None):
        self.status = status
        self.code = code
        self.message = MESSAGES.get(code) or message or "HTML-Share hat die Anfrage abgelehnt."
        super().__init__(self.message)


@dataclass(frozen=True)
class Config:
    url: str
    key: str


def config(db: Session) -> Config | None:
    url = str(settings_service.get_scalar(db, "htmlshare_url", "") or "").strip().rstrip("/")
    key = str(settings_service.get_scalar(db, "htmlshare_partner_key", "") or "").strip()
    if not url or not key:
        return None
    return Config(url, key)


def configured(db: Session) -> bool:
    return config(db) is not None


def _request(db: Session, method: str, path: str, ref: str | None = None, **kwargs) -> httpx.Response:
    cfg = config(db)
    if cfg is None:
        raise HtmlShareError(409, "NOT_CONFIGURED", "HTML-Share ist auf dieser Instanz nicht eingerichtet.")
    headers = {"Authorization": f"Bearer {cfg.key}", "Accept": "application/json", "User-Agent": "Scormit"}
    if ref:
        headers["X-Partner-User"] = ref
    try:
        with httpx.Client(base_url=cfg.url, timeout=TIMEOUT, transport=transport, follow_redirects=False) as client:
            res = client.request(method, f"/api/v1/partner{path}", headers=headers, **kwargs)
    except httpx.HTTPError as exc:
        raise HtmlShareError(502, "UNREACHABLE", f"HTML-Share ist nicht erreichbar ({cfg.url}).") from exc
    if res.status_code >= 400:
        code, message = "HTTP_ERROR", None
        try:
            err = res.json()["error"]
            code, message = err.get("code", code), err.get("message")
        except (ValueError, KeyError, TypeError):
            pass
        if res.status_code == 401 and code == "HTTP_ERROR":
            code = "PARTNER_KEY_INVALID"
        raise HtmlShareError(res.status_code, code, message)
    return res


def _data(res: httpx.Response) -> dict:
    return res.json().get("data", {}) if res.content else {}


def whoami(db: Session) -> dict:
    return _data(_request(db, "GET", "/whoami"))


def limits(db: Session, ref: str) -> dict:
    return _data(_request(db, "GET", "/limits", ref))


def propose(db: Session, email: str) -> dict:
    return _data(_request(db, "POST", "/links", json={"email": email}))


def link(db: Session, ref: str) -> dict:
    return _data(_request(db, "GET", f"/links/{ref}"))


def disconnect(db: Session, ref: str) -> None:
    try:
        _request(db, "DELETE", f"/links/{ref}")
    except HtmlShareError as exc:
        if exc.code != "NOT_FOUND":
            raise


def create_page(db: Session, ref: str, data: bytes, filename: str, title: str) -> dict:
    return _data(_request(db, "POST", "/pages", ref, files={"file": (filename, data, "application/zip")},
                          data={"title": title[:200] or "Kurs"}))


def new_version(db: Session, ref: str, page_id: int, data: bytes, filename: str, note: str | None) -> dict:
    form = {"note": note[:200]} if note else {}
    return _data(_request(db, "POST", f"/pages/{page_id}/versions", ref,
                          files={"file": (filename, data, "application/zip")}, data=form))


def check_upload(lim: dict, size: int) -> None:
    """Vor dem Senden gegen /partner/limits prüfen (ADR 0006)."""
    mb = 1024 * 1024
    if not lim.get("scorm_enabled", False):
        raise HtmlShareError(409, "SCORM_DISABLED")
    allowed = [lim.get(k) for k in ("scorm_max_upload_mb", "max_upload_mb") if lim.get(k)]
    if allowed and size > min(allowed) * mb:
        raise HtmlShareError(413, "PACKAGE_TOO_LARGE",
                             f"Das Paket ({size / mb:.1f} MB) ist für HTML-Share zu groß (höchstens {min(allowed)} MB).")
    free = lim.get("free_mb")
    if free is not None and size > float(free) * mb:
        raise HtmlShareError(413, "QUOTA_EXCEEDED")
