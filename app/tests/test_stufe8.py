"""Stufe 8: Sicherheitsköpfe, Secret-Schutz, Upload-Fuzzing, Push des Git-Spiegels."""
from __future__ import annotations

import io
import random
import subprocess

import pytest
from PIL import Image

from app.models import CourseVersion
from app.services import git_mirror, media
from app.services import settings as settings_service

from .test_stufe2 import _block, _course, _text


# --- Sicherheitsköpfe ----------------------------------------------------------

def test_security_headers_on_app_pages(client, completed_setup):
    r = client.get("/dashboard")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "SAMEORIGIN"
    assert r.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert "microphone=()" in r.headers["permissions-policy"]
    csp = r.headers["content-security-policy"]
    assert "frame-ancestors 'self'" in csp and "object-src 'none'" in csp
    assert "form-action" not in csp  # OAuth-Zustimmung leitet zu claude.ai weiter
    api = client.get("/api/v1/me")
    assert api.headers["x-content-type-options"] == "nosniff"
    assert "content-security-policy" not in api.headers  # nur für HTML


def test_preview_keeps_its_own_csp(client, completed_setup, tmp_path, monkeypatch):
    root = tmp_path / "player"
    root.mkdir()
    for name in ("player.js", "player.css", "runtime.js"):
        (root / name).write_text("/* */")
    monkeypatch.setenv("PLAYER_DIR", str(root))
    cid, lid = _course(client)
    _block(client, cid, lid, _text("x"))
    url = client.post(f"/api/v1/courses/{cid}/preview").json()["data"]["url"]
    r = client.get(url)
    assert r.headers["content-security-policy"].startswith("sandbox")
    assert "x-frame-options" not in r.headers


# --- Secrets bleiben beim Speichern mit leerem Feld (Standard 7.5.1) ---------------

@pytest.mark.parametrize("key", ["htmlshare_partner_key", "git_remote_token"])
def test_empty_secret_does_not_wipe(client, completed_setup, db, key):
    assert client.patch("/api/v1/admin/settings", json={key: "geheim-123"}).status_code == 200
    assert client.patch("/api/v1/admin/settings", json={key: ""}).status_code == 200
    db.expire_all()
    assert settings_service.get_scalar(db, key) == "geheim-123"
    data = client.get("/api/v1/admin/settings").json()["data"]
    assert "geheim-123" not in str(data)


# --- Upload-Fuzzing ----------------------------------------------------------------

def _png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (16, 16), (200, 10, 10)).save(buf, "PNG")
    return buf.getvalue()


def _jpeg() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (16, 16), (10, 200, 10)).save(buf, "JPEG")
    return buf.getvalue()


def test_media_fuzz_never_crashes():
    """Zufällige und verstümmelte Dateien: entweder sauber angenommen oder MediaRejected – nie ein anderer Fehler."""
    rng = random.Random(8)
    seeds = [_png(), _jpeg(), b"GIF89a" + bytes(40), b"<svg xmlns='http://www.w3.org/2000/svg'><rect/></svg>"]
    accepted = 0
    for i in range(400):
        base = bytearray(rng.choice(seeds))
        mode = i % 4
        if mode == 0:  # zufällige Bytes
            data = bytes(rng.getrandbits(8) for _ in range(rng.randint(0, 300)))
        elif mode == 1:  # Bytes kippen
            for _ in range(rng.randint(1, 20)):
                base[rng.randrange(len(base))] = rng.getrandbits(8)
            data = bytes(base)
        elif mode == 2:  # abgeschnitten
            data = bytes(base[: rng.randint(0, len(base))])
        else:  # angehängter Müll
            data = bytes(base) + bytes(rng.getrandbits(8) for _ in range(50))
        try:
            out = media.process(data)
            accepted += 1
            assert out.mime in {"image/png", "image/jpeg", "image/gif", "image/webp", "image/svg+xml"}
        except media.MediaRejected:
            pass
    assert accepted > 0


SVG_ATTACKS = [
    "<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>",
    "<svg xmlns='http://www.w3.org/2000/svg' onload='alert(1)'/>",
    "<svg xmlns='http://www.w3.org/2000/svg'><a href='javascript:alert(1)'><text>x</text></a></svg>",
    "<svg xmlns='http://www.w3.org/2000/svg' xmlns:xlink='http://www.w3.org/1999/xlink'><use xlink:href='data:image/svg+xml;base64,PHN2Zy8+'/></svg>",
    "<svg xmlns='http://www.w3.org/2000/svg'><foreignObject><iframe src='https://evil'/></foreignObject></svg>",
    "<svg xmlns='http://www.w3.org/2000/svg'><style>*{background:url(https://evil/x)}</style></svg>",
    "<svg xmlns='http://www.w3.org/2000/svg'><rect style='fill:url(\"https://evil/a\")'/></svg>",
    "<svg xmlns='http://www.w3.org/2000/svg'><animate attributeName='href' to='javascript:alert(1)'/></svg>",
    "<svg xmlns='http://www.w3.org/2000/svg'><set attributeName='onclick' to='alert(1)'/></svg>",
    "<?xml version='1.0'?><!DOCTYPE x [<!ENTITY e SYSTEM 'file:///etc/passwd'>]><svg xmlns='http://www.w3.org/2000/svg'>&e;</svg>",
]


@pytest.mark.parametrize("svg", SVG_ATTACKS)
def test_svg_attacks_neutralized(svg):
    try:
        out = media.process(svg.encode()).data.decode().lower()
    except media.MediaRejected:
        return
    for bad in ("script", "onload", "onclick", "javascript", "foreignobject", "evil", "data:", "animate", "<set", "passwd"):
        assert bad not in out, (bad, out)


