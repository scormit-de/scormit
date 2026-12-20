# Mitmachen

Schön, dass du helfen willst. Scormit ist ein kleines Projekt, das in der
Freizeit gepflegt wird. Damit Beiträge gut ankommen, hier die Regeln.

## Sprache

Oberfläche, Doku und Issues sind **Deutsch**, mit echten Umlauten. Code,
Bezeichner und Commit-Nachrichten sind **Englisch**; Kommentare folgen dem
Stil der Datei, die du änderst. Texte für Lehrkräfte: kurze Sätze, keine
Fachbegriffe ohne Erklärung, du-Form.

## Bevor du loslegst

- **Fehler:** Such kurz in den Issues, ob es ihn schon gibt. Sonst ein Issue
  mit der Vorlage „Fehler“.
- **Neue Funktion:** Erst ein Issue mit der Vorlage „Idee“, dann Code. So
  klären wir vorher, ob sie zum Projekt passt; große Pull Requests ohne
  Absprache werden oft nicht übernommen.
- **Sicherheitslücke:** nicht als Issue, siehe [SECURITY.md](SECURITY.md).

## Was Scormit ist und was nicht

Scormit ist ein **Autorentool**. Lehrkräfte bauen Kurse und exportieren sie
als SCORM-Paket oder Offline-HTML. Abspielen, Verteilen und Ergebnisse
gehören in ein Lernmanagementsystem oder in HTMLShare. Scormit hat keine
Konten für Lernende und speichert keine Daten über sie. Beiträge, die das
ändern, werden nicht übernommen.

## Lokal starten

Mit Docker, wie eine Instanz:

```sh
git clone https://github.com/scormit-de/scormit.git
cd scormit
cp .env.example .env
for key in POSTGRES_PASSWORD APP_SECRET ENCRYPTION_KEY H5P_SERVICE_TOKEN; do
  sed -i "s/^$key=.*/$key=$(openssl rand -hex 32)/" .env
done
docker compose up -d --build
```

Dann `http://localhost:8000` öffnen; der Einrichtungsassistent legt das erste
Konto an. Nach einer Änderung am Code: `docker compose up -d --build app`.

Der Editor (`editor/`, React) lässt sich getrennt bauen:

```sh
cd editor
npm ci
npm run typecheck && npm test
npm run build      # Editor nach app/static/editor/, Player nach app/player_dist/
```

## Tests

Die Python-Tests brauchen Python 3.12 und PostgreSQL 16. Am einfachsten im
Container:

```sh
dev/test.sh                 # alle Tests
dev/test.sh -k export -x    # pytest-Argumente durchreichen
```

Weitere Teile:

```sh
python -m pytest -q deploy/tests      # Skripte, Doku, Lizenzliste; ohne Datenbank
python scripts/validate_schemas.py    # Kursschema und Beispielkurs
cd h5p-service && npm test            # H5P-Dienst
cd editor && npm test                 # Editor und Player (vitest)
dev/e2e.sh                            # Editor im Handy-Format mit Playwright
```

- Jede Änderung am Verhalten bringt ihren Test mit, im selben Commit.
- Ein Fehler, der behoben wird, bekommt einen Test, der ohne die Korrektur scheitert.
- Nie gegen eine Instanz mit echten Daten testen.

## Was nie kaputtgehen darf

- **Bestehende Kurse** lassen sich nach jedem Update öffnen, bearbeiten und
  exportieren. Das Kursformat steht in `schema/`; wer es ändert, liefert eine
  Umstellung für gespeicherte Kurse mit.
- **Kursinhalt ändert sich nur über Operationen** auf dem Kursdokument
  (ADR 0003), immer gegen `schema/` geprüft. Kein Code schreibt am Dokument
  vorbei.
- **H5P-Inhalte sind unveränderlich:** Speichern erzeugt eine neue Kennung
  (ADR 0002). Ältere Kursversionen zeigen sonst andere Aufgaben.
- **Oberfläche und API können dasselbe.** Was eine Lehrkraft klicken kann, geht
  auch über die REST-API (`api/openapi.yaml`). Admin-Rechte gibt es über MCP nie.
- **Datenbank-Migrationen** (`app/alembic/versions/`) laufen beim Start von
  selbst und müssen auf einer bestehenden Instanz mit Daten funktionieren.
  Eine Migration ändert man nicht mehr, wenn sie in einer Version war.
- **Exportierte Pakete** laufen ohne Netz: keine Schrift, kein Skript, kein
  Bild von einem fremden Server.
- **Bedienbar am Handy** (375 px breit) und mit Tastatur; siehe
  `docs/barrierefreiheit.md`.

## Zweige und Commits

- Arbeite auf einem eigenen Zweig, etwa `feat/block-timeline` oder
  `fix/export-umlaut`.
- Commit-Nachrichten im Stil des Repos: `feat: …`, `fix: …`, `docs: …`,
  `test: …`, `chore: …`, `refactor: …`, dahinter ein kurzer englischer Satz.
- Ein Commit, ein Thema.
- Kein `--force` auf fremde Zweige, keine Umschreibung der Geschichte von `main`.
- Änderungen, die Nutzer:innen oder Betreiber merken, bekommen einen Eintrag
  unter „Unreleased“ in `CHANGELOG.md` und, wo nötig, in der Hilfe (`docs/hilfe/`).

## Herkunft der Beiträge (DCO)

Mit jedem Commit bestätigst du das
[Developer Certificate of Origin 1.1](https://developercertificate.org/): Der
Beitrag stammt von dir oder du darfst ihn unter der Lizenz des Projekts
weitergeben. Das zeigst du mit einer Zeile `Signed-off-by:` in jeder
Commit-Nachricht, die Git selbst anhängt:

```sh
git commit -s -m "fix: keep umlauts in export file names"
```

Der Name in der Zeile ist dein echter Name oder der Name, unter dem du im
Projekt auftrittst, mit einer erreichbaren Mailadresse. Ein Pull Request ohne
diese Zeile in allen Commits wird von der Prüfung „DCO“ abgelehnt. Nachholen
für den letzten Commit: `git commit --amend -s --no-edit`, für mehrere:
`git rebase --signoff main`, danach `git push --force-with-lease` auf deinen
eigenen Zweig.

## Neue Bibliotheken

Eine neue Abhängigkeit braucht eine freie Lizenz, die zur Lizenz des Projekts
passt, eine feste Version und einen Eintrag in
[THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md). Nichts wird zur Laufzeit
von einem CDN geladen.
