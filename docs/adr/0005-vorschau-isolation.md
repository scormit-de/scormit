# ADR 0005 — Vorschau und Player im undurchsichtigen Origin (CSP `sandbox`)

Datum: 2026-11-07
Status: **angenommen** (2026-11-07)

## Kontext

Die Vorschau zeigt den Kurs im echten Player, innerhalb der App. Im Player läuft fremder Code:

- H5P-Bibliotheken (vom Admin installiert, aber großer und nicht von uns geprüfter JavaScript-Bestand),
- später `embed`-Blöcke (iFrames).

HTML-Share trennt dafür zwei Subdomains (`share.X` mit Cookies, `pages.X` ohne). Das kostet einen zweiten Host, einen zweiten NPM-Eintrag und Host-Dispatch-Logik. Der SCORM-Editor hat nur einen Host (Entscheidung „ein Port, kein eigener Proxy“).

## Entscheidung

- Die Vorschau läuft unter `/preview/{token}/…`. `token` ist ein signiertes, 2 Stunden gültiges Token für genau eine Kursrevision.
- Diese Antworten tragen den Header `Content-Security-Policy: sandbox allow-scripts allow-popups allow-forms` (plus Skript- und Verbindungsregeln). Der Browser behandelt das Dokument damit als **undurchsichtigen Origin**: kein Zugriff auf Cookies, `localStorage` oder die API der App, auch wenn es denselben Host hat.
- Der Player bekommt Kurs und Medien über Pfade unter demselben Token, nicht über die API.
- Weil das Dokument einen undurchsichtigen Origin hat, sind seine `fetch()`-Aufrufe und Modul-Skripte (`<script type="module">` aus dem Vite-Build) **Cross-Origin**. Alle Antworten unter `/preview/{token}/` tragen deshalb `Access-Control-Allow-Origin: *` – ohne Cookies, die Berechtigung steckt im Token. Andere Pfade der App tragen diesen Kopf nie.
- Die SCORM-Testlaufzeit (`scorm-again` im Testmodus) zeigt im Player-Rahmen, was an HTML-Share gemeldet würde, und schickt es per `postMessage` an den Editor.
- Der H5P-**Editor** läuft dagegen im App-Origin (er braucht die Sitzung). Deshalb dürfen nur Admins Bibliotheken installieren (ADR 0002).

## Alternativen

| Alternative | Verworfen weil |
|---|---|
| Zweite Subdomain wie HTML-Share | zweiter Host und NPM-Eintrag; die Trennung schafft `sandbox` ohne Infrastruktur |
| `<iframe sandbox>` ohne CSP-Header | schützt nur, solange die Seite im iFrame geöffnet wird; direkt aufgerufen hätte sie den App-Origin |
| Keine Trennung | jede H5P-Bibliothek könnte im Namen der eingeloggten Person die API aufrufen |

## Folgen

- Im Spike prüfen, dass `h5p-standalone` in einem undurchsichtigen Origin läuft (manche Bibliotheken greifen auf `localStorage` zu und brauchen `try/catch`).
- Exportierte Pakete laufen in HTML-Share auf dem cookie-freien Host `pages.X`; dort gilt dessen Schutz. Unsere CSP wirkt nur in der Vorschau und im Offline-HTML (als `<meta>`).
