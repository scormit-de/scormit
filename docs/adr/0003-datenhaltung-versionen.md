# ADR 0003 — Datenhaltung: Kurs als ein JSON-Dokument, Arbeitsstand und Versionen, Git-Spiegel

Datum: 2026-11-07
Status: **angenommen** (2026-11-07)

## Kontext

Festgelegt ist: Der Kursinhalt ist ein validierbares JSON-Dokument; DB-Tabellen sind Index und Rechteebene darüber. Die erste Fassung zeichnete trotzdem Tabellen `Lesson` und `Block`. Beides zugleich heißt: Daten doppelt, und bei jeder Änderung die Frage, was gilt.

Außerdem:

- Autosave erzeugt viele kleine Änderungen; Versionen sollen bewusst entstehen.
- Mehrere Autor:innen können gleichzeitig am selben Kurs arbeiten. Ohne Schutz überschreibt der Letzte den Vorletzten, ohne dass es jemand merkt.
- Claude über MCP ändert einzelne Blöcke, während jemand im Editor arbeitet.

## Entscheidung

### Ein Dokument je Kurs

- Tabelle `courses` hält Metadaten (Titel, Besitzer:in, Zeitstempel, `deleted_at`) und den **Arbeitsstand** als JSONB-Spalte `draft`.
- **Keine** Tabellen für Lektionen und Blöcke. Alle Änderungen an Lektionen und Blöcken laufen als **Operationen** über die API (`add_block`, `move_block`, …), die das Dokument in einer Transaktion mit Zeilensperre (`SELECT … FOR UPDATE`) ändern und danach gegen das Schema prüfen.
- Rechte hängen am Kurs (`course_members`), nicht an Lektionen oder Blöcken.
- Medien: Tabelle `media_assets` (SHA-256, Typ, Größe, Besitzer:in) und Verknüpfung `course_media (course_id, sha256)` – nur, damit das Aufräumen weiß, was noch gebraucht wird. Wird beim Speichern aus dem Dokument neu berechnet.

### Gleichzeitiges Bearbeiten

- Jeder Block trägt im Dokument eine Revisionsnummer `rev`, das Dokument selbst `revision`.
- Ändernde Block-Operationen nehmen optional `If-Match: "<rev>"`. Stimmt die Revision nicht, antwortet die API mit `409 BLOCK_CONFLICT` und dem aktuellen Block. Der Editor schickt `If-Match` immer, MCP darf es weglassen (dann gewinnt die Änderung, und das Audit-Log vermerkt es).
- Operationen auf verschiedenen Blöcken stören sich nicht. Zwei Personen am selben Block merken es sofort.
- Echtzeit-Mitarbeit (CRDT) bleibt „später“.

### Arbeitsstand und Version

| | Arbeitsstand | Version |
|---|---|---|
| entsteht | bei jeder Operation (Autosave) | bei „Version speichern“, bei jedem Export, vor „Wiederherstellen“ |
| änderbar | ja | nie |
| Speicher | `courses.draft` | `course_versions (course_id, number, snapshot JSONB, note, created_by, created_at, git_commit)` |
| Git | nein | ja, ein Commit |

- „Wiederherstellen“ legt zuerst eine Version des aktuellen Arbeitsstands an („vor Wiederherstellung“) und kopiert dann den Schnappschuss in den Arbeitsstand. Nichts geht verloren.
- Keine Obergrenze der Versionen im ersten Ziel (ein Kurs-JSON ist klein). Aufräumregel kommt, wenn es nötig wird.

### Git-Spiegel

- Ein Repository im Volume `git-mirror`, ein Ordner je Kurs: `courses/<course-id>/course.json`, `courses/<course-id>/h5p/<contentId>.json` (ADR 0002), `courses/<course-id>/VERSION` (Nummer, Notiz).
- Commit-Autor: Name und E-Mail der Person, die die Version angelegt hat; Committer: die Instanz.
- Medien liegen **nicht** im Git, nur ihre Hashes im JSON. So bleibt das Repository klein; Medien sichert das Backup.
- Der Commit läuft im Hintergrund (APScheduler-Job, wie in HTML-Share). Schlägt er fehl, bleibt die Version in der DB gültig; `git_commit` ist dann leer, und der nächste Lauf holt es nach. Die **Datenbank ist die Quelle der Wahrheit**, Git ist Spiegel.
- Optionaler Push an ein Remote (z. B. die eigene Gitea) über Einstellung `git_remote_url`, Zugang verschlüsselt in `app_settings` (F10: lokal, optional Push an die eigene Gitea, eigenes Konto je Instanz, Schalter beim Superadmin).
- Werkzeug: `git` im Container über `subprocess` mit festen Argumentlisten (kein Shell-String). Alternative `dulwich` (reines Python) prüfen, falls `git` das Image zu groß macht.

## Alternativen

| Alternative | Verworfen weil |
|---|---|
| Tabellen `lessons` und `blocks` mit JSON je Block | doppelte Wahrheit neben dem Dokument; Schnappschuss müsste aus Zeilen zusammengebaut werden; Sortierung über Positionsspalten ist fehleranfällig |
| Ganzes Dokument per `PUT` speichern | jede Änderung überschreibt alle Blöcke; MCP und Editor würden sich ständig stören |
| Git als Speicher (ohne DB) | Rechte, Suche, Sperren und Transaktionen fehlen; Schreiben über Git ist langsam |
| Commit je Autosave | Hunderte Commits je Sitzung, nutzloser Verlauf |

## Folgen

- Die API ist operationsbasiert; das bestimmt die Form der OpenAPI und der MCP-Werkzeuge.
- Das JSON Schema ist die einzige Definition des Inhalts. Änderungen daran brauchen eine Formatversion (`schemaVersion`) und eine Migration der Dokumente (Python-Funktion je Sprung, Test mit alten Beispieldateien).
- Suche über Blockinhalte (z. B. „alle Kurse mit Bild X“) geht über JSONB-Abfragen oder `course_media`; für das erste Ziel reicht das.
