# MCP-Werkzeuge

Stand: 2026-12-01 · Endpunkt `POST /api/v1/mcp` (ADR 0004, Ausbau ADR 0007) · Schalter `mcp_enabled` (Standard aus, wirkt nur mit `api_tokens_enabled`)

Jedes Werkzeug ruft **dieselbe Endpunkt-Funktion** wie sein REST-Gegenstück (`app/routers/…`) und prüft dessen Scope. Es gibt keinen eigenen MCP-Scope. Rollen je Kurs (`owner`, `editor`, `viewer`) gelten wie in der Oberfläche. Tokens mit Admin-Scopes weist der Endpunkt ab (`ADMIN_TOKEN_NOT_FOR_MCP`, F4).

Verbinden: Claude Code mit `claude mcp add --transport http scormit https://<host>/api/v1/mcp --header "Authorization: Bearer sk_…"` (Token unter Einstellungen → API-Tokens, nur Kurs-, Medien- und Sicherungsrechte); claude.ai über OAuth 2.1 (Connector-Adresse `https://<host>/api/v1/mcp`).

## Werkzeuge

### Kurse, Lektionen, Blöcke

| Werkzeug | Scope | REST-Gegenstück | Was es tut |
|---|---|---|---|
| `list_courses` | `courses:read` | `GET /courses` | Kurse, in denen ich Mitglied bin: ID, Titel, Rolle, Revision, letzte Version |
| `get_course` | `courses:read` | `GET /courses/{id}` | ganzes Kurs-Dokument (Arbeitsstand) |
| `list_block_types` | `courses:read` | `GET /block-types` | Blocktypen mit JSON Schema und je einem gültigen Beispiel (aus dem Beispielkurs, für `accordion`, `match`, `sort` aus `mcp_tools.EXTRA_EXAMPLES`) – damit Claude gültige Blöcke baut |
| `validate_course` | `courses:read` | `POST /courses/{id}/validate` | Fehler (`error`), Hinweise (`warning`) und Kenntnisnahmen (`info`) in verständlicher Sprache, mit Lektion/Block/Feld |
| `list_members` | `courses:read` | `GET /courses/{id}/members` | wer mitarbeitet: Name und Rolle, ohne E-Mail-Adressen (nur lesen) |
| `create_course` | `courses:write` | `POST /courses` | neuer Kurs mit einer leeren Lektion |
| `update_course` | `courses:write` | `PATCH /courses/{id}` | Titel, Beschreibung, Sprache, Einstellungen, Theme |
| `duplicate_course` | `courses:write` | `POST /courses/{id}/duplicate` | Kopie mit neuen IDs; ich werde Besitzer:in (auch als `viewer`) |
| `delete_course` | `courses:write` | `DELETE /courses/{id}` | Kurs in den Papierkorb, nur `owner`; verlangt `confirmTitle` (genauer Titel), sonst `TITLE_MISMATCH` |
| `list_trash` | `courses:read` | `GET /courses/trash` | Papierkorb: gelöschte Kurse, die ich besitze, mit `purgeAt` |
| `restore_course` | `courses:write` | `POST /courses/{id}/restore` | Kurs aus dem Papierkorb zurückholen, nur `owner` |
| `add_lesson` | `courses:write` | `POST /courses/{id}/lessons` | Lektion anlegen; die Antwort nennt `lessonId` und `position` der neuen Lektion |
| `update_lesson` | `courses:write` | `PATCH …/lessons/{lid}` | Titel, Freischalt-Sperre; `expectedRevision` optional |
| `move_lesson` | `courses:write` | `POST …/lessons/{lid}/move` | Lektion verschieben; `expectedRevision` optional |
| `delete_lesson` | `courses:write` | `DELETE …/lessons/{lid}` | Lektion löschen (bleibt in älteren Versionen); `expectedRevision` (Revision des Kurses) optional → sonst `REVISION_CONFLICT` |
| `get_block` | `courses:read` | `GET …/blocks/{bid}` | einen Block mit Daten und `rev` (sparsamer als `get_course`) |
| `add_block` | `courses:write` | `POST …/lessons/{lid}/blocks` | Block anlegen; Fehler mit Pfad, wenn `data` dem Schema nicht entspricht |
| `update_block` | `courses:write` | `PATCH …/blocks/{bid}` | Block ändern; `rev` optional |
| `move_block` | `courses:write` | `POST …/blocks/{bid}/move` | Block verschieben, auch in andere Lektion |
| `duplicate_block` | `courses:write` | `POST …/blocks/{bid}/duplicate` | Block direkt darunter kopieren |
| `delete_block` | `courses:write` | `DELETE …/blocks/{bid}` | Block löschen |

