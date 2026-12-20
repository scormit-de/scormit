"""HTTPS-Varianten als Compose-Ergänzungen (docs/selfhosting/02-tls-und-proxy.md).

- Vorgabe (B): nur docker-compose.yml, die App lauscht auf APP_BIND:APP_PORT, kein Caddy.
- A: docker-compose.caddy.yml, Caddy mit Let's Encrypt.
- C: zusätzlich docker-compose.tls-dateien.yml, Caddy mit eigenen Dateien.

Statische Prüfungen laufen überall. ``docker compose config`` rendert nur
(kein Daemon, kein Container) und braucht die Compose-CLI; fehlt sie, werden
diese Tests übersprungen. Den Weg über einen echten Caddy prüft das nicht.
"""
from __future__ import annotations

import ipaddress
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
BASE = REPO / "docker-compose.yml"
CADDY = REPO / "docker-compose.caddy.yml"
DATEIEN = REPO / "docker-compose.tls-dateien.yml"
CADDYFILE = REPO / "deploy" / "caddy" / "Caddyfile"
CADDYFILE_DATEIEN = REPO / "deploy" / "caddy" / "Caddyfile.dateien"
ENV_EXAMPLE = REPO / ".env.example"
LIB_ENV = REPO / "scripts" / "lib-env.sh"

ENV = {
    "COMPOSE_PROJECT_NAME": "tlsprobe",
    "POSTGRES_USER": "u",
    "POSTGRES_PASSWORD": "p",
    "POSTGRES_DB": "d",
    "APP_SECRET": "x",
    "ENCRYPTION_KEY": "x",
    "APP_PORT": "8123",
}
HOST = {"SCORMIT_HOST": "scormit.example.org"}
VARIANT_VARS = ("SCORMIT_HOST", "ACME_EMAIL", "TLS_CERT_DIR")


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _addresses(text: str, key: str) -> list[str]:
    return re.findall(rf"^\s*(?:-\s*)?{key}:\s*([0-9./]+)\s*$", text, re.M)


# --- Statisch ---------------------------------------------------------------------


def test_caddy_image_is_pinned():
    images = re.findall(r"^\s*image:\s*(\S+)", _text(CADDY), re.M)
    assert images and all(re.fullmatch(r"caddy:\d+\.\d+\.\d+-alpine", i) for i in images), images


def test_trusted_proxy_is_exactly_caddy():
    text = _text(CADDY)
    trusted = re.search(r"^\s*TRUSTED_PROXIES:\s*(\S+)\s*$", text, re.M).group(1)
    caddy_ip = re.search(r"^  caddy:.*?ipv4_address:\s*(\S+)", text, re.S | re.M).group(1)
    assert trusted == caddy_ip
    (subnet,) = _addresses(text, "subnet")
    addresses = _addresses(text, "ipv4_address")
    assert len(addresses) == 2 and len(set(addresses)) == 2  # App und Caddy, verschieden
    assert all(ipaddress.ip_address(a) in ipaddress.ip_network(subnet) for a in addresses)


def test_caddyfiles_serve_one_host_and_keep_host_header():
    for path in (CADDYFILE, CADDYFILE_DATEIEN):
        text = _text(path)
        assert re.search(r"^\{\$SCORMIT_HOST\} \{$", text, re.M), path.name
        assert "reverse_proxy app:8000" in text, path.name
        # Den Host-Header überschreibt niemand; app/services/hosts.py vergleicht ihn.
        assert "header_up Host" not in text and "X-Forwarded-Host" not in text, path.name
        # Auch der Proxy setzt HSTS, nicht nur die App.
        assert "Strict-Transport-Security" in text, path.name
    assert "tls /certs/fullchain.pem /certs/privkey.pem" in _text(CADDYFILE_DATEIEN)
    assert not re.search(r"^\s*tls ", _text(CADDYFILE), re.M)


def _megabytes(value: str, unit: str) -> int:
    return int(value) * (1024 if unit.lower().startswith("g") else 1)


def _proxy_limits() -> dict[str, int]:
    """Größte Anfrage in MB je Datei, die eine Grenze setzt."""
    examples = REPO / "docs" / "selfhosting" / "beispiele"
    out: dict[str, int] = {}
    for path in (CADDYFILE, CADDYFILE_DATEIEN, examples / "caddy-extern.Caddyfile"):
        m = re.search(r"request_body\s*\{\s*max_size\s+(\d+)\s*(MB|GB)\s*\}", _text(path))
        assert m, f"{path.name}: request_body/max_size fehlt"
        out[path.name] = _megabytes(m.group(1), m.group(2))
    for path in (examples / "nginx-extern.conf", examples / "npm.md",
                 REPO / "docs" / "hilfe" / "admin" / "installation.md"):
        m = re.search(r"^\s*client_max_body_size\s+(\d+)([mg]);", _text(path), re.M)
        assert m, f"{path.name}: client_max_body_size fehlt"
        out[path.name] = _megabytes(m.group(1), m.group(2))
        for timeout in ("proxy_read_timeout", "proxy_send_timeout"):
            t = re.search(rf"^\s*{timeout}\s+(\d+)s;", _text(path), re.M)
            assert t and int(t.group(1)) >= 300, f"{path.name}: {timeout} fehlt oder ist zu kurz"
    return out