def test_block_api_fuzz_never_500(client, completed_setup):
    """Zufällige Blockdaten an die API: immer 201 oder 422, nie 500."""
    rng = random.Random(42)
    cid, lid = _course(client)
    values = [None, True, 0, -1, 10**9, "", "x" * 3000, [], {}, [1, "a"], {"type": "doc"}, "sha256:" + "0" * 64]
    keys = ["doc", "media", "decorative", "alt", "mode", "question", "options", "points", "segments", "answer", "type"]
    for _ in range(120):
        btype = rng.choice(["text", "image", "choice", "gapfill", "h5p", "nope"])
        data = {rng.choice(keys): rng.choice(values) for _ in range(rng.randint(0, 5))}
        r = client.post(f"/api/v1/courses/{cid}/lessons/{lid}/blocks", json={"type": btype, "data": data})
        assert r.status_code in (201, 422), (btype, data, r.status_code, r.text)


# --- Push des Git-Spiegels (F10) -----------------------------------------------------

def _git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout.strip()


def test_push_to_remote_and_token_never_in_args(tmp_path, client, completed_setup, db, monkeypatch):
    remote = tmp_path / "remote.git"
    _git("init", "-q", "--bare", "-b", "main", str(remote))
    cid, lid = _course(client)
    client.post(f"/api/v1/courses/{cid}/versions", json={"note": "eins"})
    db.query(CourseVersion).update({CourseVersion.git_commit: None})
    db.commit()
    repo = tmp_path / "mirror"
    assert git_mirror.sync_pending(db, repo) == 1  # ohne Remote: nur lokal

    calls = []
    real = git_mirror._git

    def spy(repo_path, *args, env=None):
        calls.append((args, env or {}))
        return real(repo_path, *args, env=env)

    monkeypatch.setattr(git_mirror, "_git", spy)
    git_mirror.push_to(repo, str(remote), token="tok-geheim")
    assert _git("--git-dir", str(remote), "log", "-1", "--format=%s", "main").endswith("Version 1")
    push = [c for c in calls if c[0][0] == "push"][0]
    assert "tok-geheim" not in " ".join(push[0])
    assert push[1]["GIT_CONFIG_KEY_0"] == "http.extraHeader"


def test_push_status_and_https_only(tmp_path, client, completed_setup, db):
    settings_service.set_value(db, "git_remote_url", "http://unsicher.example/kurse.git")
    db.commit()
    cid, _ = _course(client)
    client.post(f"/api/v1/courses/{cid}/versions")
    db.query(CourseVersion).update({CourseVersion.git_commit: None})
    db.commit()
    git_mirror.sync_pending(db, tmp_path / "mirror")
    status = settings_service.get(db, "git_push_status")
    assert status["ok"] is False and "https://" in status["message"]
    assert client.get("/api/v1/admin/settings").json()["data"]["git_push_status"]["ok"] is False


def test_failed_push_redacts_token(tmp_path):
    repo = tmp_path / "r"
    git_mirror.ensure_repo(repo)
    (repo / "a").write_text("x")
    subprocess.run(["git", "-C", str(repo), "add", "a"], check=True)
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"], check=True)
    with pytest.raises(git_mirror.GitError) as exc:
        git_mirror.push_to(repo, "https://geheim-123@127.0.0.1:1/x.git", token="geheim-123")
    assert "geheim-123" not in str(exc.value)


# --- HTTPS: HSTS und Secure an Cookies -------------------------------------------

def test_https_requests_get_hsts_and_secure_cookies(completed_setup):
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app, base_url="https://scormit.test") as c:
        r = c.get("/healthz")
        assert r.headers["strict-transport-security"] == "max-age=31536000"
        cookies = r.headers.get_list("set-cookie")
        assert cookies and all("; Secure" in v for v in cookies), cookies
        token = c.cookies.get("csrftoken")
        r = c.post(
            "/api/v1/auth/login",
            headers={"X-CSRF-Token": token},
            json={"email": completed_setup["email"], "password": completed_setup["password"]},
        )
        assert r.status_code == 200, r.text
        session = [v for v in r.headers.get_list("set-cookie") if not v.startswith("csrftoken=")]
        assert session and all("; Secure" in v and "HttpOnly" in v for v in session), session


def test_http_requests_stay_without_hsts_and_secure(client, completed_setup):
    """Einrichtung per IP und Tests laufen über http: nichts ändert sich dort."""
    r = client.get("/healthz")
    assert "strict-transport-security" not in r.headers
    r = client.post(
        "/api/v1/auth/login",
        json={"email": completed_setup["email"], "password": completed_setup["password"]},
    )
    assert r.status_code == 200
    assert all("Secure" not in v for v in r.headers.get_list("set-cookie"))


def test_audit_ip_ignores_a_forged_forwarded_header(client, completed_setup, db):
    """Die Adresse kommt von Uvicorn (TRUSTED_PROXIES), nicht aus dem rohen Kopf."""
    from sqlalchemy import select

    from app.models import AuditLog

    def login_hash(headers: dict) -> str:
        r = client.post(
            "/api/v1/auth/login",
            headers=headers,
            json={"email": completed_setup["email"], "password": "falsch-falsch-falsch"},
        )
        assert r.status_code in (400, 401), r.text
        db.expire_all()
        row = db.execute(
            select(AuditLog).where(AuditLog.ip.is_not(None)).order_by(AuditLog.id.desc())
        ).scalars().first()
        assert row is not None
        return row.ip

    plain = login_hash({})
    forged = login_hash({"X-Forwarded-For": "203.0.113.77"})
    assert plain == forged