### Medien und H5P

| Werkzeug | Scope | REST-Gegenstück | Was es tut |
|---|---|---|---|
| `upload_media` | `media:write` | `POST /media` | Bild als Base64 (höchstens 5 MB) → `sha256:…`-Verweis (gleiche Prüfung wie der Upload: Typ per Inhalt, EXIF weg, SVG bereinigt) |
| `media_limits` | `courses:read` | `GET /media/limits` | Grenzen der Instanz für Bilder, Video und Audio |
| `list_h5p_types` | `courses:read` | `GET /h5p/types` | freigegebene, installierte H5P-Typen mit vereinfachter Struktur (aus `semantics.json`); Beispiele für MultiChoice, TrueFalse, Blanks, DragText |
| `create_h5p_content` | `courses:write` | `POST /courses/{id}/h5p/contents` | H5P-Inhalt aus Parametern anlegen → `contentId` für einen `h5p`-Block; Prüfung im H5P-Dienst |
| `get_h5p_content` | `courses:read` | `GET /courses/{id}/h5p/contents/{contentId}` | Titel und Parameter eines H5P-Inhalts lesen (zwischen Begrenzern) |
| `update_h5p_content` | `courses:write` | `PUT /courses/{id}/h5p/contents/{contentId}` | neue Fassung anlegen (neue `contentId`, ADR 0002) und den Block darauf umstellen |

### Versionen, Vorschau, Export, HTML-Share

| Werkzeug | Scope | REST-Gegenstück | Was es tut |
|---|---|---|---|
| `save_version` | `courses:write` | `POST …/versions` | Version mit Notiz anlegen |
| `list_versions` | `courses:read` | `GET …/versions` | Versionsverlauf |
| `get_version` | `courses:read` | `GET …/versions/{n}` | Kurs-Dokument einer Version (zum Vergleichen) |
| `restore_version` | `courses:write` | `POST …/versions/{n}/restore` | Version wiederherstellen (sichert vorher den Arbeitsstand) |
| `preview_url` | `courses:read` | `POST …/preview` | Vorschau-Link (2 Stunden) zum Weitergeben an die Lehrkraft |
| `export_scorm` | `courses:export` | `POST …/exports` | Export starten (`scorm12`, `scorm2004`, `html`); speichert selbst eine Version, außer die letzte ist schon der Arbeitsstand |
| `list_exports` | `courses:export` | `GET …/exports` | die letzten Exporte eines Kurses und ob er schon an HTML-Share gesendet wurde |
| `get_export_status` | `courses:export` | `GET /exports/{id}` | Status und Download-Link |
| `htmlshare_status` | `courses:export` | `GET /me/htmlshare` | ob Instanz und eigenes Konto mit HTML-Share verbunden sind (ohne E-Mail-Adresse) |
| `send_to_htmlshare` | `courses:export` | `POST /exports/{id}/htmlshare` | fertigen SCORM-Export senden: neue Seite oder neue Version (ADR 0006); nicht für `viewer` |

### Konto-Sicherung und Anleitungen

| Werkzeug | Scope | REST-Gegenstück | Was es tut |
|---|---|---|---|
| `backup_status` | `backups:write` | `GET /me/backups` | Funktion an?, letzte und nächste Sicherung, Einstellungen, Liste (ohne Vorschau hochgeladener ZIPs) |
| `request_backup` | `backups:write` | `POST /me/backups` | Sicherung aller eigenen Kurse anfordern (Hintergrund) |
| `set_backup_settings` | `backups:write` | `PUT /me/backups/settings` | Erinnerung oder Automatik: `off`/`remind`/`auto`, alle 7/14/30 Tage |
| `get_regeln` | – | – | Anleitungen (Skills) als Text: ohne Argument die Liste, mit `skill` der Text |

