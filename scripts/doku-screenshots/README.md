# Bildschirmfotos für die Hilfe

Die Bilder unter `docs/hilfe/bilder/` entstehen automatisch aus einem
**Wegwerf-Stapel mit erfundenen Daten** – nie aus einer echten Instanz.

| Datei | Zweck |
|---|---|
| `dev/doku-screenshots.sh` | baut App, H5P-Dienst und Datenbank im aktuellen Docker-Kontext (Projekt `scormit-doku`, Port 18082), startet die Aufnahmen und baut danach alles samt Volumes ab |
| `aufnahmen.mjs` | richtet die frische Instanz ein (Konten unter `@demo.example.org`, Kurse, Einladungscodes, Sicherung), nimmt jedes Bild aus `SHOTS` auf |
| `lib.mjs` | Browser, Anmeldung, API-Aufrufe im Browser, `snap()` mit roter Umrandung |

```sh
dev/doku-screenshots.sh                     # alle Bilder
dev/doku-screenshots.sh export benutzer     # nur Bilder, deren Name so beginnt
DOKU_KEEP=1 dev/doku-screenshots.sh h5p     # Stapel stehen lassen und beim nächsten Lauf wiederverwenden
```

- Playwright kommt aus `editor/node_modules`, Browser ist das installierte Chrome
  (`SCORMIT_E2E_CHANNEL=msedge` für Edge), wie bei `dev/e2e.sh`.
- Der Browser erreicht den Stapel unter `scormit.demo.example.org`
  (`--host-resolver-rules` nur im Aufnahme-Browser). In keinem Bild steht eine echte Adresse.
- Passwörter entstehen je Lauf zufällig und stehen nur in `dev/.doku-state.json`
  (ignoriert, wird beim Abbau gelöscht).
- HTML-Share ist eine Attrappe (`share.demo.example.org`); die Zustände der
  Verbindungen setzt das Skript direkt in der Datenbank des Stapels.
- H5P-Inhaltstypen kommen aus dem H5P-Hub; der Docker-Host braucht dafür Internet.
- Desktop-Bilder mit 1440×900, Handy-Bilder (`*-mobil-*`) mit 390×844.
- Scheitert ein Bild, legt das Skript `dev/doku-fehler-<bild>.png` ab und macht weiter.

Nach dem Lauf **jedes neue Bild ansehen**: richtige Seite, keine Fehlermeldung,
keine echten Daten. Neue Bilder brauchen einen Eintrag in `SHOTS` und einen
Verweis mit Alt-Text in einer Hilfeseite (`app/tests/test_help.py` prüft, dass jedes Bild verwendet wird und einen Alt-Text hat).
