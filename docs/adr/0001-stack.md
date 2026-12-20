# ADR 0001 — Stack: FastAPI-Backend, React-Editor, statischer Player, H5P-Dienst

Datum: 2026-11-07
Status: **angenommen** (2026-11-07)

## Kontext

Der SCORM-Editor braucht:

- Konten, IServ-Anmeldung, 2FA, API-Schlüssel mit Scopes, Einstellungen in der DB, Audit-Log, Einrichtungsassistent, MCP-Endpunkt. All das gibt es in HTML-Share fertig und erprobt (siehe [../herkunft.md](../herkunft.md)).
- einen Editor mit Touch-Sortierung, Rich Text, Bottom-Sheets und dem H5P-Editor auf dem Handy.
- einen Player, der im Browser im HTML-Share-Player (oder einem anderen LMS) läuft – also JavaScript – und zur SCORM-Laufzeit `scorm-again` und für H5P `h5p-standalone` mitbringt.
- H5P: Die verbreitete Server-Bibliothek `@lumieducation/h5p-server` gibt es nur für Node.

Zur Wahl standen „alles in TypeScript“ und „FastAPI + Node nur, wo nötig“.

## Entscheidung

| Teil | Technik | Läuft wo |
|---|---|---|
| Kurs-API, Auth, Einstellungen, Audit, MCP, Exporter, Git-Spiegel | Python 3.12, FastAPI, SQLAlchemy 2, Alembic, PostgreSQL 16 – Aufbau wie HTML-Share | Container `app` |
| Admin-UI, Anmeldung, Einrichtungsassistent | Jinja2 + Bootstrap 5 + htmx + Alpine | Container `app` |
| Editor | React 18 + Vite als PWA; TipTap, dnd-kit, `@lumieducation/h5p-react`, ajv | statisches Bundle, ausgeliefert von `app` unter `/editor/` |
| Player | React 18 + Vite, `scorm-again`, `h5p-standalone` | statisches Bundle, zur **Build-Zeit** erzeugt; der Exporter kopiert es ins Paket |
| H5P-Dienst | Node 22, TypeScript, `@lumieducation/h5p-server` + `h5p-express`, Dateispeicher | Container `h5p`, nur im internen Netz |
| Schemas | JSON Schema 2020-12 in `schema/`; Python `jsonschema`, im Browser `ajv` | ein Satz Dateien für beide Seiten |

Zur Laufzeit laufen **drei Dienste plus Backup**: `app`, `db`, `h5p`, `db-backup`. Node gibt es im `app`-Image nicht; das Dockerfile baut Editor und Player in einer eigenen Node-Stufe und kopiert nur `dist/`.

### Ein Port, kein Reverse Proxy im Compose

`app` veröffentlicht `APP_PORT` (Standard 8000). Der vorhandene Nginx Proxy Manager steht davor und wird über `TRUSTED_PROXIES` eingetragen, wie bei HTML-Share. Der H5P-Dienst hat **keinen** Port nach außen: Der Browser spricht ihn über `app` unter `/h5p/…` an; `app` prüft die Sitzung und leitet mit einem gemeinsamen Kennwort (`H5P_SERVICE_TOKEN`) und der Nutzer-ID im Kopf weiter. Das ist das Muster des Renderers in HTML-Share (dort ADR 0004).

### Blöcke als Plugins

Jeder Blocktyp besteht aus

- `schema/blocks/<typ>.schema.json` – JSON Schema der Blockdaten (liest auch das Backend)

und einem Ordner `frontend/blocks/<typ>/` mit
- `Editor.tsx` – mobile Bearbeitung im Bottom-Sheet
- `Player.tsx` – Anzeige im Player, barrierefrei
- `tracking.ts` – was „erledigt“ heißt, Punkte, SCORM-Interaktion

Editor und Player importieren dieselben Ordner. Das Backend liest nur die Schema-Datei; der Typname ist der Dateiname. Ein neuer Blocktyp braucht keine Änderung am Kern.

## React nur für Editor und Player

Die Oberflächen des Projekts kommen sonst ohne JavaScript-Framework aus (Jinja2, htmx, Alpine). Der Editor ist die begründete Ausnahme: Sortieren per Touch, Rich-Text-Editor, verschachtelte Bottom-Sheets, Offline-fähige PWA, und der H5P-Editor kommt als React-Komponente. Mit htmx und Alpine müsste das meiste davon selbst gebaut werden.

Die Ausnahme ist **begrenzt auf Editor und Player**. Anmeldung, Admin-UI und Einrichtungsassistent bleiben Jinja2 mit Bootstrap, damit sie aus HTML-Share übernommen werden können.

**Design wie HTML-Share (F5):** Auch der React-Editor nutzt Bootstrap 5, Bootstrap Icons und `homelab.css` aus HTML-Share (gleiche Kopfzeile, Farben, Bottom-Sheets in Offcanvas-Optik). Keine Komponenten-Bibliothek mit eigenem Look (kein MUI, kein Tailwind).

## Alternativen

| Alternative | Verworfen weil |
|---|---|
| Alles in TypeScript (z. B. Fastify/NestJS) | Auth, IServ-OIDC, 2FA, Tokens, Rollen-Matrix, Einstellungen, Audit, OAuth für MCP müssten neu geschrieben werden. In HTML-Share sind das mehrere tausend erprobte Zeilen. Gewinn wäre nur „ein Stack“. |
| Editor mit htmx + Alpine | Touch-Sortierung, TipTap und H5P-Editor sind React- bzw. JS-Komponenten mit eigenem Zustand; die Kopplung an htmx-Swaps wäre fehleranfällig. |
| Player ohne Framework (Vanilla) | Player-Komponenten könnten dann nicht in der Editor-Vorschau wiederverwendet werden. React kostet rund 45 KB gzip – bei SCORM-Paketen mit Bildern vernachlässigbar. |
| H5P in Python (eigene Implementierung) | Es gibt keine gepflegte Python-Bibliothek. Die H5P-Server-Logik (Bibliotheken, Abhängigkeiten, Editor-AJAX) nachzubauen wäre ein eigenes Projekt. |
| Exporter in Node | Der Exporter nimmt nur das fertige Player-Bundle, legt Dateien dazu und zippt. Das kann Python mit `zipfile`; ein Laufzeit-Node in `app` entfällt. |

## Folgen

- Zwei Sprachen im Repo (Python, TypeScript). Der Node-Teil zur Laufzeit ist auf den H5P-Dienst begrenzt.
- Build braucht Node; `docker compose up --build` bleibt ein Befehl.
- Der Player-Build ist für alle Exporte gleich; nur die Tracking-Schicht wird beim Start gewählt (`scorm12`, `scorm2004`, `none`).
- `h5p-server` ist GPL-3 und steckt nur im H5P-Dienst, einem eigenen Programm in einem eigenen Container. Der Editor bindet keine GPL-Bibliothek ein (geplant war `h5p-react`; gebaut wurde der H5P-Editor als iframe aus dem Dienst). Das Repo stand zunächst unter GPL-3.0-or-later; seit 2026-12-20 steht es unter AGPL-3.0-or-later, der H5P-Dienst weiter unter GPL-3.0-or-later (`h5p-service/LICENSE`).
