# Sicherheitslücken melden

Danke, dass du Scormit sicherer machen willst.

## Bitte kein öffentliches Issue

Melde eine Lücke **vertraulich** über GitHub: Reiter **Security** dieses
Repositorys → **Report a vulnerability**. Nur die Maintainer sehen die Meldung.
Ein öffentliches Issue, ein Pull Request oder ein Beitrag in Diskussionen
würde die Lücke allen zeigen, bevor es eine Korrektur gibt.

Hilfreich in der Meldung:

- betroffene Version (`/healthz` einer Instanz oder `git describe --tags`),
- was ein Angreifer tun kann und welche Rolle er dafür braucht (ohne Konto,
  Lehrkraft, Admin, Superadmin, Token mit welchen Rechten),
- Schritte zum Nachstellen, am besten auf einer eigenen Test-Instanz,
- wenn du magst: ein Vorschlag zur Korrektur.

Bitte teste nur auf Instanzen, die dir gehören oder für die du die Erlaubnis
hast. Keine Daten echter Schulen in die Meldung.

## Was dann passiert

Das Projekt wird in der Freizeit gepflegt, ohne feste Reaktionszeit. Ziel ist
eine erste Antwort innerhalb von zwei Wochen. Bestätigte Lücken werden in
einer neuen Version behoben und danach im `CHANGELOG.md` und als Security
Advisory auf GitHub veröffentlicht. Wer gemeldet hat, wird dort genannt, wenn
gewünscht.

## Unterstützte Versionen

Korrekturen gibt es nur für die **neueste Version**. Ältere Versionen
bekommen keine eigenen Korrekturen; wer betroffen ist, aktualisiert.

## Besonders im Blick

- Anmeldung, Sitzungen, Zwei-Faktor-Anmeldung, Anmeldung über IServ
- API-Tokens und ihre Rechte, der MCP-Endpunkt (`/api/v1/mcp`)
- Trennung zwischen Kursen verschiedener Konten (Besitz, Mitarbeit, Lesen)
- Uploads (Bilder, Video, Audio, H5P-Pakete) und die Vorschau
- exportierte Pakete: Was eine Lehrkraft eingibt, darf im Kurs kein Skript ausführen
- Abrufe des Servers nach außen (Mail, IServ, HTMLShare)

Teile von Anmeldung, Tokens und Einstellungen stammen aus HTMLShare
(`docs/herkunft.md`). Betrifft eine Lücke diesen Code, melde sie bitte in
beiden Projekten oder sag in der Meldung dazu, dass beide betroffen sind.

## Was nicht hierher gehört

- Fehler ohne Bezug zur Sicherheit: als normales Issue.
- Fragen zum Betrieb einer Instanz: an die Administration dieser Instanz. Das
  Projekt betreibt keine Instanzen für andere.
- Lücken in H5P-Inhaltstypen: beim jeweiligen Projekt (<https://h5p.org>).
