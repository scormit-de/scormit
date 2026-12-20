"""Hosts im Wizard und in den Admin-Einstellungen.

Aus HTML-Share übernommen (Regression vom 04.11.2026 dort): Der Wizard darf
keine Adresse einer anderen Instanz vorbelegen. Scormit hat nur einen Host;
die Prüfungen gelten für ``share_host``.
"""
from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from app.services import settings as settings_repo

from .conftest import _prime_csrf

ADMIN = {
    "first_name": "Mia",
    "last_name": "Muster",
    "email": "mia@example.com",
    "password": "super-secret-pw",
}


def _branding(share: str, **extra) -> dict:
    return {
        "share_host": share,
        "app_name": "Scormit",
        "theme_color": "#0d6efd",
        **extra,
    }


@pytest.fixture
def own_host_client():
    """Client unter einer Domain, die nicht die der Bestands-Fixtures ist."""
    from app.main import app

    with TestClient(app, base_url="http://share.example.org") as c:
        _prime_csrf(c)
        yield c


def _wizard_branding_data(html: str) -> str:
    match = re.search(r"branding:\s*\{(.*?)\},", html, re.S)
    assert match, "branding-Objekt im Wizard nicht gefunden"
    return match.group(1)


def _start_wizard(c: TestClient) -> None:
    c.post("/api/v1/setup/welcome")
    r = c.post("/api/v1/setup/admin", json=ADMIN)
    assert r.status_code == 200, r.text


# --- Vorbelegung im Wizard ---------------------------------------------------


def test_wizard_prefills_share_host_from_request_host(own_host_client):
    html = own_host_client.get("/setup").text
    branding = _wizard_branding_data(html)
    assert 'share_host: "share.example.org"' in branding
    assert "pages_host" not in branding


def test_wizard_has_no_foreign_instance_hosts_as_values(own_host_client):
    """Adressen einer anderen Instanz dürfen nirgends mehr als Wert vorkommen."""
    html = own_host_client.get("/setup").text
    assert "example.net" not in html


def test_wizard_leaves_share_host_empty_when_called_by_ip(client):
    html = client.get("/setup", headers={"Host": "192.168.1.23:8000"}).text
    assert 'share_host: ""' in _wizard_branding_data(html)


def test_wizard_prefers_already_saved_hosts(own_host_client):
    """Ein Reload nach dem Branding-Schritt zeigt die gespeicherten Werte."""
    _start_wizard(own_host_client)
    r = own_host_client.post(
        "/api/v1/setup/branding",
        json=_branding("share.example.org"),
    )
    assert r.status_code == 200, r.text
    # Wizard bleibt bis zum Abschluss erreichbar.
    branding = _wizard_branding_data(own_host_client.get("/setup").text)
    assert 'share_host: "share.example.org"' in branding


# --- Schutz im Branding-Schritt ---------------------------------------------


def test_branding_rejects_share_host_other_than_request_host(own_host_client, db):
    _start_wizard(own_host_client)
    r = own_host_client.post(
        "/api/v1/setup/branding",
        json=_branding("scormit.test"),
    )
    assert r.status_code == 409
    err = r.json()["error"]
    assert err["code"] == "HOST_MISMATCH"
    assert err["field"] == "share_host"
    assert "share.example.org" in err["message"]
    assert settings_repo.get_scalar(db, "share_host") == ""
    assert settings_repo.get_scalar(db, "setup_step") == 3


def test_branding_accepts_mismatch_when_confirmed(client, db):
    """Aufruf per IP vor dem DNS-Eintrag: mit Bestätigung erlaubt."""
    _start_wizard(client)
    r = client.post(
        "/api/v1/setup/branding",
        headers={"Host": "192.168.1.23:8000"},
        json=_branding(
            "share.example.org", confirm_host_mismatch=True
        ),
    )
    assert r.status_code == 200, r.text
    db.expire_all()
    assert settings_repo.get_scalar(db, "share_host") == "share.example.org"


def test_branding_ignores_port_and_case_of_request_host(client):
    _start_wizard(client)
    r = client.post(
        "/api/v1/setup/branding",
        headers={"Host": "Share.Example.Org:443"},
        json=_branding(" SHARE.example.org "),
    )
    assert r.status_code == 200, r.text


@pytest.mark.parametrize(
    "bad", ["https://share.example.org", "share.example.org/", "share.example.org:8000", "share example"]
)
def test_branding_rejects_non_hostnames(own_host_client, bad):
    _start_wizard(own_host_client)
    r = own_host_client.post(
        "/api/v1/setup/branding", json=_branding(bad)
    )
    assert r.status_code == 422
    assert r.json()["error"]["field"] == "share_host"


def test_completed_setup_under_own_host_serves_static(own_host_client):
    """Der eigentliche Fehler: nach dem Abschluss lädt /static wieder."""
    _start_wizard(own_host_client)
    branding_data = _wizard_branding_data(own_host_client.get("/setup").text)
    share = re.search(r'share_host: "([^"]*)"', branding_data).group(1)
    r = own_host_client.post(
        "/api/v1/setup/branding", json=_branding(share)
    )
    assert r.status_code == 200, r.text
    own_host_client.post("/api/v1/setup/mail/skip")
    assert own_host_client.post("/api/v1/setup/finish").status_code == 200

    r = own_host_client.get("/static/css/homelab.css")
    assert r.status_code == 200


# --- Admin-Einstellungen -----------------------------------------------------


def test_admin_settings_ignore_empty_hosts(client, completed_setup, db):
    """Formular nicht geladen → leere Felder dürfen nichts überschreiben."""
    r = client.put(
        "/api/v1/admin/settings",
        json={"share_host": "  ", "app_name": "", "theme_color": "#0d6efd"},
    )
    assert r.status_code == 204, r.text
    db.expire_all()
    assert settings_repo.get_scalar(db, "share_host") == "scormit.test"
    assert settings_repo.get_scalar(db, "app_name") == "Scormit"
    assert client.get("/static/css/homelab.css").status_code == 200


def test_admin_settings_reject_share_host_change_to_foreign_host(client, completed_setup, db):
    r = client.put("/api/v1/admin/settings", json={"share_host": "share.example.org"})
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "HOST_MISMATCH"
    db.expire_all()
    assert settings_repo.get_scalar(db, "share_host") == "scormit.test"


def test_admin_settings_accept_confirmed_share_host_change(client, completed_setup, db):
    r = client.put(
        "/api/v1/admin/settings",
        json={"share_host": "share.example.org", "confirm_host_mismatch": True},
    )
    assert r.status_code == 204, r.text
    db.expire_all()
    assert settings_repo.get_scalar(db, "share_host") == "share.example.org"
    assert settings_repo.get_scalar(db, "confirm_host_mismatch") is None


def test_admin_settings_unchanged_share_host_saves_from_other_host(client, completed_setup, db):
    """Per IP aufgerufen: App-Name ändern, ohne die Subdomain anzufassen."""
    r = client.put(
        "/api/v1/admin/settings",
        headers={"Host": "192.168.1.23:8000"},
        json={
            "share_host": "scormit.test",
            "app_name": "Kurswerkstatt",
        },
    )
    assert r.status_code == 204, r.text
    db.expire_all()
    assert settings_repo.get_scalar(db, "app_name") == "Kurswerkstatt"
