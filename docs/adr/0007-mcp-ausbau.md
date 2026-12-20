# ADR 0007 — MCP-Ausbau: Skills, Aufräum- und Versand-Werkzeuge, Konto-Sicherung

Datum: 2026-12-01
Status: **angenommen** (2026-12-01: Sicherung „Stand + anfordern“, Mitglieder „nur auflisten“, kein eigener Schalter)

## Kontext

ADR 0004 hat den MCP-Endpunkt aus HTML-Share übernommen (Stand `67e583b`): 24 Werkzeuge für Kursinhalt, Versionen, Export und H5P, dazu OAuth 2.1. HTML-Share ist seither bei 0.28.1 und hat seinen Endpunkt ausgebaut (dort ADR 0011, `29822d4`): eingebaute Anleitungen über die MCP-Erweiterung „Skills“, das Ersatz-Werkzeug `get_regeln`, Cache-Hinweise und Werkzeuge zum Sortieren und Aufräumen.

In Scormit kamen nach Stufe 7 Funktionen dazu, die UI und REST-API können, MCP aber nicht: Kurs kopieren und löschen, Senden an HTML-Share (Stufe 6), Konto-Sicherung (Stufe 9c). Die Regel „UI und API können dasselbe“ gilt laut ADR 0004 auch für MCP.

### Bestandsaufnahme (2026-12-01)

| Bereich | HTML-Share 0.28.1 | Scormit vorher | Scormit jetzt |
|---|---|---|---|
| Transport | JSON-RPC über Streamable HTTP, zustandslos, alte und moderne Ära (2026-07-28) | gleich (übernommen) | gleich |
| Auth | `sk_`-Token, OAuth 2.1 (DCR, PKCE, Refresh, Ressourcenbindung) | gleich | gleich; OAuth bietet zusätzlich `backups:write` |
| Zugang | Schalter `mcp_enabled` je Instanz/Gruppe, Recht „KI-Assistent verbinden“ | Schalter `mcp_enabled`; Tokens mit Admin-Scopes abgelehnt (F4) | unverändert |
| Grenzen | 60 Anfragen, 20 Änderungen je Minute und Token; `Origin`-Prüfung | gleich | gleich, alle neuen ändernden Werkzeuge zählen mit |
| Cache-Hinweise `ttlMs`/`cacheScope` | ja (`server/discover`, `tools/list`, `resources/*`, `skills/*`) | nein | ja |
| Skills (`skills/list`, `skills/get`, `resources/list`, `resources/read`) | 8 eingebaute, Schalter `mcp_skills_enabled` | nein | 5 eingebaute, ohne eigenen Schalter |
| `get_regeln` (Skills als Text, beide Ären) | ja | nein | ja |
| `Mcp-Name` bei `resources/read` geprüft | ja | – | ja |
| Inhalte lesen | `list_pages`, `get_html` | `list_courses`, `get_course`, `list_versions`, `list_block_types`, `list_h5p_types`, `validate_course` | dazu `get_block`, `get_version`, `list_members`, `media_limits` |
| Inhalte ändern | `publish_html`, `update_html`, `patch_html`, `rollback_page` | Kurs, Lektionen, Blöcke, Medien, Versionen, H5P (16 Werkzeuge) | dazu `duplicate_course`, `duplicate_block` |
| Aufräumen | `trash_page`, `rename_page`, `move_page`, `purge_old_versions`, Ordner | nur Lektionen und Blöcke löschen | dazu `delete_course` (Papierkorb) |
| Weitergeben | Seite ist nach dem Veröffentlichen erreichbar | `preview_url`, `export_scorm`, `get_export_status` | dazu `htmlshare_status`, `send_to_htmlshare` |
| Konto-Sicherung | nicht über MCP | nicht über MCP und nicht per Token | `backup_status`, `request_backup`, `set_backup_settings` |
| Admin-Funktionen | nie | nie (F4) | nie |

## Entscheidung

