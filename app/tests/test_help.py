"""Rollenbezogene Hilfe (services/help.py, routers/help.py, docs/hilfe).

- Das Hilfe-Menü (?) erscheint für jede Rolle auf Serverseiten und im Editor
- Lehrkräfte sehen nur ihren Bereich, Admins und Superadmins beide
- „Hilfe zu dieser Seite“ führt zur passenden Seite, sonst zur Übersicht
- Alle Verweise und Bilder in den Hilfeseiten zeigen auf Vorhandenes
- ``hilfe-index.json`` passt zum Frontmatter
"""
from __future__ import annotations

import json
import re

import pytest

from app.services import help as help_svc

MENU = ('data-hs="nav-hilfe"', 'data-hs="nav-hilfe-seite"', 'href="/hilfe/themen"', 'href="/hilfe/neu"')


def _hrefs(html: str) -> list[str]:
    return re.findall(r'(?:href|src)="([^"]+)"', html)


@pytest.fixture
def roles(client, make_teacher):
    """Clients je Rolle: ``superadmin`` (Einrichtung), ``admin``, ``teacher``."""
    teacher, _ = make_teacher()
    admin, admin_id = make_teacher(first="Alex", last="Admin", email="alex@example.com")
    r = client.put(f"/api/v1/admin/users/{admin_id}", json={"role": "admin"})
    assert r.status_code == 200, r.text
    return {"superadmin": client, "admin": admin, "teacher": teacher}


@pytest.mark.parametrize("role", ["superadmin", "admin", "teacher"])
@pytest.mark.parametrize("path", ["/dashboard", "/profil", "/hilfe/themen"])
def test_help_menu_for_every_role(roles, role, path):
    html = roles[role].get(path).text
    for marker in MENU:
        assert marker in html, (role, path, marker)
    assert f'href="/hilfe/zu?pfad={path}"' in html


def test_help_menu_in_course_editor(roles):
    # Der Editor (React) hängt unter derselben Navigation.
    r = roles["teacher"].post("/api/v1/courses", json={"title": "Hilfetest"})
    assert r.status_code == 201, r.text
    course_id = r.json()["data"]["course"]["id"]
    html = roles["teacher"].get(f"/editor/kurs/{course_id}").text
    assert 'data-hs="editor-root"' in html
    for marker in MENU:
        assert marker in html
    # Kursliste und Editor wechseln die Adresse ohne Neuladen: Der Link nimmt sie beim Klick.
    assert "encodeURIComponent(location.pathname)" in html


def test_teacher_sees_only_own_area(roles):
    teacher = roles["teacher"]
    html = teacher.get("/hilfe/themen").text
    assert 'data-hs="hilfe-bereich-lehrkraefte"' in html
    assert 'data-hs="hilfe-bereich-admin"' not in html
    assert "/hilfe/themen/admin/" not in html
    # Der Admin-Bereich antwortet wie eine unbekannte Seite.
    admin_page = help_svc.pages_in("admin")[0]
    assert teacher.get(admin_page.url).status_code == 404
    image = next(iter(sorted((help_svc.HELP_DIR / "bilder" / "admin").glob("*.png"))), None)
    if image is not None:
        assert teacher.get(f"/hilfe/bilder/admin/{image.name}").status_code == 404


@pytest.mark.parametrize("role", ["superadmin", "admin"])
def test_admins_see_both_areas(roles, role):
    c = roles[role]
    html = c.get("/hilfe/themen").text
    assert 'data-hs="hilfe-bereich-lehrkraefte"' in html
    assert 'data-hs="hilfe-bereich-admin"' in html
    for area in help_svc.AREAS:
        page = help_svc.pages_in(area)[0]
        r = c.get(page.url)
        assert r.status_code == 200
        assert page.title in r.text


