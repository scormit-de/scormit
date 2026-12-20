# ADR 0006 — HTML-Share als Abspielort: Partner-Verbindung durch die Admins

Datum: 2026-11-07 · Schnittstelle nachgezogen am 2026-11-07 (HTML-Share-ADR 0008)
Status: **angenommen** (2026-11-07: Scormit ist nur Autorentool, Verteilen und Abspielen über HTML-Share; beidseitige Zustimmung der Admins (F15); bis zur HTML-Share-Erweiterung nur Download (F14).) Die Schnittstelle steht im HTML-Share-Repo: Plan `docs/plans/2026-11-07-partner-apps.md` §7 und ADR 0008, Ebene 1 und 2 freigegeben am 2026-11-07.

## Kontext

- Der SCORM-Editor erzeugt Pakete, spielt sie aber nicht für Lernende ab. IServ spielt keine SCORM-Pakete ab.
- HTML-Share kann seit Plan `2026-11-05-scorm` SCORM-Pakete abspielen (scorm-again 3.5.0, Multi-SCO, Inhaltsverzeichnis), Lernstände mit anonymem Code fortsetzen und einsammeln (Modi aus / Weitermachen / Einsammeln, CSV-Export). Schalter `scorm_enabled`, Grenze `scorm_max_upload_mb` (50).
- HTML-Shares API nimmt Pakete schon an: `POST /api/v1/pages` mit `kind=scorm` (neue Seite) und `POST /api/v1/pages/{page_id}/upload` (neue Version). Scopes `pages:write` bzw. `pages:upload`. Für Partner-Apps werden diese Endpunkte **nicht** genutzt: `pages:write` deckt dort auch Löschen, Rollback und Metadaten ab, `pages:upload` jede eigene Seite. Partner bekommen eigene Endpunkte (siehe „Senden“).
- API-Tokens in HTML-Share legt **jede Person nur für sich selbst** an. Ein Admin kann heute kein Token im Namen einer Lehrkraft ausstellen.

Gewünscht ist: Die Lehrkraft drückt im Editor „An HTML-Share senden“, und das Paket landet in **ihrem** HTML-Share-Konto. Die Verbindung richten die Admins ein, nicht jede Lehrkraft für sich.

## Entscheidung

### Zwei Ebenen

1. **Instanz-Verbindung (einmal, durch beide Admins)**
   - In HTML-Share legt der Admin (nach dem dortigen Rollen-Umbau: der Superadmin) eine **Partner-App** an: Name, erlaubte Aktionen (`scorm:create`, `scorm:update`), Ablaufdatum (Pflicht, höchstens 365 Tage). HTML-Share zeigt einmalig einen Partner-Schlüssel (`sk_partner_…`, gespeichert als SHA-256 wie andere Tokens).
   - „Schlüssel erneuern“ in HTML-Share behält alle Zuordnungen und Seiten; der alte Schlüssel ist sofort ungültig. Ein **Widerruf** ist endgültig und trennt alle Zuordnungen.
   - Im SCORM-Editor trägt der **Superadmin** unter Einstellungen → HTML-Share die Adresse und den Schlüssel ein (AES-GCM-verschlüsselt in `app_settings`, wie das IServ-Secret).
   - Ein Knopf „Verbindung prüfen“ ruft `GET /api/v1/partner/whoami` bei HTML-Share. Antwort: Name, Schlüssel-Präfix, Ablauf, erlaubte Aktionen, `scorm_enabled`. Ist der Schalter dort aus, kommt 403 `PARTNER_APPS_DISABLED`.

