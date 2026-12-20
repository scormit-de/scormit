"""Die Selbsthosting-Doku und das README passen zum Repo.

Damit sie nicht still veralten:
- jede Variable aus .env.example ist in docs/selfhosting erklärt,
- jede Variable in Backticks steht in .env.example, in einer Compose-Datei
  oder ist ein Fehlercode der App,
- jeder Dienst in einem ``docker compose …``-Befehl steht in einer Compose-Datei,
- jeder Pfad ins Repo und jeder relative Link zeigt auf eine vorhandene Datei,
- nichts verweist auf einen Pfad, der nicht öffentlich wird (Liste im Arbeits-Repo).
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
DOCS = REPO / "docs" / "selfhosting"
README = REPO / "README.md"
INSTALL_HELP = REPO / "docs" / "hilfe" / "admin" / "installation.md"
PRIVATE_LIST = REPO / "docs" / "oss" / "privat.txt"
PAGES = sorted(DOCS.rglob("*.md"))
EXAMPLES = sorted(p for p in (DOCS / "beispiele").iterdir() if p.suffix != ".md")
COMPOSE_FILES = sorted(REPO.glob("docker-compose*.yml"))
# Alles, was Betreiber lesen und was auf Dateien im Repo zeigt.
PUBLIC_TEXTS = [README, *PAGES, *EXAMPLES, INSTALL_HELP, REPO / ".env.example", *COMPOSE_FILES,
                *sorted((REPO / "deploy" / "caddy").iterdir())]

REPO_DIRS = ("app/", "api/", "deploy/", "dev/", "docs/", "editor/", "h5p-service/",
             "schema/", "scripts/", ".github/")
ROOT_FILES = {".env.example", "CHANGELOG.md", "CONTRIBUTING.md", "SECURITY.md", "LICENSE",
              "CODE_OF_CONDUCT.md", "TRADEMARK.md", "THIRD_PARTY_LICENSES.md", "README.md"}
VAR = re.compile(r"^[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+$")
CODE_SPAN = re.compile(r"(?<!`)`([^`\n]+)`(?!`)")
LINK = re.compile(r"\]\(([^)\s]+)\)")
FENCE = re.compile(r"^[ \t]*```[^\n]*\n(.*?)^[ \t]*```", re.S | re.M)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _rel(path: Path) -> str:
    return path.relative_to(REPO).as_posix()


def _prose(text: str) -> str:
    """Text ohne Codeblöcke."""
    return FENCE.sub("", text)


def _env_example_variables() -> set[str]:
    """Aktive und auskommentierte Zuweisungen in .env.example."""
    return set(re.findall(r"^(?:#\s*)?([A-Z][A-Z0-9_]+)=", _read(REPO / ".env.example"), re.M))


def _known_variables() -> set[str]:
    names = _env_example_variables()
    for f in COMPOSE_FILES:
        names |= set(re.findall(r"\$\{([A-Z][A-Z0-9_]+)", _read(f)))
        names |= set(re.findall(r"^\s+([A-Z][A-Z0-9_]+):", _read(f), re.M))
    return names


def _error_codes() -> set[str]:
    codes: set[str] = set()
    for f in (REPO / "app").rglob("*.py"):
        if "tests" not in f.parts:
            codes |= set(re.findall(r"\"([A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+)\"", _read(f)))
    return codes


def _services() -> set[str]:
    names: set[str] = set()
    for f in COMPOSE_FILES:
        block = re.search(r"^services:\n(.*?)(?=^\S|\Z)", _read(f), re.S | re.M)
        if block:
            names |= set(re.findall(r"^  ([a-z][a-z0-9-]*):", block.group(1), re.M))
    return names


def _private_paths() -> list[str]:
    # Die Liste gibt es nur im Arbeits-Repo; im veröffentlichten Stand fehlt
    # sie, und es gibt dort nichts mehr zu prüfen.
    if not PRIVATE_LIST.is_file():
        return []
    return [
        line.strip() for line in _read(PRIVATE_LIST).splitlines()
        if line.strip() and not line.startswith("#")
    ]


# --- Seiten und Variablen -----------------------------------------------------------


def test_pages_exist():
    names = {p.name for p in DOCS.glob("*.md")}
    for n in range(10):
        assert any(name.startswith(f"0{n}-") for name in names), f"0{n}-… fehlt"
    for name in ("caddy-extern.Caddyfile", "nginx-extern.conf", "npm.md"):
        assert (DOCS / "beispiele" / name).is_file(), name


def test_every_env_variable_is_explained():
    """Jede Variable aus .env.example steht in Backticks in der Doku."""
    explained: set[str] = set()
    for page in PAGES:
        explained |= set(CODE_SPAN.findall(_read(page)))
    missing = sorted(_env_example_variables() - explained)
    assert not missing, f"in docs/selfhosting nicht erklärt: {missing}"


def test_env_example_covers_what_the_stack_reads():
    """Was Compose und die Skripte aus der .env lesen, steht in .env.example."""
    wanted: set[str] = set()
    for f in COMPOSE_FILES:
        wanted |= set(re.findall(r"\$\{([A-Z][A-Z0-9_]+)", _read(f)))
    for script in (REPO / "scripts").glob("*.sh"):
        wanted |= set(re.findall(r"env_get ([A-Z][A-Z0-9_]+)", _read(script)))
    # Setzt scripts/deploy.sh beim Bauen selbst.
    wanted -= {"GIT_COMMIT", "APP_VERSION"}
    missing = sorted(wanted - _env_example_variables())
    assert not missing, f"fehlt in .env.example: {missing}"


@pytest.mark.parametrize("page", PAGES, ids=_rel)
def test_variables_are_known(page):
    known = _known_variables() | _error_codes()
    unknown = {
        span for span in CODE_SPAN.findall(_prose(_read(page)))
        if VAR.match(span) and span not in known
    }
    assert not unknown, f"unbekannte Variablen: {sorted(unknown)}"


# --- Dienste in Befehlen ------------------------------------------------------------


def _compose_services_in(code: str) -> list[str]:
    found: list[str] = []
    with_args = {"--tail", "--entrypoint", "--format", "-u", "--user", "-w", "--workdir", "-e", "--env"}
    for line in code.replace("\\\n", " ").splitlines():
        line = re.sub(r"\s#.*$", "", line)  # Kommentar hinter dem Befehl
        for cmd in re.findall(r"docker compose ((?:[^|;&<>]|&(?!&))+)", line):
            tokens = cmd.split()
            sub, rest = tokens[0], tokens[1:]
            if sub not in {"logs", "exec", "run", "ps", "up", "stop", "start", "restart", "build", "pull", "cp", "port"}:
                continue
            args, skip = [], False
            for tok in rest:
                if skip:
                    skip = False
                    continue
                if tok in with_args:
                    skip = True
                    continue
                if tok.startswith("-"):
                    continue
                args.append(tok)
            if sub == "cp":
                found += [a.split(":", 1)[0] for a in args if ":" in a]
            elif sub in {"exec", "run"}:
                found += args[:1]
            else:
                found += args
    return found


@pytest.mark.parametrize("page", PAGES, ids=_rel)
def test_compose_services_exist(page):
    services = _services()
    code = "\n".join(FENCE.findall(_read(page)))
    code += "\n" + "\n".join(CODE_SPAN.findall(_prose(_read(page))))
    unknown = {s for s in _compose_services_in(code) if s not in services}
    assert not unknown, f"unbekannte Dienste: {sorted(unknown)}"


# --- Links und Pfade ----------------------------------------------------------------


def _resolve(page: Path, ref: str) -> Path | None:
    ref = ref.split("#", 1)[0]
    if not ref:
        return None
    return (page.parent / ref).resolve()


@pytest.mark.parametrize("page", [README, *PAGES], ids=_rel)
def test_links_point_to_files(page):
    missing = []
    for ref in LINK.findall(_read(page)):
        if re.match(r"^[a-z]+:", ref) or ref.startswith("#"):
            continue
        target = _resolve(page, ref)
        if target is not None and not target.exists():
            missing.append(ref)
    assert not missing, f"Links ins Leere: {missing}"


def _repo_paths(text: str) -> set[str]:
    out = set()
    for span in CODE_SPAN.findall(_prose(text)):
        span = span.strip()
        if " " in span or "<" in span or "*" in span or "…" in span:
            continue
        if span.startswith(REPO_DIRS):
            out.add(span)
        elif re.fullmatch(r"docker-compose[\w.-]*\.yml", span) and ".override." not in span:
            out.add(span)
        elif span in ROOT_FILES:
            out.add(span)
    for path in re.findall(r"(?:^|[\s(])((?:scripts|deploy|docs)/[\w./-]+\.(?:sh|yml|json|md|py))", text):
        out.add(path)
    for name in re.findall(r"\bdocker-compose[\w.-]*\.yml\b", text):
        if ".override." not in name:
            out.add(name)
    return out


@pytest.mark.parametrize("page", PUBLIC_TEXTS, ids=_rel)
def test_repo_paths_exist(page):
    missing = sorted(p for p in _repo_paths(_read(page)) if not (REPO / p.rstrip("/")).exists())
    assert not missing, f"Pfade fehlen im Repo: {missing}"


@pytest.mark.parametrize("page", PUBLIC_TEXTS, ids=_rel)
def test_nothing_points_to_private_paths(page):
    """Was beim Schnitt nicht öffentlich wird, darf hier nicht vorkommen."""
    text = _read(page)
    hits = []
    for path in _private_paths():
        pattern = rf"(?<![\w./-]){re.escape(path)}" + ("" if path.endswith("/") else r"(?![\w-])")
        if re.search(pattern, text):
            hits.append(path)
    assert not hits, f"Verweis auf private Pfade: {hits}"


def test_readme_links_every_selfhosting_page_and_project_file():
    text = _read(README)
    refs = set(LINK.findall(text))
    for page in sorted(DOCS.glob("*.md")):
        assert _rel(page) in refs, f"README verlinkt {_rel(page)} nicht"
    for name in ("docs/ARCHITEKTUR.md", "docs/api-scopes.md", "docs/mcp-werkzeuge.md",
                 "CONTRIBUTING.md", "SECURITY.md", "CODE_OF_CONDUCT.md", "TRADEMARK.md",
                 "THIRD_PARTY_LICENSES.md", "LICENSE"):
        assert name in refs, f"README verlinkt {name} nicht"
    for image in re.findall(r"!\[[^\]]*\]\(([^)\s]+)\)", text):
        assert (REPO / image).is_file(), image


def test_readme_names_the_licence_of_the_licence_file():
    licence = _read(REPO / "LICENSE")
    assert "GNU AFFERO GENERAL PUBLIC LICENSE" in licence and "Version 3" in licence
    readme = _read(README)
    assert "Scormit steht unter der Lizenz in [LICENSE](LICENSE)" in readme
    assert "AGPL-3.0-or-later" in readme
    # Der H5P-Dienst ist ein eigenes Programm unter der GPL, mit eigenem Lizenztext.
    service = _read(REPO / "h5p-service" / "LICENSE")
    assert "GNU GENERAL PUBLIC LICENSE" in service and "GNU AFFERO" not in service[:200]
    assert "[h5p-service/LICENSE](h5p-service/LICENSE)" in readme
    assert '"license": "AGPL-3.0-or-later"' in _read(REPO / "editor" / "package.json")
    assert '"license": "GPL-3.0-or-later"' in _read(REPO / "h5p-service" / "package.json")
    assert 'licenses="AGPL-3.0-or-later"' in _read(REPO / "Dockerfile")


def test_no_instance_specific_names():
    """Beispiele nutzen example.org und Adressen aus 192.0.2.0/24."""
    private_ip = re.compile(r"\b(?:10\.\d+\.\d+\.\d+|192\.168\.\d+\.\d+|172\.(?:1[6-9]|2\d|3[01])\.\d+\.\d+)\b")
    for page in PUBLIC_TEXTS:
        # Das feste Subnetz des Netzes `edge` (docker-compose.caddy.yml) ist gewollt.
        text = re.sub(r"10\.250\.41\.\d+(?:/\d+)?", "", _read(page))
        assert not private_ip.search(text), f"{_rel(page)}: private Adresse"
        for host in re.findall(r"\b[\w.-]+\.(?:de|org|com|net)\b", text):
            allowed = host.endswith(("example.org", "example.com")) or host in {
                "github.com", "docs.docker.com", "rclone.org", "api.h5p.org",
            }
            assert allowed, f"{_rel(page)}: {host}"


def test_checks_are_not_empty():
    """Die Prüfungen greifen überhaupt (sonst wäre alles grün)."""
    text = "\n".join(_read(p) for p in PAGES)
    assert {"APP_PORT", "TRUSTED_PROXIES", "TLS_CERT_DIR", "SCORMIT_HOST"} <= set(CODE_SPAN.findall(text))
    assert {"APP_PORT", "SCORMIT_HOST", "COMPOSE_FILE", "H5P_SERVICE_TOKEN"} <= _env_example_variables()
    code = "\n".join(FENCE.findall(text))
    assert {"app", "db-backup", "caddy", "h5p"} <= set(_compose_services_in(code))
    assert {"app", "h5p", "db", "db-backup", "caddy"} <= _services()
    assert {"scripts/deploy.sh", "docker-compose.caddy.yml", "deploy/upgrade.json"} <= _repo_paths(text)
    assert not PRIVATE_LIST.is_file() or len(_private_paths()) > 5
    assert _compose_services_in("docker compose exec -T app tar czf - .") == ["app"]
    assert _compose_services_in("docker compose logs --tail 80 app") == ["app"]
    assert _compose_services_in("docker compose cp caddy:/data/x ./y") == ["caddy"]
    assert _compose_services_in("docker compose ps   # laufen alle?") == []
