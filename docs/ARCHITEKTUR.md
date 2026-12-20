# Architektur

Scormit ist ein **Autorentool**: Lehrkräfte bauen Kurse aus Blöcken und
exportieren sie als SCORM 1.2, SCORM 2004 oder Offline-HTML. Abgespielt wird
der Kurs woanders, in einem Lernmanagementsystem oder in HTMLShare. Scormit
kennt keine Lernenden und speichert keine Ergebnisse.

Die Entscheidungen im Einzelnen stehen in [`adr/`](adr/).

## Bausteine

```
Browser ──HTTPS──> Reverse Proxy ──HTTP──> app (FastAPI, Port 8000)
                                             │  ├── PostgreSQL 16   (db, Netz „internal“)
                                             │  └── H5P-Dienst      (h5p, Netz „h5p“, ohne Port nach außen)
                                             └── Datenordner /app/data (Medien, Exporte, Git-Spiegel)
```

| Baustein | Technik | Aufgabe |
|---|---|---|
| **App** (`app/`) | Python 3.12, FastAPI, SQLAlchemy, Alembic, Jinja2 | REST-API, Anmeldung, Admin-Bereich, Hilfe, Export, MCP |
| **Editor** (`editor/src/`) | React, TypeScript, Vite; als PWA am Handy nutzbar | Kurs bearbeiten; spricht nur mit der REST-API |
| **Player** (`editor/src/player/`) | React, als ein klassisches Skript gebaut | zeigt den Kurs: in der Vorschau, im SCORM-Paket, im Offline-HTML |
| **H5P-Dienst** (`h5p-service/`) | Node 22, `@lumieducation/h5p-server` | H5P-Editor und H5P-Inhalte; nur über die App erreichbar |
| **Datenbank** | PostgreSQL 16 | Konten, Kurse, Versionen, Einstellungen, Audit-Log |

Der Editor wird beim Bauen des Images erzeugt und von der App als statische
Dateien ausgeliefert. Zur Laufzeit läuft in der App kein Node (ADR 0001).

## Der Kurs als Dokument

Ein Kurs ist **ein JSON-Dokument**: Titel, Einstellungen, Lektionen, Blöcke.
Was darin stehen darf, legt allein [`schema/`](../schema/) fest (JSON Schema
2020-12). Server (`services/course_schema.py`) und Editor (Ajv) prüfen gegen
dieselben Dateien.

- **Entwurf:** `courses.draft` in der Datenbank. Er ändert sich nur über
  **Operationen** (`services/course_ops.py`): Block einfügen, verschieben,
  ändern, löschen und so weiter. Jede Operation prüft das Ergebnis gegen das
  Schema und erhöht die Revision. Der Editor schickt die Revision mit, die er
  kennt (`If-Match`); passt sie nicht, bekommt er einen Konflikt statt einer
  überschriebenen Änderung (ADR 0003).
- **Version:** ein unveränderlicher Schnappschuss des Entwurfs
  (`course_versions`). Exportiert wird immer eine Version, nie der Entwurf.
  Auf Wunsch spiegelt die App jede Version in ein Git-Repo.
- **Medien:** Dateien liegen im Datenordner unter ihrem SHA-256; der Kurs
  verweist mit `sha256:…` darauf. Bilder verlieren beim Hochladen ihre
  Metadaten, Videos und Audio prüft und wandelt `ffmpeg`.
- **H5P:** Der Kurs verweist auf eine `contentId` im H5P-Dienst. Speichern im
  H5P-Editor erzeugt eine neue Kennung; ältere Kursversionen zeigen weiter
  ihre alte Aufgabe (ADR 0002).

## Export

`services/exporter.py` baut aus einer Version ein Paket:

1. `package_content` macht aus dem Kursdokument die Daten für den Player und
   lässt ausgeblendete Blöcke weg.
2. Dazu kommen Player (`player.js`, `player.css`), die verwendeten Medien, die
   gewählte Schrift, KaTeX bei Formeln, bei H5P-Aufgaben `h5p-standalone` mit
   den nötigen Bibliotheken, und `LICENSES.txt`.
3. SCORM-Pakete bekommen ein `imsmanifest.xml` (`services/scorm_manifest.py`),
   Offline-HTML bettet alles in eine Datei ein.

Ein Paket lädt nichts aus dem Netz. Der Player meldet Fortschritt und Punkte
über die SCORM-Schnittstelle des Systems, das ihn abspielt.

## Vorschau

Die Vorschau zeigt den Kurs im echten Player unter `/preview/{token}/…`. Das
Token ist ein Zufallswert, gilt zwei Stunden und nur für eine Kursrevision. Die
Antworten tragen `Content-Security-Policy: sandbox …`; der Browser behandelt
sie als fremde Herkunft ohne Cookies und ohne Zugriff auf die API. So kann
Code aus H5P-Bibliotheken nichts im Namen der angemeldeten Person tun
(ADR 0005). Scormit braucht deshalb nur **einen** Hostnamen.

## Anmeldung und Rechte

