"""Offene Punkte aus der Hilfe-Bestandsaufnahme (2026-11-20).

- Kurs kopieren darf jedes Mitglied, löschen nur Besitzer:innen (wie im Kursmenü)
- Schalter „Anmeldung mit E-Mail und Passwort für Lehrkräfte“ wirkt, ohne auszusperren
- Nutzungsbedingungen und Mails nennen den Namen der Instanz, nicht „HTMLShare“
- „Vorlage einfügen“ bekommt die echte Vorlage
"""
from __future__ import annotations

import asyncio

from app.services import legal, mail
from app.services import settings as settings_repo


def _course(client, title="Kurs"):
    r = client.post("/api/v1/courses", json={"title": title})
    assert r.status_code == 201, r.text
    return r.json()["data"]["course"]["id"]


def test_copy_any_member_delete_owner_only(client, make_teacher):
    cid = _course(client, "Brüche")
    viewer, _ = make_teacher(email="leser@example.com")
    editor, _ = make_teacher(first="Eda", email="eda@example.com")
    client.post(f"/api/v1/courses/{cid}/members", json={"email": "leser@example.com", "role": "viewer"})
    client.post(f"/api/v1/courses/{cid}/members", json={"email": "eda@example.com", "role": "editor"})

    r = viewer.post(f"/api/v1/courses/{cid}/duplicate")
    assert r.status_code == 201, r.text
    assert r.json()["data"]["role"] == "owner"
    assert r.json()["data"]["course"]["title"] == "Kopie von Brüche"

    for other in (viewer, editor):
        r = other.delete(f"/api/v1/courses/{cid}")
        assert r.status_code == 403, r.text
    assert client.delete(f"/api/v1/courses/{cid}").status_code == 204
    assert editor.get(f"/api/v1/courses/{cid}").status_code == 404


def test_local_login_switch(client, db, make_teacher):
    make_teacher(email="lehrkraft@example.com")
    _, admin_id = make_teacher(first="Ali", email="ali@example.com")
    client.put(f"/api/v1/admin/users/{admin_id}", json={"role": "admin"})

    # Ohne IServ lässt sich die Passwort-Anmeldung nicht abschalten.
    r = client.patch("/api/v1/admin/settings", json={"local_login_enabled": False})
    assert r.status_code == 422, r.text
    assert r.json()["error"]["field"] == "local_login_enabled"
    db.expire_all()
    assert settings_repo.get_scalar(db, "local_login_enabled", True) is True

    # Abgeschaltet (z. B. mit IServ): Lehrkräfte nicht, Admins und Superadmin schon.
    settings_repo.set_value(db, "local_login_enabled", False)
    db.commit()
    r = client.post("/api/v1/auth/login", json={"email": "lehrkraft@example.com", "password": "teacher-pw-12345"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "LOCAL_LOGIN_DISABLED"
    r = client.post("/api/v1/auth/login", json={"email": "ali@example.com", "password": "teacher-pw-12345"})
    assert r.status_code == 200, r.text
    r = client.post("/api/v1/auth/login", json={"email": "admin@example.com", "password": "test-admin-pw-12345"})
    assert r.status_code == 200, r.text

    # Falsches Passwort verrät nicht, dass die Anmeldung abgeschaltet ist.
    r = client.post("/api/v1/auth/login", json={"email": "lehrkraft@example.com", "password": "falsch-falsch-1"})
    assert r.status_code == 401


def test_terms_template_uses_app_name(client, db, completed_setup):
    settings_repo.set_value(db, "app_name", "Lernmodule Musterschule")
    settings_repo.delete(db, "terms_text")
    db.commit()
    state = legal.get_current_terms(db)
    db.commit()
    assert "HTMLShare" not in state.text
    assert "Lernmodule Musterschule" in state.text

    data = client.get("/api/v1/admin/legal/terms").json()["data"]
    assert "Lernmodule Musterschule" in data["default_text"]
    assert "HTMLShare" not in data["default_text"]
    html = client.get("/admin/nutzungsbedingungen").text
    assert "this.defaultText" in html and "Hier den Text aus dem Default" not in html


def test_mails_use_app_name_and_ttl(db, completed_setup, monkeypatch):
    sent = []

    async def fake_send(_db, *, subject, recipients, body_html):
        sent.append((subject, body_html))

    monkeypatch.setattr(mail, "send", fake_send)
    settings_repo.set_value(db, "app_name", "Scormit Gäste")
    settings_repo.set_value(db, "user_token_invite_ttl_hours", 48)
    db.commit()
    asyncio.run(mail.send_invite(db, recipient="a@example.com", first_name="<b>Ana</b>", invite_url="https://x/i"))
    asyncio.run(mail.send_reset(db, recipient="a@example.com", first_name="Ana", reset_url="https://x/r"))
    asyncio.run(mail.send_test(db, recipient="a@example.com"))
    subjects = [s for s, _ in sent]
    assert subjects == ["Einladung zu Scormit Gäste", "Passwort zurücksetzen — Scormit Gäste", "Scormit Gäste — SMTP-Test"]
    assert all("HTMLShare" not in body for _, body in sent)
    assert "2 Tage gültig" in sent[0][1] and "7 Tage gültig" in sent[1][1]
    assert "<b>Ana</b>" not in sent[0][1]


def test_admin_pages_fixed_texts(client, completed_setup):
    assert "Speicher je Konto" not in client.get("/admin/settings").text
    assert 'data-hs="iserv-unlink"' in client.get("/admin/users").text
    assert "Registrierung &amp; Rechtliches" in client.get("/admin/einladungen").text
    perms = client.get("/admin/permissions").text
    assert "if (role === 'superadmin') return true;" in perms
    assert "update_right" not in client.get("/profil").text