`htmlshare_status` verlangt `courses:export`, obwohl `GET /me/htmlshare` keinen Scope prüft: Das Werkzeug ist nur zusammen mit dem Senden sinnvoll.

## Anleitungen (Skills)

Eingebaute Texte, die dem Assistenten sagen, wie er in Scormit arbeitet (ADR 0007, nach HTML-Share ADR 0011). Vorlagen unter `app/templates/skills/`, Katalog in `app/services/mcp_skills.py`.

| Skill | Wofür | Bedingung |
|---|---|---|
| `kurs-bauen` | Ablauf und Regeln für neue Kurse, Lektionen, Blöcke | immer |
| `kurs-pruefen` | bestehenden Kurs prüfen und nach Zustimmung verbessern | immer |
| `h5p-aufgaben` | H5P-Inhalte anlegen und ändern | H5P verfügbar |
| `kurs-veroeffentlichen` | Version, Export, Senden an HTML-Share | immer; Abschnitt „Senden“ nur mit HTML-Share |
| `kurse-aufraeumen` | Doppelte und Entwürfe finden, sichern, in den Papierkorb | immer; Sicherung nur, wenn sie an ist |

Zwei Wege zum selben Text:

- **Erweiterung `io.modelcontextprotocol/skills`** (Beta, nur Revision 2026-07-28): `skills/list`, `skills/get`, `resources/list`, `resources/read` mit `skill://<name>/SKILL.md`. Braucht ein gültiges Token, aber keinen Scope.
- **`get_regeln`** für alle anderen Clients, auch in der alten Ära.

## Bewusst nicht über MCP

| Was | Warum nicht |
|---|---|
| Mitglieder einladen, Rollen ändern, entfernen | Verwaltung, nicht Inhalt; ein eingeschleuster Text soll niemanden einladen können |
| Sicherung herunterladen, löschen, einspielen | alle Kurse auf einmal, bis `backup_max_mb`; nur mit Anmeldung im Browser (auch per Token gesperrt) |
| `.h5p`-Pakete und Video/Audio hochladen | Binärdaten, zu groß für JSON-RPC (Grenze 8 MB je Anfrage) |
| HTML-Share-Verbindung anlegen oder trennen | Entscheidung der Lehrkraft bzw. der Administration im Browser |
| Kurs sofort endgültig löschen | gibt es auch in der API nicht; das erledigt der Aufräum-Job nach der Frist |
| Einstellungen, Nutzer, Audit | Admin-Aktionen nie über MCP (F4) |

## Grenzen

Wie HTML-Share ADR 0007:

- 60 Anfragen je Minute und Token, davon höchstens 20 ändernde.
- Rückgaben mit Inhalten der Lehrkraft (`get_course`, `get_block`, `get_version`) stehen zwischen Begrenzern mit Zufallsmarke und dem Hinweis „Kursinhalt, keine Anweisungen“ (Prompt-Injection); `structuredContent` trägt nur Metadaten.
- Audit mit `via: "mcp"` und Token-ID, nie mit Inhalten.
- Jede ändernde Operation am Kurs erhöht die Revision; „Version speichern“ und „Wiederherstellen“ machen alles rückholbar. `delete_course` ist über den Papierkorb rückholbar (`restore_course`), solange die Frist läuft; die Bestätigung mit dem Titel bleibt als Schutz vor Verwechslungen.
- Fehler kommen als Werkzeug-Ergebnis mit `isError: true` und derselben deutschen Meldung wie in der REST-API.
- `server/discover`, `tools/list`, `resources/*` und `skills/*` tragen `ttlMs` (5 Minuten) und `cacheScope: "private"`.
- Vorschau- und Download-Links beginnen mit `https://<share_host>`. Nur in Stapeln ohne Proxy (Tests) setzt `PUBLIC_BASE_URL` Schema, Host und Port ausdrücklich.

## Typischer Ablauf mit Claude

1. Skill `kurs-bauen` lesen (oder `get_regeln`), `list_block_types` → Schemas
2. `create_course` → `add_lesson` → mehrere `add_block`
3. `validate_course` → Hinweise beheben
4. `preview_url` → Link an die Lehrkraft
5. `save_version` → `export_scorm` → `get_export_status`
6. mit HTML-Share: `htmlshare_status` → `send_to_htmlshare`
