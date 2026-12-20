"""IServ-Anmeldung: Claim-Auswertung, Ergebnismatrix, Verknüpfung (HTMLShare ADR 0003).

Ohne Netz: ``oidc.authorization_url`` und ``oidc.exchange_code`` werden
ersetzt. Geprüft wird, was die App aus den Claims *macht* — das Protokoll
selbst ist Sache der Bibliothek und gehört nicht in einen App-Test.
"""
from __future__ import annotations

import time

import pytest

from app.models import User
from app.services import iserv as iserv_service
from app.services import oidc
from app.services import settings as settings_repo
from app.services.crypto import hash_password

ISSUER = "https://schule.example.org"
STATE = "test-state-123"
VERIFIER = "test-verifier-456"


# --- Claim-Auswertung (rein, ohne DB) ---------------------------------------

@pytest.mark.parametrize(
    "claims",
    [
        {"roles": ["ROLE_TEACHER", "lehrer"]},
        {"iserv:roles": ["Lehrer"]},
        {"iserv_groups": {"g1": "Kollegium"}},
        {"groups": [{"act": "lehrer", "name": "Lehrkräfte"}]},
    ],
)
def test_lehrkraft_wird_in_jeder_schreibweise_erkannt(claims):
    """IServ liefert Rollen und Gruppen in wechselnden Formen und Namen."""
    assert oidc.looks_like_teacher(claims, ["lehrer", "teacher", "kollegium"])


@pytest.mark.parametrize(
    "claims",
    [
        {"groups": [{"act": "5a", "name": "Klasse 5a"}]},
        {"roles": ["ROLE_STUDENT"]},
        {},
    ],
)
def test_ohne_kennzeichen_keine_lehrkraft(claims):
    assert not oidc.looks_like_teacher(claims, ["lehrer", "teacher", "kollegium"])


def test_leere_markerliste_erkennt_niemanden():
    """Sonst würde ein leeres Einstellungsfeld jedes Konto durchlassen."""
    assert not oidc.looks_like_teacher({"roles": ["Lehrer"]}, [])


def test_uuid_schlaegt_sub():
    """Die UUID bleibt stabil, wenn sich der Anmeldename ändert."""
    assert oidc.subject_of({"sub": "mmuster", "iserv:uuid": "u-1"}) == "u-1"
    assert oidc.subject_of({"sub": "mmuster"}) == "mmuster"
    assert oidc.subject_of({}) is None


@pytest.mark.parametrize(
    "claims,erwartet",
    [
        ({"given_name": "Maja", "family_name": "Muster"}, ("Maja", "Muster")),
        ({"name": "Maja Muster"}, ("Maja", "Muster")),
        ({"name": "Maja"}, ("Maja", "Konto")),
        ({}, ("IServ", "Lehrkraft")),
    ],
)
def test_namen_haben_rueckfallebenen(claims, erwartet):
    assert oidc.name_parts(claims) == erwartet


# --- Flow-Cookies -----------------------------------------------------------

def test_flow_cookie_haelt_und_verfaellt():
    blob = iserv_service.pack({"state": STATE})
    assert iserv_service.unpack(blob)["state"] == STATE
    assert iserv_service.unpack(None) is None
    assert iserv_service.unpack("kein-gueltiger-blob") is None


def test_abgelaufenes_flow_cookie_gilt_nicht(monkeypatch):
    """Auf Max-Age allein ist kein Verlass — ein Replay käme sonst durch."""
    jetzt = time.time()
    blob = iserv_service.pack({"state": STATE})
    monkeypatch.setattr(time, "time", lambda: jetzt + 10_000)
    assert iserv_service.unpack(blob) is None


# --- Fixtures für die Rundreise ---------------------------------------------

@pytest.fixture
def iserv_aktiv(db, monkeypatch):
    """IServ konfiguriert + eingeschaltet, Weiterleitung ohne Netz.

    Gibt eine Funktion zurück, mit der ein Test die Claims setzt, die IServ
    zurückliefern soll.
    """
    settings_repo.set_value(db, "iserv_enabled", True)
    settings_repo.set_value(db, "iserv_issuer", ISSUER)
    settings_repo.set_value(db, "iserv_client_id", "htmlshare")
    settings_repo.set_value(db, "iserv_client_secret", "geheim")
    settings_repo.set_value(db, "iserv_teacher_markers", "lehrer,teacher,kollegium")
    db.commit()

    monkeypatch.setattr(
        oidc,
        "authorization_url",
        lambda issuer, client_id, redirect_uri: (
            f"{issuer}/iserv/oauth/v2/auth",
            STATE,
            VERIFIER,
        ),
    )

    def claims_setzen(claims: dict) -> None:
        monkeypatch.setattr(oidc, "exchange_code", lambda **kwargs: claims)

    return claims_setzen


