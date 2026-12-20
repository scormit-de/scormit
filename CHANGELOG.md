# Changelog

Alle bemerkenswerten Änderungen an Scormit werden hier dokumentiert.

Format nach [Keep a Changelog](https://keepachangelog.com/de/1.1.0/), Versionen nach [Semantic Versioning](https://semver.org/lang/de/). Solange die Version mit 0 beginnt, kann jede neue Version Dinge ändern, die Betreiber beachten müssen; sie stehen dann unter „Geändert“ ganz oben.

## [Unreleased]

## [0.12.0] — 2026-12-20

Die erste öffentliche Version. Der Quelltext liegt ab jetzt in einem eigenen Repo mit neuer Historie.

### Geändert

- **Neues Repo:** Wer eine Instanz aus dem bisherigen Repo betreibt, wechselt einmalig mit `sh scripts/deploy.sh v0.12.0 --umzug`, die Schritte stehen in `docs/selfhosting/05-updates.md`. Daten und Einstellungen bleiben.
- Inhaltlich entspricht diese Version 0.11.0.

## [0.11.0] — 2026-12-20

Die erste Version mit Nummer. Wer eine ältere Instanz betreibt, rollt sie einmal mit `sh scripts/deploy.sh v0.11.0` aus; danach gelten die Prüfungen für Versionen.

### Neu

- **Lizenztexte in jedem exportierten Kurs:** SCORM-Pakete und Offline-HTML enthalten eine Datei `LICENSES.txt` mit den Lizenzen von Player, Schriften und Formelsatz. Jede Instanz liefert die Lizenztexte der Oberfläche unter `/static/vendor/licenses/` und `/static/editor/LICENSES.txt` aus.
- Projektdateien: `CONTRIBUTING.md` mit DCO, `SECURITY.md`, Verhaltenskodex, `TRADEMARK.md`, `THIRD_PARTY_LICENSES.md`, Vorlagen für Issues und Pull Requests.
- CI prüft den Stand auf versehentlich eingecheckte Geheimnisse (gitleaks), bei Pull Requests das `Signed-off-by` jedes Commits und hält die Lizenzliste mit den Paketlisten gleich.
- **Versionen:** Scormit bekommt Versionsnummern (Git-Tags `vX.Y.Z`). `sh scripts/deploy.sh v0.11.0` rollt genau diese Version aus und prüft vorher: Tag liegt auf `main`, kein Downgrade, Vorabversionen nur mit `UPDATE_CHANNEL=rc`, Sperre über `PINNED_VERSION`, Zwischenstopps aus `deploy/upgrade.json`. Nach dem Start vergleicht das Skript die Version aus `/healthz`.
- **Fertige Images:** Ein Tag baut App und H5P-Dienst als Images (`release.yml`). Mit `PULL_IMAGES=1` in der `.env` holt `deploy.sh` sie, statt auf dem Server zu bauen; sind sie nicht erreichbar, baut es wie bisher.
- `deploy.sh --umzug` für den einmaligen Wechsel auf ein Repo ohne gemeinsame Historie.
- **Updates aus der Oberfläche:** Unter Admin → Updates sieht der Superadmin die laufende Version, neuere Versionen mit ihren Änderungen und den Verlauf, und spielt eine Version mit einem Klick ein. Dazu braucht der Server den Update-Dienst (`sudo sh deploy/updater/install.sh <instanz> <verzeichnis>`); ohne ihn zeigt die Seite, wie es über die Kommandozeile geht. Starten verlangt die Zwei-Faktor-Anmeldung und einen frischen Code. Über API-Tokens und MCP geht es nicht.
- Der Update-Dienst kann auf Wunsch jede Nacht die neueste erlaubte Version einspielen (`--auto`).
- **Selbsthosting:** Anleitung unter `docs/selfhosting/` vom Schnellstart bis zur Fehlersuche. HTTPS geht auf drei Wegen: eingebauter Caddy mit Zertifikat von Let's Encrypt (`docker-compose.caddy.yml`), eigener Proxy davor, oder eigene Zertifikatsdateien (`docker-compose.tls-dateien.yml`).
- `docs/ARCHITEKTUR.md` und `docs/api-scopes.md` (Rechte von API-Tokens; ein Test hält die Seite mit dem Code gleich).

### Geändert

- **Lizenz:** Scormit steht jetzt unter der AGPL-3.0-or-later statt der GPL-3.0-or-later. Wer Scormit verändert und anderen als Dienst anbietet, muss ihnen den geänderten Quelltext zugänglich machen. Der H5P-Dienst bleibt unter der GPL-3.0-or-later (`h5p-service/LICENSE`).
- Die App bindet den Ordner `./update-queue` (oder `UPDATE_QUEUE_HOST_DIR`) ein. Docker legt ihn beim ersten Start an; ohne Update-Dienst bleibt er leer.
- `sh scripts/deploy.sh` ohne Version nimmt weiter den neuesten Stand von `main`, warnt aber: Künftig eine Version angeben.
- Beispiele und Tests nennen keine bestimmten Instanzen mehr (`example.org`), Kommentare verweisen nicht mehr auf private Unterlagen.
- `dev/e2e.sh` und `dev/doku-screenshots.sh` lesen den Rechner des Wegwerf-Stapels aus dem Docker-Kontext (`dev/docker-host.sh`); `E2E_HOST` und `DOKU_HOST` gehen weiter.

### Sicherheit

- Über HTTPS bekommen alle Cookies das Merkmal `Secure`, und die App setzt `Strict-Transport-Security` selbst. Bisher hing beides allein am Proxy. Voraussetzung ist wie bisher, dass der Proxy in `TRUSTED_PROXIES` steht und `X-Forwarded-Proto` setzt.
- Das Audit-Log nimmt die Adresse eines Aufrufs nur noch von einem Proxy aus `TRUSTED_PROXIES` an. Bisher ließ sich der gespeicherte Hash mit einem selbst gesetzten `X-Forwarded-For` fälschen.

### Entfernt

- `MAX_UPLOAD_MB` aus `.env` und Compose: Der Wert hatte keine Wirkung. Die Grenzen für Dateien stehen unter Admin → Einstellungen.

### Behoben

- **Sicherung:** `scripts/backup.sh` bricht jetzt mit einem Fehler ab, wenn der Dump der Datenbank scheitert. Bisher blieb in dem Fall eine leere `db.sql.gz` liegen, und `deploy.sh` rollte trotzdem aus.

## Rückblick: bis zur ersten Version

Scormit entstand ab November 2026 in Stufen, ohne Versionsnummern. Der Stand vor der ersten Version:

- **Kurse bauen:** Kurs, Lektionen und Blöcke im Editor am Handy und am Rechner; Text, Bild, Video, Audio, Formeln, Akkordeon; Aufgaben (Auswahl, Lückentext, Zuordnen, Sortieren) mit Punkten; H5P-Aufgaben über einen eigenen Dienst.
- **Versionen:** Jede veröffentlichte Fassung eines Kurses bleibt erhalten und lässt sich wieder öffnen; Kurse kopieren, in den Papierkorb legen und zurückholen.
- **Export:** SCORM 1.2, SCORM 2004 und Offline-HTML, mit Vorschau in einem abgeschotteten Rahmen. Exportierte Kurse laufen ohne Netz.
- **Zusammenarbeit:** Kurse mit Kolleg:innen teilen (bearbeiten oder nur lesen).
- **Konten:** Einrichtungsassistent, Einladungen, Rollen und Rechte, Anmeldung über IServ, Zwei-Faktor-Anmeldung, Nutzungsbedingungen, Audit-Log, Sicherung und Wiederherstellung des eigenen Kontos.
- **Anbindung an HTMLShare:** Kurse direkt an eine HTMLShare-Instanz schicken.
- **Schnittstellen:** REST-API mit Tokens und Rechten; MCP-Endpunkt für KI-Assistenten mit 41 Werkzeugen und fertigen Anleitungen (Skills), Anmeldung über OAuth 2.1.
- **Betrieb:** Docker Compose, Skripte für Ausrollen mit Sicherung und Rückweg, Sicherung und Wiederherstellung, Hilfe in der App für Lehrkräfte und Admins.