def test_help_needs_login(client, completed_setup):
    client.post("/api/v1/auth/logout")
    client.cookies.clear()
    for url in ("/hilfe/themen", "/hilfe/neu", "/hilfe/zu?pfad=/dashboard"):
        r = client.get(url, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/"
    page = help_svc.pages_in("lehrkraefte")[0]
    assert client.get(page.url, follow_redirects=False).status_code == 303
    assert client.get("/hilfe/bilder/lehrkraefte/schnellstart-1.png").status_code == 404


def test_help_for_route(roles):
    teacher, admin = roles["teacher"], roles["admin"]
    r = teacher.get("/hilfe/zu?pfad=/dashboard", follow_redirects=False)
    assert r.headers["location"] == "/hilfe/themen/lehrkraefte/schnellstart"
    r = teacher.get("/hilfe/zu?pfad=/editor/kurs/5b0f7c1e-0000-4000-8000-000000000000", follow_redirects=False)
    assert r.headers["location"].startswith("/hilfe/themen/lehrkraefte/")
    r = teacher.get("/hilfe/zu?pfad=/gibt-es-nicht", follow_redirects=False)
    assert r.headers["location"] == "/hilfe/themen"
    # Admin-Routen kennt die Lehrkraft nicht, der Admin schon.
    r = teacher.get("/hilfe/zu?pfad=/admin/users", follow_redirects=False)
    assert r.headers["location"] == "/hilfe/themen"
    r = admin.get("/hilfe/zu?pfad=/admin/users", follow_redirects=False)
    assert r.headers["location"].startswith("/hilfe/themen/admin/")


def test_every_app_page_has_help():
    """Jede Seite der App, die Lehrkräfte oder Admins öffnen, hat eine Hilfeseite."""
    teacher = ("/dashboard", "/editor/kurs/{course_id}", "/profil", "/einstellungen")
    admin = (
        "/admin/users", "/admin/einladungen", "/admin/audit", "/admin/htmlshare",
        "/admin/settings", "/admin/permissions", "/admin/h5p",
        "/admin/nutzungsbedingungen", "/admin/wartung",
    )
    index = help_svc.build_index()
    missing = [r for r in teacher if r not in index["lehrkraefte"]]
    missing += [r for r in admin if r not in index["admin"]]
    assert not missing, missing


def test_every_area_has_required_pages():
    for area in help_svc.AREAS:
        slugs = {p.slug for p in help_svc.pages_in(area)}
        assert "haeufige-fragen" in slugs, area
        assert len(slugs) >= 5, area
    assert help_svc.get_page("lehrkraefte", "schnellstart") is not None
    for slug in ("installation", "konfiguration", "rollen-und-rechte", "backup-und-update", "datenschutz"):
        assert help_svc.get_page("admin", slug) is not None, slug


def test_links_and_images_resolve():
    """Jeder interne Verweis zeigt auf eine vorhandene Seite, jedes Bild liegt vor."""
    pages = [p for a in help_svc.AREAS for p in help_svc.pages_in(a)]
    pages += [p for a in help_svc.AREAS if (p := help_svc.get_page(a, "index"))]
    assert pages
    problems = []
    for page in pages:
        for target in _hrefs(page.html):
            path = target.split("#", 1)[0]
            if re.match(r"^(https?:|mailto:)", target) or not path:
                continue
            m = re.match(r"^/hilfe/themen/([a-z]+)/([a-z0-9-]+)$", path)
            if m:
                if help_svc.get_page(m.group(1), m.group(2)) is None:
                    problems.append(f"{page.area}/{page.slug}: {target}")
                elif page.area == "lehrkraefte" and m.group(1) == "admin":
                    problems.append(f"{page.area}/{page.slug}: Verweis in den Admin-Bereich {target}")
                continue
            m = re.match(r"^/hilfe/bilder/([a-z]+)/([a-z0-9.-]+)$", path)
            if m:
                if help_svc.media_path("bilder", m.group(1), m.group(2)) is None:
                    problems.append(f"{page.area}/{page.slug}: Bild fehlt {target}")
                elif m.group(1) != page.area:
                    problems.append(f"{page.area}/{page.slug}: Bild aus fremdem Bereich {target}")
                continue
            if path in ("/hilfe/themen", "/hilfe/neu"):
                continue
            if path.startswith("/"):
                continue  # Verweis in die App (z. B. /profil)
            problems.append(f"{page.area}/{page.slug}: unbekannter Verweis {target}")
    assert not problems, "\n".join(problems)


def test_images_have_alt_text():
    for area in help_svc.AREAS:
        for page in help_svc.pages_in(area):
            for tag in re.findall(r"<img[^>]*>", page.html):
                alt = re.search(r'alt="([^"]*)"', tag)
                assert alt and len(alt.group(1)) >= 10, f"{area}/{page.slug}: {tag}"


def test_every_image_is_used():
    used = set()
    for area in help_svc.AREAS:
        for page in help_svc.pages_in(area):
            used.update(re.findall(r'src="/hilfe/bilder/([a-z]+/[a-z0-9.-]+)"', page.html))
    files = {
        f"{p.parent.name}/{p.name}" for p in (help_svc.HELP_DIR / "bilder").glob("*/*.png")
    }
    assert not files - used, sorted(files - used)


def test_index_file_matches_frontmatter():
    stored = json.loads((help_svc.HELP_DIR / "hilfe-index.json").read_text(encoding="utf-8"))
    assert stored == help_svc.build_index()
    for area, routes in stored.items():
        for slug in routes.values():
            assert help_svc.get_page(area, slug) is not None


def test_news_only_own_area(roles):
    assert roles["teacher"].get("/hilfe/neu").status_code == 200
    names = {name for _, parts in help_svc.news_for(("lehrkraefte",)) for name, _ in parts}
    assert names <= {"Lehrkräfte"}
    assert help_svc.news_for(("lehrkraefte", "admin"))


def test_media_path_rejects_traversal():
    assert help_svc.media_path("bilder", "..", "x.png") is None
    assert help_svc.media_path("bilder", "lehrkraefte", "../x.png") is None
    assert help_svc.media_path("videos", "x.png") is None
    assert help_svc.get_page("lehrkraefte", "../admin/index") is None