- **Konten:** E-Mail und Passwort (Argon2id), optional Anmeldung über IServ
  (OpenID Connect) und Zwei-Faktor-Anmeldung (TOTP). Sitzungen liegen in der
  Datenbank, das Cookie trägt nur eine Kennung.
- **Rollen:** `superadmin`, `admin`, `teacher`. Je Kurs `owner`, `editor`,
  `viewer`.
- **API-Tokens** (`sk_…`) mit Scopes, siehe [`api-scopes.md`](api-scopes.md).
  Wirksam ist immer die Schnittmenge aus Token und Rolle.
- **MCP** (`/api/v1/mcp`): Werkzeuge für KI-Assistenten, Anmeldung über Token
  oder OAuth 2.1. Die Werkzeuge rufen dieselben Dienste wie die REST-API
  (ADR 0004, ADR 0007, [`mcp-werkzeuge.md`](mcp-werkzeuge.md)). Admin-Rechte
  gibt es dort nie.
- **Schutz der Formulare:** CSRF-Token im Cookie und im Kopf der Anfrage;
  Anfragen mit Bearer-Token sind davon ausgenommen.
- **Audit-Log:** Anmeldungen, Änderungen an Konten, Rechten und Einstellungen,
  Exporte.

## H5P-Dienst

Der H5P-Dienst hat keine Datenbank und keinen Port nach außen. Die App leitet
`/h5p/…` an ihn weiter, prüft vorher Sitzung und Zugriff auf den Kurs und
schickt ein gemeinsames Geheimnis mit (`H5P_SERVICE_TOKEN`). Inhaltstypen
installiert nur der Superadmin, aus dem offiziellen H5P-Hub. Der Container
läuft ohne Schreibrechte außerhalb seines Datenordners und ohne zusätzliche
Rechte.

## Anbindung an HTMLShare

Optional. Ein Admin trägt Adresse und Partner-Schlüssel einer
HTMLShare-Instanz ein; Lehrkräfte verknüpfen ihr Konto dort einmal und können
dann einen exportierten Kurs direkt hinschicken (ADR 0006). Scormit ruft dabei
nur die eingetragene Adresse auf.

## Einstellungen und Geheimnisse

- `.env`: was vor dem Start feststehen muss (Datenbank, `APP_SECRET`,
  `ENCRYPTION_KEY`, Ports).
- Tabelle `app_settings`: alles, was ein Admin im Betrieb ändert (Mail, IServ,
  HTMLShare, Grenzen, Texte). Geheimnisse darin sind mit AES-256-GCM
  verschlüsselt; der Schlüssel ist `ENCRYPTION_KEY`.

## Versionen und Updates

Eine Version ist ein Git-Tag `vX.Y.Z` auf `main`. `scripts/deploy.sh` rollt genau einen Tag aus und
prüft vorher, ob er gilt: auf `main`, neuer als der laufende Stand, passend zu Kanal, Sperre und
Zwischenstopp (`deploy/upgrade.json`). Es sichert, startet neu und vergleicht die Version aus
`/healthz`; kommt die neue Version nicht hoch und ist die Datenbank unverändert, läuft wieder die alte.

Updates aus der Oberfläche laufen über einen Dienst auf dem Server (`deploy/updater/`), nicht über
die App. Beide teilen nur einen Ordner:

| Datei | schreibt | Inhalt |
|---|---|---|
| `releases.json` | Dienst | mögliche Versionen mit Änderungen, Kanal, Sperre |
| `request.json` | App | gewünschte Version und Kennung des Auftrags |
| `status.json` | Dienst | Stand und Ausgang des Auftrags |

Aus dem Auftrag zählt beim Dienst nur der Name der Version; er prüft ihn selbst noch einmal und ruft
dann `deploy.sh` auf. Die App hat keinen Zugriff auf Docker und kann dem Server keine Befehle geben.
In der App startet nur der Superadmin ein Update, mit Browser-Sitzung, Zwei-Faktor-Anmeldung und
frischem Code (`routers/updates.py`). API-Tokens und MCP erreichen den Endpunkt nicht.

## Was Scormit bewusst nicht tut

- keine Konten, Listen oder Ergebnisse von Lernenden,
- kein Abspielen für Klassen, keine Freigabe-Links für Lernende,
- keine Inhalte von fremden Servern zur Laufzeit (kein CDN, keine Web-Schriften),
- keine Admin-Funktionen über MCP.

## Ordner

| Ordner | Inhalt |
|---|---|
| `app/` | Server: `routers/`, `services/`, `models/`, `schemas/`, `templates/`, `alembic/`, `tests/` |
| `editor/` | Editor und Player, Tests (vitest), E2E (Playwright) |
| `h5p-service/` | H5P-Dienst |
| `schema/` | Kursschema und Beispielkurs |
| `api/` | OpenAPI-Beschreibung der REST-API |
| `scripts/` | Ausrollen, Sicherung, Wiederherstellung, Hilfswerkzeuge |
| `deploy/` | Dateien für den Betrieb und ihre Tests |
| `dev/` | Testumgebung im Container |
| `docs/` | diese Doku, ADRs, Hilfe (`hilfe/`), Selbsthosting (`selfhosting/`) |
