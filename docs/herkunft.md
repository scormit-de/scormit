# Herkunft des Codes

Stand: 2026-11-07 · Entscheidung F2: Code aus HTML-Share **kopieren, Herkunft festhalten, später gemeinsam nutzen**.

Quelle: HTMLShare (<https://github.com/htmlshare-de/htmlshare>), Stand des damals noch privaten Entwicklungs-Repos, Commit **`e4a561c`** (2026-11-07, letzter Commit auf `main` beim Kopieren).

Bis die gemeinsamen Teile in ein Paket wandern, gilt: **Sicherheitsfixes in Anmeldung, IServ-OIDC, 2FA, Tokens, CSRF und Einstellungen in beiden Repos nachziehen.** Dateien unter „unverändert“ lassen sich 1:1 aus HTML-Share übernehmen, „angepasst“ braucht einen Blick.

Nicht übernommen: Seiten, Ordner, Tags, Freigaben, Postkorb, Sicherungen, Updates, Vorschaubilder, Datenschutz-Check, Rundgang, KI-Prompt, SCORM-Abspieler, MCP und OAuth (beide kommen in Stufe 7 aus HTML-Share zurück, ADR 0004; siehe unten).

## Unverändert übernommen (50)

- `app/__init__.py`
- `app/alembic/env.py`
- `app/db.py`
- `app/exceptions.py`
- `app/rate_limit.py`
- `app/routers/__init__.py`
- `app/routers/auth.py`
- `app/routers/auth_iserv.py`
- `app/schemas/__init__.py`
- `app/schemas/_envelope.py`
- `app/schemas/api_token.py`
- `app/schemas/auth.py`
- `app/schemas/legal.py`
- `app/schemas/role_scope.py`
- `app/services/__init__.py`
- `app/services/audit.py`
- `app/services/iserv.py`
- `app/services/legal.py`
- `app/services/localtime.py`
- `app/services/mail.py`
- `app/services/oidc.py`
- `app/services/sessions.py`
- `app/services/tokens.py`
- `app/static/css/homelab-ios.css`
- `app/static/css/homelab.css`
- `app/static/icons/gen.py`
- `app/static/js/homelab-touch.js`
- `app/templates/_iserv_hinweise.html`
- `app/templates/_terms_modal.html`
- `app/templates/_zwei_faktor_card.html`
- `app/templates/admin/audit.html`
- `app/templates/admin/bestaetigen.html`
- `app/templates/admin/invite_print.html`
- `app/templates/admin/nutzungsbedingungen.html`
- `app/templates/admin/permissions.html`
- `app/templates/auth/invalid_token.html`
- `app/templates/auth/invite.html`
- `app/templates/auth/iserv_link.html`
- `app/templates/auth/join_enter.html`
- `app/templates/auth/join_invalid.html`
- `app/templates/auth/reset.html`
- `app/templates/legal_page.html`
- `app/templates/mail/maintenance.html`
- `app/tests/__init__.py`
- `app/tests/test_audit_retention.py`
- `app/tests/test_auth.py`
- `app/tests/test_localtime.py`
- `app/tests/test_mail_security.py`
- `app/tests/test_terms_acceptance.py`
- `app/tests/test_version.py`

## Übernommen und angepasst (61)

- `app/alembic/versions/0001_initial.py`
- `app/cli.py`
- `app/config.py`
- `app/deps.py`
- `app/main.py`
- `app/middleware.py`
- `app/models/__init__.py`
- `app/models/auth.py`
- `app/models/system.py`
- `app/routers/admin.py`
- `app/routers/api_tokens.py`
- `app/routers/me.py`
- `app/routers/mfa.py`
- `app/routers/role_scopes.py`
- `app/routers/setup.py`
- `app/routers/signup.py`
- `app/routers/web.py`
- `app/schemas/admin.py`
- `app/schemas/maintenance.py`
- `app/schemas/mfa.py`
- `app/schemas/setup.py`
- `app/schemas/signup.py`
- `app/schemas/user.py`
- `app/services/api_tokens.py`
- `app/services/branding.py`
- `app/services/cleanup.py`
- `app/services/crypto.py`
- `app/services/hosts.py`
- `app/services/mfa.py`
- `app/services/role_scopes.py`
- `app/services/scopes.py`
- `app/services/settings.py`
- `app/services/signup.py`
- `app/static/js/app.js`
- `app/templates/_nav.html`
- `app/templates/admin/invites.html`
- `app/templates/admin/settings.html`
- `app/templates/admin/users.html`
- `app/templates/admin/wartung.html`
- `app/templates/auth/join.html`
- `app/templates/auth/login.html`
- `app/templates/base.html`
- `app/templates/einstellungen.html`
- `app/templates/profil.html`
- `app/templates/setup/wizard.html`
- `app/tests/conftest.py`
- `app/tests/test_admin.py`
- `app/tests/test_admin_2fa.py`
- `app/tests/test_api_tokens_switch.py`
- `app/tests/test_bearer_scopes.py`
- `app/tests/test_cleanup.py`
- `app/tests/test_iserv.py`
- `app/tests/test_maintenance.py`
- `app/tests/test_me_token.py`
- `app/tests/test_profile_and_admin_edit.py`
- `app/tests/test_role_scopes.py`
- `app/tests/test_role_scopes_api.py`
- `app/tests/test_setup.py`
- `app/tests/test_setup_hosts.py`
- `app/tests/test_signup.py`
- `app/version.py`

## Neu in Scormit (unter app/) (30)

- `app/models/course.py`
- `app/routers/courses.py`
- `app/routers/h5p_proxy.py`
- `app/routers/media.py` (Stufe 2)
- `app/services/course_check.py` (Stufe 2)
- `app/services/course_ops.py` (Stufe 2)
- `app/services/course_schema.py`
- `app/services/editor_assets.py` (Stufe 2b)
- `app/services/exporter.py`, `app/services/package_content.py`, `app/services/preview.py`, `app/services/scorm_manifest.py` (Stufe 3)
- `app/routers/exports.py` (Stufe 3)
- `app/tests/test_stufe3.py` (Stufe 3)
- `app/tests/test_stufe4.py` (Stufe 4)
- `app/services/h5p.py`, `app/services/h5p_client.py`, `app/routers/h5p.py`, `app/templates/admin/h5p.html` (Stufe 5)
- `app/tests/test_stufe5.py` (Stufe 5)
- `app/services/htmlshare.py`, `app/routers/htmlshare.py`, `app/templates/admin/htmlshare.html` (Stufe 6)
- `app/tests/test_stufe6.py` (Stufe 6)
- `app/services/git_mirror.py` (Stufe 2)
- `app/services/media.py` (Stufe 2)
- `app/services/svg_sanitize.py` (Stufe 2)
- `app/tests/test_stufe1.py`
- `app/tests/test_stufe2.py` (Stufe 2)
- `app/templates/editor.html` (Stufe 2b, ersetzt `dashboard.html`)

## Stufe 7 aus HTML-Share 67e583b: MCP und OAuth (11 neue Dateien)

Quelle: HTML-Share Commit **`67e583b`** (ADR 0007 Phase 2 dort). Sicherheitsfixes in OAuth dort hier nachziehen.

- `app/routers/mcp.py` – angepasst: Hinweistext und Servername „scormit“, Werkzeuge von Scormit, statt des Rechts „KI-Assistent verbinden“ (`tokens.mcp`) Ablehnung von Tokens mit Admin-Scopes (F4), Größengrenze für Bilder per Base64
- `app/services/mcp_tools.py` – Gerüst übernommen (ToolError, ToolSpec, Argumentprüfung, Ergebnisformat, `call_tool`), alle 24 Werkzeuge neu; sie rufen die Endpunkt-Funktionen der REST-Router
- `app/services/sliding_window.py` – unverändert
- `app/tests/test_mcp.py` – Protokoll- und Zugangstests sinngemäß übernommen, Werkzeugtests neu
- `app/models/oauth.py` – angepasst (Index auf `oauth_refresh_tokens.api_token_id` im Modell, damit `alembic check` sauber bleibt)
- `app/alembic/versions/0003_oauth.py` – nach HTML-Share `0024_mcp_oauth.py`, Constraint-Namen nach Naming-Convention
- `app/services/oauth.py` – angepasst: `MCP_SCOPES` = Kurs-Scopes, Rollenrechte aus `role_scopes.load_for_role` statt `permissions.effective`, Admin-Scopes nie (F4), Client-IDs `scc_`
- `app/routers/oauth.py` – angepasst (Branding-Vorgaben, Realm `scormit-oauth`)
- `app/templates/auth/oauth_consent.html` – angepasst (Text: Kurse statt Seiten)
- `app/templates/auth/oauth_error.html` – unverändert
- `app/tests/test_mcp_oauth.py` – angepasst (Scopes, Rollen-Matrix, Werkzeuge)
- Teile von `deps.py` (Ressourcenbindung in `_from_bearer`, `resource_matches` aus `services/api_tokens.py`), `models/auth.py` (`ApiToken.oauth_client_id`, `resource`, `is_oauth`), `routers/web.py` (Anmelde-Hinweis, Rücksprung zur Einwilligung), `routers/api_tokens.py` und `services/api_tokens.py` (OAuth-Verbindungen nicht in der Token-Liste), `services/cleanup.py`, `middleware.py` (CSRF-Ausnahmen), `main.py`, `templates/auth/login.html`, `templates/einstellungen.html` („Verbundene Apps“) – Dateien stehen schon unter „angepasst“

## Stufe 10 aus HTML-Share 29822d4: MCP-Skills (ADR 0007)

Quelle: HTML-Share Commit **`29822d4`** (Version 0.28.1, dort ADR 0011). Die Skills-Erweiterung ist Beta: Änderungen am Format dort hier nachziehen.

- `app/services/mcp_skills.py` – Katalog und Rendern übernommen (`SkillSpec`, `by_uri`, `entry`, `resource`, Prüfsumme aus den ausgelieferten Bytes); die fünf Skills, ihr Kontext und die Vorlagen `app/templates/skills/*.md.j2` sind neu
- `app/routers/mcp.py` – übernommen: `skills/list`, `skills/get`, `resources/list`, `resources/read`, `ttlMs`/`cacheScope`, `Mcp-Name` bei `resources/read`, Fähigkeiten in `server/discover`. Abweichung: kein Schalter `mcp_skills_enabled`, keine Gruppen-Schalter
- `app/services/mcp_tools.py` – `get_regeln` und `scope=None` übernommen; die übrigen zwölf neuen Werkzeuge sind neu (HTML-Share hat stattdessen Ordner- und Versions-Werkzeuge)
- `app/tests/test_mcp_ausbau.py` – Protokolltests der Skills sinngemäß aus `app/tests/test_mcp_skills.py`, Werkzeugtests neu
- Neu ohne Vorbild: `deps.session_or_scope`, Scope `backups:write`, `app/alembic/versions/0006_backups_scope.py`

## Stufe 9c aus HTML-Share: Konto-Sicherung

Vorlage: HTML-Share `app/services/backups.py`, `app/services/backup_import.py`, `app/routers/backups.py`,
Plan `docs/plans/2026-11-06-nutzer-backup.md`. Übernommen sind Abläufe und Schutz, kein Code 1:1, weil
Scormit Kurse statt Seiten sichert und ein eigenes Format hat:

- `app/services/backups.py` – neu nach Vorlage: Auftrag je Person, Tagesgrenze, nur die neueste bleibt,
  Bau im Hintergrund mit Advisory-Lock, Platzprüfung, hängende Aufträge → `failed`, Erinnerung und
  automatische Sicherung, Mail ohne Download-Link, Aufräumen.
- `app/services/backup_import.py` – neu nach Vorlage `packages._plan_import`: Prüfen vor dem ersten
  Schreiben (Pfade, Symlinks, Manifest, Größe, SHA-256, Formatversion), Versionsvertrag über
  `backup_format_version` statt App-Version.
- `app/routers/backups.py`, `app/models/backup.py`, Migration `0005` – neu (Tabelle `user_backups` wie HTML-Share,
  ohne `extras`).
- Sicherheitsfixes in HTML-Share an diesen Stellen hier prüfen und nachziehen.

## Rollenbezogene Hilfe aus HTML-Share (`f5533dd`)

Skill „app-hilfe-doku“: Hilfeseiten unter `docs/hilfe/`, Hilfe-Menü (?) in der Navigation.

- `app/services/help.py` – angepasst: ohne Erklärvideos (kein `videos/`, kein `help_video_public`), Bilder nur PNG/JPG
- `app/routers/help.py` – angepasst: ohne Video-Routen und öffentliche Seite `/info/video/…`, `/hilfe` leitet auf `/hilfe/themen`
- `app/templates/hilfe/seite.html`, `app/templates/hilfe/neu.html` – übernommen („Neuigkeiten“ heißt „Was ist neu?“)
- `app/templates/hilfe/themen.html` – angepasst: ohne Videokarte, Rundgang und Kurzüberblick
- `app/templates/_nav.html` – Hilfe-Menü nach HTML-Share; „Hilfe zu dieser Seite“ nimmt die Adresse beim Klick (React-Router)
- `app/static/css/homelab.css` – Abschnitt „Hilfeseiten“ aus HTML-Share ergänzt
- `scripts/doku-index.py` – übernommen; `app/tests/test_help.py` – angepasst (Rollen admin/superadmin/teacher, Editor)
- `scripts/doku-screenshots/` und `dev/doku-screenshots.sh` – neu (Node-Playwright gegen Wegwerf-Stapel statt Python-Renderer-Container)

### Danach in Scormit geändert (offene Punkte, 2026-11-20)

Diese Stellen weichen jetzt von HTML-Share ab (beim Nachziehen von Fixes beachten):

- `app/services/mail.py` – Betreff und Text nennen `app_name` statt „HTMLShare“, Gültigkeit der Links aus den Einstellungen, Name im HTML maskiert
- `app/services/legal.py` – Vorlage der Nutzungsbedingungen mit `{app_name}` und Scormit-Inhalten; `default_text` in `GET /admin/legal/terms`
- `app/routers/auth.py` – `local_login_enabled` wirkt für Lehrkräfte; `app/routers/admin.py` verhindert das Abschalten ohne IServ
- `app/services/mfa.py`, `app/routers/mfa.py`, `app/routers/auth_iserv.py` – Vorgabe-Name „Scormit“
- Templates: `admin/permissions.html` (Sperren wie der Server), `admin/users.html` („IServ-Verknüpfung lösen“), `admin/audit.html` (Blättern), `admin/settings.html`, `admin/invites.html`, `admin/nutzungsbedingungen.html`, `_zwei_faktor_card.html` (toter Update-Hinweis entfernt)

## Außerhalb von `app/`

- `alembic.ini`, `pytest.ini`, `docker-entrypoint.sh`, `scripts/fetch-vendor.sh` – übernommen (fetch-vendor gekürzt)
- `Dockerfile`, `docker-compose.yml`, `.env.example`, `requirements.txt` – nach HTML-Share-Vorlage angepasst
- `app/alembic/versions/0001_initial.py` – neu erzeugt (keine HTML-Share-Migrationen), Teil-Indizes aus HTML-Share übernommen
- `app/alembic/versions/0002_htmlshare.py` – neu (Stufe 6)
- `h5p-service/` – neu (Muster aus Spike 0.4)
- `scripts/backup.sh`, `scripts/restore.sh`, `scripts/deploy.sh`, `scripts/new-instance.sh`, `scripts/lib-env.sh` – neu (Stufe 8), Ablauf von `deploy.sh` angelehnt an HTML-Share `scripts/deploy.sh`, ohne Signaturprüfung und Update-Dienst
- `app/tests/test_stufe8.py` – neu (Stufe 8)
- `editor/` – neu (React-PWA, Stufe 2b); Design über Bootstrap und `homelab.css` aus dem Vendor-Bundle der App
- `editor/src/player/` – neu (Player, Stufe 3), eigenes CSS

## Fremde Bestandteile in Paketen und Vorschau (Stufe 3)

| Was | Wo | Lizenz |
|---|---|---|
| React, React DOM | `player.js` in jedem Paket | MIT |
| Schriften Atkinson Hyperlegible, Open Sans, Andika (über `@fontsource`, nur woff2, latin/latin-ext) | `fonts/` im Paket, nur die gewählte Schrift | SIL Open Font License 1.1 – der Hinweis steht in jeder `fonts/<schrift>.css` |
| `scorm-again` 3.5.0 | nur `runtime.js` der Vorschau, **nicht** in Paketen | MIT |
| `h5p-standalone` 3.8.2 | `h5p-standalone/` in Paketen mit H5P-Blöcken und in der Vorschau | MIT |
| H5P-Bibliotheken aus dem Hub (z. B. H5P.MultiChoice) | `h5p/libraries/` in Paketen mit H5P-Blöcken | je Bibliothek (meist MIT); Angaben in `library.json` |
| `katex` 0.19.1 (Stufe 9a) | `katex/` (Skript, Stil, nur WOFF2-Schriften) in Paketen und Vorschau von Kursen mit Formeln; im Editor nachgeladen | MIT – Hinweis in `katex/katex.css` |
| `ffmpeg`/`ffprobe` (Debian-Paket, Stufe 9a) | nur im App-Image: prüfen, neu verpacken, umwandeln; als Programm aufgerufen, nicht eingebunden | LGPL 2.1+/GPL 2+ (Debian-Build mit libx264) – nichts davon landet in Paketen |

SCORM-XSDs (IMS, ADL) kommen über `scripts/fetch-scorm-xsd.sh` von scorm.com (Rustici) nur ins Test-Image und in die CI. Die IMS-Dateien tragen „Copyright (c) 2001 IMS GLC, Inc.“ ohne ausdrückliche Weitergabelizenz, die ADL-Dateien keinen Hinweis; deshalb liegen sie weder im Repo noch in Paketen.