1. **Skills wie HTML-Share ADR 0011, nur eingebaut.** Katalog und Rendern in `services/mcp_skills.py`, Vorlagen unter `app/templates/skills/`. Kein Text von Konten: Er würde zur Anweisung für die KI jeder verbundenen Lehrkraft. Fünf Skills: `kurs-bauen`, `kurs-pruefen`, `h5p-aufgaben` (nur wenn H5P verfügbar ist), `kurs-veroeffentlichen`, `kurse-aufraeumen`. Der Text hängt von der Instanz ab (Name, Grenzen, H5P, HTML-Share, Sicherung, Papierkorb-Frist), nie von der Person.
2. **Protokoll nur in der modernen Ära:** `server/discover` meldet `resources` und die Erweiterung `io.modelcontextprotocol/skills` (Beta, SEP-2640); dazu `skills/list`, `skills/get`, `resources/list`, `resources/read` (nur `skill://<name>/SKILL.md`). Prüfsumme und Größe kommen aus den ausgelieferten Bytes; `ttlMs` 5 Minuten, `cacheScope: "private"`.
3. **`get_regeln`** liefert denselben Text als Werkzeug, in beiden Ären, ohne Scope (fester Text des Servers, aber nur mit gültigem Token).
4. **Kein eigener Schalter.** Anders als HTML-Share (`mcp_skills_enabled`) gilt alles Neue mit `mcp_enabled`. Jedes neue Werkzeug hat ein REST-Gegenstück mit demselben Scope; ein Token kann über MCP nicht mehr als über die API.
5. **Neue Werkzeuge**, jeweils mit dem Scope und der Rollenprüfung des REST-Gegenstücks: `duplicate_course`, `delete_course`, `duplicate_block` (`courses:write`); `list_members`, `get_block`, `get_version`, `media_limits` (`courses:read`); `htmlshare_status`, `send_to_htmlshare` (`courses:export`); `backup_status`, `request_backup`, `set_backup_settings` (`backups:write`). Liste und Grenzen: [../mcp-werkzeuge.md](../mcp-werkzeuge.md).
6. **„Kein Kurs-Löschen“ aus Stufe 7 wird aufgeweicht:** `delete_course` legt den Kurs in den Papierkorb, wie der Knopf im Editor (nur `owner`). Weil es in der Oberfläche kein Zurückholen gibt, verlangt das Werkzeug `confirmTitle` – genau den Titel des Kurses; passt er nicht, passiert nichts (`TITLE_MISMATCH`). Die REST-API braucht das nicht: Dort bestätigt die Oberfläche.
7. **Mitglieder nur auflisten.** Einladen, Rollen ändern und Entfernen bleiben im Browser: Ein eingeschleuster Text im Kurs soll niemanden einladen können.
8. **Konto-Sicherung per Token: Stand, anfordern, Automatik.** Neuer Scope `backups:write` (kein Admin-Scope). `GET /me/backups`, `POST /me/backups` und `PUT /me/backups/settings` nehmen die Browser-Sitzung wie bisher ohne Scope an und ein Token nur mit diesem Scope (`deps.session_or_scope`). Herunterladen, Löschen und Einspielen bleiben der Sitzung vorbehalten (`cookie_only`): Die ZIP enthält alle Kurse; sie soll nicht über einen KI-Anbieter laufen. Das ersetzt den Satz „MCP bekommt keine Sicherungs-Werkzeuge“ aus Stufe 9c.
9. **Migration 0006** trägt `backups:write` für jede Rolle nach, die in der Matrix schon vorkommt. Ohne sie bekäme auf bestehenden Instanzen nur der Superadmin den Scope (`sync_code_to_db`), obwohl die Sicherung in der Oberfläche allen offensteht.
10. **Inhalte der Lehrkraft** aus `get_block` und `get_version` kommen wie bei `get_course` zwischen Begrenzern mit Zufallsmarke zurück; `structuredContent` trägt nur Metadaten.

Weiter **nicht** über MCP: Mitglieder verwalten, Sicherung herunterladen, löschen oder einspielen, H5P-Pakete (`.h5p`) und Video/Audio hochladen (Binärdaten, Größe), HTML-Share-Verbindung trennen, alles mit Admin-Scopes.

**Nachtrag 2026-12-01 (Stufe 10.8: „Liste + Wiederherstellen überall“):** Der Papierkorb ist jetzt in REST, Editor und MCP sichtbar (`GET /courses/trash`, `list_trash`) und ein Kurs lässt sich bis zum Ablauf der Frist zurückholen (`POST /courses/{id}/restore`, `restore_course`, nur `owner`). Wiederherstellen ist ungefährlich und macht `delete_course` rückholbar; `confirmTitle` bleibt als Schutz vor Verwechslungen. Sofort endgültig löschen gibt es weiter nirgends. Dazu `list_exports` (Exporte je Kurs, „schon an HTML-Share gesendet“) und `expectedRevision` an den Lektions-Werkzeugen.

## Alternativen

| Alternative | Verworfen weil |
|---|---|
| Eigener Schalter `mcp_skills_enabled` wie HTML-Share | zweiter Schalter ohne Sicherheitsgewinn: Die REST-API kann mit demselben Token schon alles; ausgerollt wird ohnehin bewusst |
| Skills, die Admins in der App hinterlegen | neuer Angriffsweg (Entscheidung 1); in HTML-Share ebenfalls verschoben |
| `delete_course` ohne Bestätigung | kein Zurückholen in der Oberfläche; eine Kursseite mit eingeschleustem Text könnte den Assistenten zum Löschen verleiten |
| Sicherung über MCP herunterladen oder einspielen | Datenmenge (bis `backup_max_mb`), alle Kurse auf einmal beim KI-Anbieter, zweistufiger Import mit Datei-Upload passt nicht in JSON-RPC |
| `require_scope("backups:write")` auch für die Sitzung | wer den Scope in der Matrix entzieht, hätte damit ungewollt die Karte „Sicherung“ im Profil abgeschaltet; dafür gibt es `backups_enabled` |
| Mitglieder über MCP verwalten | Verwaltung, nicht Inhalt; Folgen einer Fehlbedienung (fremde Person liest mit) nicht rückholbar |

## Folgen

- Bestehende OAuth-Verbindungen haben `backups:write` nicht. Wer die Sicherungs-Werkzeuge will, trennt die Verbindung und verbindet neu oder legt ein Token mit dem Scope an.
- Ein Kurs mit eingeschleustem Text kann den Assistenten zum Kopieren, Senden oder Löschen verleiten. Der Schaden ist begrenzt: Kopien gehören der Lehrkraft, Senden braucht eine bestätigte HTML-Share-Verbindung und legt dort nur eine neue Version an, Löschen braucht den genauen Titel und die Rolle `owner`. Die Skills verlangen ausdrückliche Zustimmung.
- Die Skills-Erweiterung ist Beta. Ändert sich das Format, ziehen wir nach – in HTML-Share und hier (F2: kopiert, nicht geteilt). Solange claude.ai sie nicht zeigt, wirkt dort `get_regeln`.
- Ändert sich ein Werkzeug oder eine Regel, müssen die Skill-Vorlagen mit; ein Test prüft, dass Skills nur vorhandene Werkzeuge nennen.
- Herkunft der übernommenen Teile: [../herkunft.md](../herkunft.md).
