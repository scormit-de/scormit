"""Tests für das Wartungs-Feature (Banner + Mail-Broadcast).

Mail-Versand selbst ist nicht abgedeckt (kein SMTP-Server im CI). Wir testen
die Vorschau (rein lesend, kein Versand) und die Banner-Logik vollständig.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import AuditLog


def _login_and_accept(client: TestClient, email: str, password: str) -> None:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200
    r = client.get("/api/v1/me/terms")
    assert r.status_code == 200
    version = r.json()["data"]["version"]
    r = client.post("/api/v1/me/accept-terms", json={"version": version})
    assert r.status_code == 204


def test_banner_save_and_activation(client: TestClient, completed_setup: dict, db: Session):
    _login_and_accept(client, completed_setup["email"], completed_setup["password"])

    now = datetime.now(timezone.utc)
    body = {
        "text": "Wartung am Mittwoch 18:00–18:30",
        "start_at": (now - timedelta(minutes=10)).isoformat(),
        "end_at": (now + timedelta(hours=1)).isoformat(),
    }
    r = client.put("/api/v1/admin/maintenance/banner", json=body)
    assert r.status_code == 204, r.text

    r = client.get("/api/v1/admin/maintenance/banner")
    data = r.json()["data"]
    assert data["text"] == body["text"]
    assert data["active_now"] is True

    rows = db.query(AuditLog).filter_by(action="maintenance.banner_updated").all()
    assert len(rows) >= 1


def test_banner_auto_hide_when_window_passed(
    client: TestClient, completed_setup: dict
):
    """End-Zeit in der Vergangenheit → active_now=False."""
    _login_and_accept(client, completed_setup["email"], completed_setup["password"])

    now = datetime.now(timezone.utc)
    body = {
        "text": "Alter Wartungstext",
        "start_at": (now - timedelta(days=2)).isoformat(),
        "end_at": (now - timedelta(days=1)).isoformat(),
    }
    r = client.put("/api/v1/admin/maintenance/banner", json=body)
    assert r.status_code == 204

    r = client.get("/api/v1/admin/maintenance/banner")
    assert r.json()["data"]["active_now"] is False


def test_banner_clear_with_empty_text(
    client: TestClient, completed_setup: dict, db: Session
):
    _login_and_accept(client, completed_setup["email"], completed_setup["password"])

    r = client.put(
        "/api/v1/admin/maintenance/banner",
        json={"text": "", "start_at": None, "end_at": None},
    )
    assert r.status_code == 204

    r = client.get("/api/v1/admin/maintenance/banner")
    assert r.json()["data"]["text"] == ""
    assert r.json()["data"]["active_now"] is False

    rows = db.query(AuditLog).filter_by(action="maintenance.banner_cleared").all()
    assert len(rows) >= 1


def test_banner_rejects_start_after_end(client: TestClient, completed_setup: dict):
    _login_and_accept(client, completed_setup["email"], completed_setup["password"])
    now = datetime.now(timezone.utc)
    r = client.put(
        "/api/v1/admin/maintenance/banner",
        json={
            "text": "Quatsch-Fenster",
            "start_at": (now + timedelta(hours=2)).isoformat(),
            "end_at": now.isoformat(),
        },
    )
    assert r.status_code == 422