def test_proxy_examples_allow_large_uploads():
    """Jedes Beispiel lässt die größte Vorgabe der App durch (Konto-Sicherung)."""
    settings = _text(REPO / "app" / "services" / "settings.py")
    defaults = [
        int(re.search(rf'"{key}":\s*(\d+)', settings).group(1))
        for key in ("media_max_mb", "media_av_max_mb", "backup_max_mb")
    ]
    limits = _proxy_limits()
    assert len(set(limits.values())) == 1, limits  # überall derselbe Wert
    assert all(v > max(defaults) for v in limits.values()), (limits, defaults)


def test_env_example_names_every_variable_of_the_variants():
    env = _text(ENV_EXAMPLE)
    for name in VARIANT_VARS:
        assert re.search(rf"^# {name}=", env, re.M), name
    for files in (
        "docker-compose.yml:docker-compose.caddy.yml",
        "docker-compose.yml:docker-compose.caddy.yml:docker-compose.tls-dateien.yml",
    ):
        assert f"COMPOSE_FILE={files}\n" in env, files
    # Ohne Eingriff bleibt es bei der Vorgabe: Keine der Variablen ist aktiv gesetzt.
    for name in (*VARIANT_VARS, "COMPOSE_FILE"):
        assert not re.search(rf"^{name}=", env, re.M), name


def test_base_file_is_unchanged_for_existing_instances():
    """Eine vorhandene .env ohne die neuen Werte startet wie bisher."""
    text = _text(BASE)
    assert '"${APP_BIND:-0.0.0.0}:${APP_PORT:-8000}:8000"' in text
    assert "TRUSTED_PROXIES: ${TRUSTED_PROXIES:-127.0.0.1}" in text
    assert "caddy" not in re.sub(r"#.*", "", text)
    assert "edge" not in re.sub(r"#.*", "", text)


# --- scripts/lib-env.sh -----------------------------------------------------------

needs_sh = pytest.mark.skipif(shutil.which("sh") is None, reason="braucht sh")


def _lib_env(tmp_path: Path, **values: str) -> dict[str, str]:
    (tmp_path / "scripts").mkdir(exist_ok=True)
    shutil.copy(LIB_ENV, tmp_path / "scripts" / "lib-env.sh")
    (tmp_path / ".env").write_text(
        "".join(f"{k}={v}\n" for k, v in values.items()), encoding="utf-8", newline="\n"
    )
    p = subprocess.run(
        ["sh", "-c", '. scripts/lib-env.sh; printf "%s\\n%s\\n" "$COMPOSE" "$HEALTH_HOST"'],
        cwd=tmp_path, capture_output=True, text=True,
    )
    assert p.returncode == 0, p.stderr
    compose, health = p.stdout.splitlines()
    return {"compose": compose, "health": health}


@needs_sh
def test_scripts_use_only_the_base_file_by_default(tmp_path):
    got = _lib_env(tmp_path, COMPOSE_PROJECT_NAME="inst", APP_BIND="192.0.2.10")
    assert got["compose"] == "docker compose -p inst --env-file .env -f docker-compose.yml"
    assert got["health"] == "192.0.2.10"
    assert _lib_env(tmp_path, APP_BIND="0.0.0.0")["health"] == "127.0.0.1"
    assert _lib_env(tmp_path)["health"] == "127.0.0.1"


@needs_sh
def test_scripts_follow_compose_file_of_the_variants(tmp_path):
    a = "docker-compose.yml:docker-compose.caddy.yml"
    got = _lib_env(tmp_path, COMPOSE_PROJECT_NAME="inst", COMPOSE_FILE=a, APP_BIND="192.0.2.10")
    assert got["compose"].endswith("--env-file .env -f docker-compose.yml -f docker-compose.caddy.yml")
    # Mit Caddy lauscht die App am Host nur auf 127.0.0.1, egal was APP_BIND sagt.
    assert got["health"] == "127.0.0.1"
    got = _lib_env(tmp_path, COMPOSE_FILE=a + ":docker-compose.tls-dateien.yml")
    assert got["compose"].endswith(
        "-f docker-compose.yml -f docker-compose.caddy.yml -f docker-compose.tls-dateien.yml"
    )
    assert got["health"] == "127.0.0.1"


# --- docker compose config ---------------------------------------------------------


def _compose_available() -> bool:
    if shutil.which("docker") is None:
        return False
    try:
        return subprocess.run(
            ["docker", "compose", "version"], capture_output=True, timeout=30
        ).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


needs_compose = pytest.mark.skipif(not _compose_available(), reason="braucht docker compose")