2. **Kontenzuordnung (je Lehrkraft, durch die Admins)**
   - Der Scormit-Superadmin ordnet ein Konto einem HTML-Share-Konto zu und schickt den Vorschlag: `POST /api/v1/partner/links` mit `{email}` → 202 `{ref, status: "pending"}`. Die Antwort ist **immer** gleich, auch wenn es in HTML-Share kein Konto mit dieser Adresse gibt; ein wiederholter Vorschlag liefert dieselbe `ref`. Scormit speichert die `ref` je Konto (`htmlshare_link_ref`).
   - Der HTML-Share-Admin bestätigt oder lehnt ab; erst beim Bestätigen verknüpft HTML-Share die `ref` mit dem Konto. Status abfragen: `GET /api/v1/partner/links/{ref}` → `pending` / `confirmed` / `rejected` / `disconnected`. Erst bei `confirmed` gilt die Zuordnung. Damit kann keine Seite allein Uploads in fremde Konten schicken.
   - Trennt Scormit von sich aus (z. B. Konto gelöscht): `DELETE /api/v1/partner/links/{ref}`. Getrennt bleibt getrennt; neu verbinden heißt neuer Vorschlag mit neuer `ref`.
   - Die Lehrkraft sieht in beiden Apps, mit welchem Konto sie verbunden ist, und kann die Verbindung selbst trennen (in HTML-Share unter „Verbundene Apps“; dort sieht sie auch offene Vorschläge zu ihrer Adresse).

### Senden

- „An HTML-Share senden“ im Export-Dialog: neue Seite oder neue Version einer früher gesendeten Seite. Der Editor merkt sich je Kurs `htmlshare_page_id` (die Seiten-ID; Freigabe-Slugs können sich ändern).
- Alle personenbezogenen Anfragen mit `Authorization: Bearer sk_partner_…` und `X-Partner-User: <ref>`:
  - neue Seite: `POST /api/v1/partner/pages`, multipart `file`, `title` (1–200) → 201 `{page_id, version, title, kind, sco_count, size_bytes, manage_url}`
  - neue Version: `POST /api/v1/partner/pages/{page_id}/versions`, multipart `file`, `note` (optional, ≤ 200) → 201 `{page_id, version, sco_count, size_bytes}`
- HTML-Share prüft: Schlüssel gültig, Zuordnung `confirmed`, Konto aktiv, Aktion erlaubt und von der Rolle der Person gedeckt. Eine neue Version geht nur auf Seiten, die **dieser Partner** für diese Person angelegt hat, die SCORM-Seiten sind und nicht im Papierkorb liegen; sonst 404 `NOT_FOUND`. Hat die Lehrkraft die Seite gelöscht oder aus einem Backup neu eingespielt, legt Scormit nach dem 404 eine neue Seite an.
- Neue Seiten legt HTML-Share **nicht öffentlich** an (wie bei MCP). Freigabe-Link, Modus (Weitermachen/Einsammeln) und Passwort stellt die Lehrkraft in HTML-Share ein. `manage_url` führt zur Seite in HTML-Share; Scormit bietet damit „In HTML-Share öffnen“ an. Einen Freigabe-Link bekommt Scormit nicht.
- Audit auf beiden Seiten: `htmlshare.sent` hier; dort `page.created` bzw. `page.version.uploaded` mit Partner-ID und Zuordnung, dazu `partner.*`-Einträge für Anlegen, Erneuern, Widerrufen und jeden Schritt der Zuordnung. Mit Kurs-ID, Version und Seiten-ID, ohne Inhalt.
- Paketgröße und Quote: Der Editor prüft vor dem Senden gegen `GET /api/v1/partner/limits` (mit `X-Partner-User`): `scorm_enabled`, `scorm_max_upload_mb`, `max_upload_mb`, `quota_mb`, `used_mb`, `free_mb`, wirksame `actions`.
- Grenzen: 60 Anfragen je Minute und Partner, davon 10 ändernde (Senden, Vorschlagen, Trennen); darüber 429 `RATE_LIMITED` mit `Retry-After`.
- Fehlercodes, die Scormit verständlich anzeigen muss: `PARTNER_APPS_DISABLED`, `PARTNER_KEY_INVALID`, `PARTNER_KEY_EXPIRED`, `PARTNER_USER_MISSING`, `PARTNER_LINK_INVALID`, `PARTNER_LINK_PENDING`, `PARTNER_LINK_DISCONNECTED`, `PARTNER_ACTION_DENIED`, `SCOPE_DENIED`, `RATE_LIMITED`, `SCORM_DISABLED`, `SCORM_INVALID`, `SCORM_TOO_LARGE`, `FILE_TOO_LARGE`, `FILE_EMPTY`, `QUOTA_EXCEEDED`, `EMAIL_INVALID`, `NOT_FOUND`.

