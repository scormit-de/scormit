---
titel: Datenschutz
rolle: admin
routen: []
nur_superadmin: false
stand: 2026-11-20
---

Scormit ist ein Autorenwerkzeug für Lehrkräfte. Es hat **keine Schülerkonten und speichert keine Daten von Schüler:innen**. Ergebnisse entstehen erst in HTML-Share bzw. der Lernplattform, in der die Kurse laufen; dort gelten deren Regeln.

Diese Seite hilft dir beim Verzeichnis der Verarbeitungstätigkeiten und bei Fragen der oder des Datenschutzbeauftragten. Sie ersetzt keine rechtliche Prüfung.

## Welche personenbezogenen Daten Scormit speichert

| Was | Wozu | Wo |
|---|---|---|
| Vor- und Nachname, E-Mail, Rolle | Konto, Anmeldung, Einladungen | Datenbank |
| Passwort | Anmeldung – nur als Argon2-*Hash* (nicht zurückrechenbar) | Datenbank |
| IServ-Kennung, Zeitpunkt der Verknüpfung und der letzten IServ-Anmeldung | Anmeldung über IServ | Datenbank |
| Zwei-Faktor-Geheimnis | Admin-Bereich schützen – verschlüsselt; Wiederherstellungscodes nur als Hash | Datenbank |
| Sitzungen: Browser-Kennung, IP nur als Hash | angemeldet bleiben | Datenbank |
| Zustimmung zu den Nutzungsbedingungen (Zeit, Version) | Nachweis | Datenbank |
| Kurse, Versionen, Mitgliedschaften; wer etwas angelegt oder hochgeladen hat | die eigentliche Arbeit | Datenbank, Git-Spiegel |
| Hochgeladene Bilder, Videos, Audios, H5P-Inhalte | Kursinhalte | Datenordner bzw. H5P-Dienst |
| API-Tokens und Verbindungen zu KI-Assistenten (Name, Nutzung) | Werkzeuge – Tokens nur als Hash | Datenbank |
| Audit-Log: wer, was, wann, IP als Hash, Browser-Kennung, bei Fehlanmeldungen die eingegebene E-Mail | Nachvollziehbarkeit, Sicherheit | Datenbank |
| Konto-Sicherungen der Lehrkräfte | auf Wunsch der Lehrkraft | Datenordner, 1 bis 60 Tage (Standard 7) |
| Server-Sicherungen | Wiederherstellung | Sicherungsordner, `BACKUP_KEEP_DAYS` Tage (Standard 14) |

**Beim Hochladen von Bildern** entfernt Scormit versteckte Metadaten (EXIF, z. B. Aufnahmeort und Kameramodell).

**Verschlüsselt** gespeichert werden außerdem Mail-Passwort, IServ-Client-Secret, Git-Token und HTML-Share-Partnerschlüssel. Der Schlüssel dafür steht in der `.env` (`ENCRYPTION_KEY`).

## Wohin Daten fließen

- **HTML-Share**: nur auf Wunsch. Beim Vorschlagen einer Verbindung die E-Mail-Adresse des Kontos, beim Senden das Kurspaket.
- **IServ**: bei der Anmeldung; Scormit erhält Name, E-Mail und Rollen bzw. Gruppen.
- **Mailserver**: Einladungen, Passwort-Links, Sicherungs-Erinnerungen.
- **KI-Anbieter**: nur, wenn eine Lehrkraft selbst einen KI-Assistenten verbindet und MCP eingeschaltet ist. Dann gehen die Kursinhalte, an denen der Assistent arbeitet, an dessen Anbieter.
- **H5P-Hub** (`api.h5p.org`): nur der H5P-Dienst beim Installieren von Inhaltstypen, ohne Personendaten.
- **Git-Remote**, falls eingerichtet: alle Kursversionen.

Die exportierten Kurspakete laden nichts von fremden Servern nach (keine Schriften, keine Bibliotheken, kein Tracking).

## Löschfristen

Der Aufräumlauf jede Nacht um 3:15 Uhr löscht:

| Was | Wann |
|---|---|
| gelöschte Konten und Kurse | endgültig 30 Tage nach dem Löschen |
| abgelaufene Sitzungen, benutzte oder abgelaufene Einladungs- und Reset-Links | beim nächsten Lauf |
| Audit-Log-Einträge | nach der Frist unter Konfiguration → **Audit-Log** (Standard: nie) |
| nicht mehr verwendete Bilder und Medien | frühestens 7 Tage nach dem Hochladen |
| Exporte | nach 7 Tagen |
| Vorschau-Links | nach 2 Stunden |
| Konto-Sicherungen | nach der Aufbewahrungsfrist (Standard 7 Tage) |
| beendete Verbindungen zu KI-Assistenten | nach 30 Tagen |

> **Empfehlung:** Setz für das Audit-Log eine Frist (z. B. 180 Tage), trag Impressum und Datenschutzerklärung unter [Konfiguration](konfiguration.md) ein und denk daran, dass Server-Sicherungen und der Git-Spiegel gelöschte Daten noch eine Weile enthalten.

## Auskunft und Löschung

- **Auskunft**: Name, E-Mail, Rolle und Status stehen in der [Benutzerverwaltung](benutzer.md), Ereignisse im [Audit-Log](audit-log.md) (Filter „Actor“). Ihre Kurse sichert eine Lehrkraft im Profil selbst als ZIP.
- **Löschung**: in der Benutzerverwaltung **Löschen**; nach 30 Tagen ist das Konto endgültig entfernt. Eine Verbindung zu HTML-Share wird dabei mitgetrennt.