def _selbstanlage(db, an: bool = True) -> None:
    settings_repo.set_value(db, "iserv_autocreate", an)
    db.commit()


def _rundreise(client, claims_setzen, claims: dict, flow: str = "login"):
    """Start → IServ (übersprungen) → Rückkehr. Liefert die Callback-Antwort."""
    claims_setzen(claims)
    start = client.get(f"/auth/iserv/start?flow={flow}", follow_redirects=False)
    assert start.status_code == 303
    return client.get(
        f"/auth/iserv/callback?code=abc&state={STATE}", follow_redirects=False
    )


LEHRKRAFT = {
    "iserv:uuid": "uuid-neu",
    "email": "neu@schule.example.org",
    "given_name": "Nina",
    "family_name": "Neu",
    "iserv:roles": ["Lehrer"],
}


# --- Weg 4: Selbstanlage ----------------------------------------------------

def test_lehrkraft_ohne_konto_wird_angelegt(client, completed_setup, db, iserv_aktiv):
    _selbstanlage(db, True)
    client.cookies.delete("session")

    antwort = _rundreise(client, iserv_aktiv, LEHRKRAFT)

    assert antwort.status_code == 303
    assert antwort.headers["location"] == "/dashboard"
    ich = client.get("/api/v1/me").json()["data"]
    assert ich["email"] == "neu@schule.example.org"
    assert ich["role"] == "teacher"          # IServ vergibt nie Admin-Rechte
    assert ich["is_iserv_linked"] is True
    assert ich["is_pending"] is False        # kein Passwort, trotzdem nicht offen


def test_selbstanlage_aus_verweist_auf_verknuepfung(
    client, completed_setup, db, iserv_aktiv
):
    _selbstanlage(db, False)
    client.cookies.delete("session")

    antwort = _rundreise(client, iserv_aktiv, LEHRKRAFT)

    assert antwort.headers["location"] == "/?iserv_error=not_linked"
    assert client.get("/api/v1/me").status_code == 401


def test_ohne_lehrkraft_kennzeichen_kein_konto(client, completed_setup, db, iserv_aktiv):
    _selbstanlage(db, True)
    client.cookies.delete("session")

    antwort = _rundreise(
        client, iserv_aktiv, {**LEHRKRAFT, "iserv:roles": ["ROLE_STUDENT"]}
    )

    assert antwort.headers["location"] == "/?iserv_error=no_teacher_role"
    assert db.query(User).filter(User.email == "neu@schule.example.org").count() == 0


def test_ohne_email_wird_kein_konto_erfunden(client, completed_setup, db, iserv_aktiv):
    """Eine erfundene Adresse würde Einladungen und Reset still brechen."""
    _selbstanlage(db, True)
    client.cookies.delete("session")
    claims = {k: v for k, v in LEHRKRAFT.items() if k != "email"}

    antwort = _rundreise(client, iserv_aktiv, claims)

    assert antwort.headers["location"] == "/?iserv_error=no_email"


# --- Weg 3: Anmelden --------------------------------------------------------

def test_verknuepftes_konto_meldet_sich_an(client, completed_setup, db, iserv_aktiv):
    konto = db.query(User).filter(User.email == completed_setup["email"]).one()
    iserv_service.link(konto, "uuid-admin")
    db.commit()
    client.cookies.delete("session")

    antwort = _rundreise(
        client, iserv_aktiv, {**LEHRKRAFT, "iserv:uuid": "uuid-admin"}
    )

    assert antwort.headers["location"] == "/dashboard"
    assert client.get("/api/v1/me").json()["data"]["email"] == completed_setup["email"]


def test_deaktiviertes_konto_kommt_nicht_hinein(client, completed_setup, db, iserv_aktiv):
    konto = db.query(User).filter(User.email == completed_setup["email"]).one()
    iserv_service.link(konto, "uuid-admin")
    konto.is_active = False
    db.commit()
    client.cookies.delete("session")

    antwort = _rundreise(
        client, iserv_aktiv, {**LEHRKRAFT, "iserv:uuid": "uuid-admin"}
    )

    assert antwort.headers["location"] == "/?iserv_error=inactive"


