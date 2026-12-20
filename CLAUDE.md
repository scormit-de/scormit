# Arbeitsanweisung für KI-Assistenten in Scormit

Vorgehen bei jeder Aufgabe: analysieren, Risiken nennen, vorhandene Bibliotheken prüfen, Rückfragen stellen, Plan vorlegen, erst dann bauen. Regeln für Beiträge stehen in `CONTRIBUTING.md`.

## Wo steht was

- `docs/ARCHITEKTUR.md` – Bausteine, Datenfluss, Grenzen
- `docs/adr/` – Architekturentscheidungen; `docs/herkunft.md` – was aus HTMLShare kopiert ist
- `schema/` – JSON Schema für Kurs und Blöcke (einzige Definition des Inhalts)
- `api/openapi.yaml` – Vertrag der REST-API; `docs/mcp-werkzeuge.md` – Werkzeuge über MCP
- `docs/selfhosting/` – Betrieb; `docs/hilfe/` – Hilfe in der App

## Regeln für dieses Repo

- **Scormit ist nur Autorentool.** Abspielen, Verteilen, Ergebnisse: Lernmanagementsystem oder HTMLShare. Keine Konten für Lernende, keine Daten über sie.
- **Rollen:** `superadmin` (alles), `admin` (Nutzerverwaltung, Audit), `teacher`; je Kurs `owner`/`editor`/`viewer`.
- **UI und API können dasselbe.** Admin-Scopes per Token nur mit 2FA und höchstens 30 Tage gültig; über MCP nie.
- **Kursinhalt nur über Operationen** auf dem JSON-Dokument (ADR 0003), immer gegen `schema/` geprüft (`services/course_schema.py`).
- **H5P-Inhalte sind unveränderlich:** Speichern erzeugt eine neue `contentId` (ADR 0002).
- **Code aus HTMLShare:** Herkunft in `docs/herkunft.md` pflegen; Sicherheitsfixes dort auch hier nachziehen.
- **Design wie HTMLShare:** Bootstrap 5, Bootstrap Icons, `homelab.css`; auch im React-Editor.
- UI-Texte Deutsch mit echten Umlauten, Code/Bezeichner/Commits Englisch; mobile first (375 px).
- **Keine Namen bestimmter Instanzen, Personen oder Netze** in Code, Tests, Doku und Vorgaben; Beispiele mit `example.org`.
- Neue Bibliotheken: feste Version, freie Lizenz, Eintrag in `THIRD_PARTY_LICENSES.md`.

## Tests

Python 3.12 und Postgres laufen im Container (der Docker-Kontext kann ein entfernter Rechner sein):

```bash
dev/test.sh                 # alle Tests
dev/test.sh -k stufe1 -x    # pytest-Argumente durchreichen
python -m pytest -q deploy/tests   # Skripte, Doku, Lizenzliste; ohne Datenbank
```

H5P-Dienst: `cd h5p-service && npm test`. Schemas: `python scripts/validate_schemas.py`.

Editor (`editor/`, React-PWA): `npm run typecheck`, `npm test` (vitest), `npm run build` (Editor nach `app/static/editor/`, Player nach `app/player_dist/`). E2E im Handy-Viewport: `dev/e2e.sh` baut einen Wegwerf-Stapel im Docker-Kontext und startet Playwright lokal mit Chrome (kein Browser-Download).

Nie gegen eine Instanz mit echten Daten testen oder Bildschirmfotos machen.