def _config(tmp_path: Path, *files: Path, **extra: str) -> subprocess.CompletedProcess:
    env_file = tmp_path / ".env"
    env_file.write_text("".join(f"{k}={v}\n" for k, v in (ENV | extra).items()), encoding="utf-8")
    drop = {"COMPOSE_FILE", "COMPOSE_PROJECT_NAME", "TRUSTED_PROXIES", "APP_BIND", "APP_PORT", *VARIANT_VARS}
    env = {k: v for k, v in os.environ.items() if k not in drop}
    args = ["docker", "compose", "--env-file", str(env_file)]
    for f in files:
        args += ["-f", str(f)]
    return subprocess.run(
        [*args, "config", "--format", "json"], cwd=REPO, env=env,
        capture_output=True, text=True, encoding="utf-8",
    )


def _services(p: subprocess.CompletedProcess) -> dict:
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)["services"]


def _same_path(a: str, b: Path) -> bool:
    return Path(a).resolve() == b.resolve()


@needs_compose
def test_default_has_no_caddy_and_app_on_app_port(tmp_path):
    s = _services(_config(tmp_path, BASE))
    assert "caddy" not in s
    assert [(x.get("host_ip"), str(x["published"]), x["target"]) for x in s["app"]["ports"]] == [
        ("0.0.0.0", "8123", 8000)
    ]
    assert s["app"]["environment"]["TRUSTED_PROXIES"] == "127.0.0.1"
    assert set(s) == {"app", "h5p", "db", "db-backup"}


@needs_compose
def test_default_honours_app_bind_and_trusted_proxies(tmp_path):
    s = _services(_config(tmp_path, BASE, APP_BIND="192.0.2.10", TRUSTED_PROXIES="192.0.2.20"))
    assert [(x.get("host_ip"), x["target"]) for x in s["app"]["ports"]] == [("192.0.2.10", 8000)]
    assert s["app"]["environment"]["TRUSTED_PROXIES"] == "192.0.2.20"


@needs_compose
def test_variant_a(tmp_path):
    # APP_BIND und TRUSTED_PROXIES aus der .env gelten mit Caddy nicht.
    s = _services(_config(tmp_path, BASE, CADDY, APP_BIND="192.0.2.10", TRUSTED_PROXIES="192.0.2.20", **HOST))
    app, caddy = s["app"], s["caddy"]
    # App nur noch an 127.0.0.1 (Healthcheck von deploy.sh), von außen nur Caddy.
    assert [(x.get("host_ip"), str(x["published"]), x["target"]) for x in app["ports"]] == [
        ("127.0.0.1", "8123", 8000)
    ]
    assert sorted((str(x["published"]), x.get("protocol", "tcp")) for x in caddy["ports"]) == [
        ("443", "tcp"), ("443", "udp"), ("80", "tcp"),
    ]
    assert app["environment"]["TRUSTED_PROXIES"] == caddy["networks"]["edge"]["ipv4_address"]
    assert caddy["environment"]["SCORMIT_HOST"] == "scormit.example.org"
    assert caddy["depends_on"]["app"]["condition"] == "service_healthy"
    # edge verbindet nur App und Caddy; Datenbank und H5P-Dienst bleiben draußen.
    assert {n for n, svc in s.items() if "edge" in (svc.get("networks") or {})} == {"app", "caddy"}
    assert set(caddy["networks"]) == {"edge"}
    # Die App behält ihre Netze zur Datenbank und zum H5P-Dienst.
    assert set(app["networks"]) == {"internal", "h5p", "edge"}
    mounts = {v["target"]: v for v in caddy["volumes"]}
    assert _same_path(mounts["/etc/caddy/Caddyfile"]["source"], CADDYFILE)
    assert mounts["/etc/caddy/Caddyfile"].get("read_only") is True
    assert mounts["/data"]["source"] == "caddy-data"


@needs_compose
def test_variant_a_needs_the_host(tmp_path):
    p = _config(tmp_path, BASE, CADDY)
    assert p.returncode != 0 and "SCORMIT_HOST" in p.stderr


@needs_compose
def test_variant_c(tmp_path):
    certs = tmp_path / "certs"
    certs.mkdir()
    s = _services(_config(tmp_path, BASE, CADDY, DATEIEN, TLS_CERT_DIR=certs.as_posix(), **HOST))
    mounts = {v["target"]: v for v in s["caddy"]["volumes"]}
    assert set(mounts) == {"/etc/caddy/Caddyfile", "/certs", "/data", "/config"}
    assert _same_path(mounts["/etc/caddy/Caddyfile"]["source"], CADDYFILE_DATEIEN)
    assert _same_path(mounts["/certs"]["source"], certs) and mounts["/certs"].get("read_only") is True


@needs_compose
def test_variant_c_needs_cert_dir(tmp_path):
    p = _config(tmp_path, BASE, CADDY, DATEIEN, **HOST)
    assert p.returncode != 0 and "TLS_CERT_DIR" in p.stderr