### Ohne Verbindung

Download des ZIP und manuelles Hochladen in HTML-Share funktioniert immer. Bis Stufe 6 ist das der einzige Weg.

## Was HTML-Share dafür braucht

Eigener Plan im HTML-Share-Repo nach dessen Arbeitsweise (6 Schritte, 3 Ebenen): `docs/plans/2026-11-07-partner-apps.md` und ADR 0008 dort, Ebene 1 und 2 freigegeben am 2026-11-07. Umgesetzt wird nach den laufenden Rollen- und Lösch-Änderungen in HTML-Share (Migration `0033`). Prompt, mit dem es begann: [../prompts/html-share-partner-apps.md](../prompts/html-share-partner-apps.md).

- Tabellen `partner_apps`, `partner_links`, Spalte `pages.partner_app_id`; Migration `0033`
- Admin-UI „Partner-Apps“ und Freigabe der Zuordnungen
- Eigener Router `/api/v1/partner/*`: `sk_partner_…` mit `X-Partner-User` wirkt nur dort als die zugeordnete Person, begrenzt auf ihre Rolle **und** die Aktionen der Partner-App; auf allen anderen Routen 401
- Endpunkte `whoami`, `limits`, `links` (vorschlagen, abfragen, trennen), `pages`, `pages/{page_id}/versions`
- Schalter `partner_apps_enabled` (Standard aus, wirkt nur zusammen mit `api_tokens_enabled`)
- Lehrkraft-Ansicht „Verbundene Apps“ um Partner-Verbindungen erweitern (dort gibt es schon die OAuth-Verbindungen)

## Alternativen

| Alternative | Verworfen weil |
|---|---|
| Jede Lehrkraft legt in HTML-Share ein `sk_`-Token an und trägt es im Editor ein | funktioniert ohne Änderung an HTML-Share, widerspricht aber „die Admins regeln es“; Tokens laufen ab und landen in Chats. Auch als Übergang verworfen (F14) |
| OAuth 2.1: Editor als Client von HTML-Share, Lehrkraft willigt einmal ein | sauberer Standard und in HTML-Share schon als Authorization Server vorhanden (MCP), aber die Tokens dort sind an `/api/v1/mcp` gebunden; Zustimmung durch jede Lehrkraft, nicht durch Admins |
| Gemeinsame Anmeldung (Authentik) und Token-Austausch | großer Umbau beider Apps, kein Gewinn für diesen einen Zweck |
| Ein Partner-Schlüssel, der in **alle** Konten schreiben darf | ein geleakter Schlüssel gäbe Schreibzugriff auf jede Lehrkraft; die beidseitige Zuordnung begrenzt das |
| Senden über die bestehenden `/api/v1/pages`-Endpunkte mit Partner-Köpfen (ursprünglicher Vorschlag) | dort wären auch Löschen, Rollback und Uploads auf HTML-Seiten erreichbar; HTML-Share hat eigene Partner-Endpunkte gewählt (ADR 0008 dort) |

## Folgen

- Stufe 6 hängt an einer Erweiterung von HTML-Share. Bis dahin: manueller Upload.
- Tests der Pakete laufen gegen HTML-Share (gleiche scorm-again-Version im Testlauf des Exporters).
- Bei mehreren Instanzen (Schul- und Gäste-Instanz) kann jede mit „ihrer“ HTML-Share-Instanz verbunden werden; eine Verbindung je Instanz reicht im ersten Schritt.
- Scormit speichert je Konto `htmlshare_link_ref` und je Kurs `htmlshare_page_id`.