def test_falscher_state_bricht_ab(client, completed_setup, db, iserv_aktiv):
    """Schutz gegen untergeschobene Rückläufer (CSRF auf den Anmeldeweg)."""
    client.cookies.delete("session")
    iserv_aktiv(LEHRKRAFT)
    client.get("/auth/iserv/start?flow=login", follow_redirects=False)

    antwort = client.get(
        "/auth/iserv/callback?code=abc&state=fremd", follow_redirects=False
    )

    assert antwort.headers["location"] == "/?iserv_error=state"


def test_ohne_flow_cookie_kein_callback(client, completed_setup, db, iserv_aktiv):
    client.cookies.delete("session")
    antwort = client.get(
        f"/auth/iserv/callback?code=abc&state={STATE}", follow_redirects=False
    )
    assert antwort.headers["location"] == "/?iserv_error=state"


# --- Weg 2: E-Mail-Treffer mit Passwort-Bestätigung -------------------------

def test_email_treffer_fragt_nach_passwort(client, completed_setup, db, iserv_aktiv):
    """Automatisch zu verbinden hieße: fremdes IServ-Konto, fremdes Konto."""
    _selbstanlage(db, True)
    client.cookies.delete("session")
    claims = {**LEHRKRAFT, "email": completed_setup["email"]}

    antwort = _rundreise(client, iserv_aktiv, claims)

    assert antwort.headers["location"] == "/auth/iserv/verknuepfen"
    assert client.get("/api/v1/me").status_code == 401  # noch keine Sitzung
    # Kein zweites Konto neben dem vorhandenen.
    assert db.query(User).filter(User.email == completed_setup["email"]).count() == 1
    assert client.get("/auth/iserv/verknuepfen").status_code == 200


def test_falsches_passwort_verknuepft_nicht(client, completed_setup, db, iserv_aktiv):
    client.cookies.delete("session")
    _rundreise(client, iserv_aktiv, {**LEHRKRAFT, "email": completed_setup["email"]})

    antwort = client.post(
        "/api/v1/auth/iserv/link-confirm", json={"password": "falsch"}
    )

    assert antwort.status_code == 401
    assert antwort.json()["error"]["code"] == "ISERV_LINK_PASSWORD_WRONG"
    konto = db.query(User).filter(User.email == completed_setup["email"]).one()
    db.refresh(konto)
    assert konto.iserv_uuid is None


def test_richtiges_passwort_verknuepft_und_meldet_an(
    client, completed_setup, db, iserv_aktiv
):
    client.cookies.delete("session")
    _rundreise(client, iserv_aktiv, {**LEHRKRAFT, "email": completed_setup["email"]})

    antwort = client.post(
        "/api/v1/auth/iserv/link-confirm",
        json={"password": completed_setup["password"]},
    )

    assert antwort.status_code == 200
    assert antwort.json()["data"]["is_iserv_linked"] is True
    assert client.get("/api/v1/me").status_code == 200  # direkt angemeldet
    konto = db.query(User).filter(User.email == completed_setup["email"]).one()
    db.refresh(konto)
    assert konto.iserv_uuid == LEHRKRAFT["iserv:uuid"]


def test_bestaetigung_ohne_cookie_ist_abgelaufen(client, completed_setup):
    antwort = client.post(
        "/api/v1/auth/iserv/link-confirm", json={"password": "egal"}
    )
    assert antwort.status_code == 410
    assert antwort.json()["error"]["code"] == "ISERV_STATE_INVALID"


# --- Weg 1: Verknüpfen aus dem Profil ---------------------------------------

def test_verknuepfen_aus_dem_profil(client, completed_setup, db, iserv_aktiv):
    antwort = _rundreise(client, iserv_aktiv, LEHRKRAFT, flow="link")

    assert antwort.headers["location"] == "/profil?iserv=ok"
    konto = db.query(User).filter(User.email == completed_setup["email"]).one()
    db.refresh(konto)
    assert konto.iserv_uuid == LEHRKRAFT["iserv:uuid"]


def test_fremde_verknuepfung_wird_abgewiesen(client, completed_setup, db, iserv_aktiv):
    """Eine IServ-Kennung gehört zu genau einem Konto."""
    anderes = User(
        email="andere@schule.example.org",
        first_name="Andere",
        last_name="Lehrkraft",
        password_hash=hash_password("ein-langes-passwort"),
        role="teacher",
        iserv_uuid=LEHRKRAFT["iserv:uuid"],
    )
    db.add(anderes)
    db.commit()

    antwort = _rundreise(client, iserv_aktiv, LEHRKRAFT, flow="link")

    assert antwort.headers["location"] == "/profil?iserv_error=already_linked"


# --- Lösen: Aussperr-Schutz -------------------------------------------------

def test_loesen_ohne_passwort_wird_verhindert(client, completed_setup, db, iserv_aktiv):
    """Sonst verlöre ein per IServ angelegtes Konto seinen einzigen Zugang."""
    _selbstanlage(db, True)
    client.cookies.delete("session")
    _rundreise(client, iserv_aktiv, LEHRKRAFT)

    antwort = client.post("/api/v1/me/iserv/unlink")

    assert antwort.status_code == 409
    assert antwort.json()["error"]["code"] == "ISERV_UNLINK_LOCKOUT"


def test_loesen_mit_passwort_klappt(client, completed_setup, db, iserv_aktiv):
    _rundreise(client, iserv_aktiv, LEHRKRAFT, flow="link")

    antwort = client.post("/api/v1/me/iserv/unlink")

    assert antwort.status_code == 204
    konto = db.query(User).filter(User.email == completed_setup["email"]).one()
    db.refresh(konto)
    assert konto.iserv_uuid is None


def test_admin_loest_fremde_verknuepfung(client, completed_setup, db, iserv_aktiv):
    ziel = User(
        email="ziel@schule.example.org",
        first_name="Ziel",
        last_name="Konto",
        password_hash=hash_password("ein-langes-passwort"),
        role="teacher",
        iserv_uuid="uuid-ziel",
    )
    db.add(ziel)
    db.commit()

    antwort = client.delete(f"/api/v1/admin/users/{ziel.id}/iserv")

    assert antwort.status_code == 204
    db.refresh(ziel)
    assert ziel.iserv_uuid is None


# --- Einstellungen ----------------------------------------------------------

def test_einschalten_ohne_zugangsdaten_wird_abgelehnt(client, completed_setup):
    """Ein Knopf, der jeden Klick in eine Fehlerseite führt, gehört nicht hin."""
    antwort = client.put(
        "/api/v1/admin/settings", json={"iserv_enabled": True}
    )
    assert antwort.status_code == 422
    assert antwort.json()["error"]["field"] == "iserv_enabled"


def test_adresse_muss_https_sein(client, completed_setup):
    antwort = client.put(
        "/api/v1/admin/settings", json={"iserv_issuer": "http://schule.example.org"}
    )
    assert antwort.status_code == 422
    assert antwort.json()["error"]["field"] == "iserv_issuer"


def test_secret_verlaesst_den_server_nie(client, completed_setup):
    client.put(
        "/api/v1/admin/settings",
        json={
            "iserv_issuer": ISSUER,
            "iserv_client_id": "htmlshare",
            "iserv_client_secret": "streng-geheim",
            "iserv_enabled": True,
        },
    )

    daten = client.get("/api/v1/admin/settings").json()["data"]

    assert daten["iserv_configured"] is True
    assert daten["iserv_client_secret_set"] is True
    assert "streng-geheim" not in client.get("/api/v1/admin/settings").text
    assert daten["iserv_redirect_uri"] == (
        "https://scormit.test/auth/iserv/callback"
    )


def test_leeres_feld_loescht_keine_zugangsdaten(client, completed_setup):
    client.put(
        "/api/v1/admin/settings",
        json={
            "iserv_issuer": ISSUER,
            "iserv_client_id": "htmlshare",
            "iserv_client_secret": "streng-geheim",
        },
    )
    client.put("/api/v1/admin/settings", json={"iserv_client_secret": ""})

    daten = client.get("/api/v1/admin/settings").json()["data"]
    assert daten["iserv_client_secret_set"] is True


def test_knopf_erscheint_nur_wenn_eingeschaltet(client, completed_setup, db):
    client.cookies.delete("session")
    assert "Mit IServ anmelden" not in client.get("/").text

    settings_repo.set_value(db, "iserv_enabled", True)
    settings_repo.set_value(db, "iserv_issuer", ISSUER)
    settings_repo.set_value(db, "iserv_client_id", "htmlshare")
    settings_repo.set_value(db, "iserv_client_secret", "geheim")
    db.commit()

    assert "Mit IServ anmelden" in client.get("/").text
