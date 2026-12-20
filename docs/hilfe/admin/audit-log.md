---
titel: Audit-Log
rolle: admin
routen: ["/admin/audit"]
nur_superadmin: false
stand: 2026-11-20
---

Das **Audit-Log** hält fest, wer wann was getan hat: Anmeldungen, Einladungen, Rollenwechsel, geänderte Einstellungen, neue Tokens, Verbindungen zu HTML-Share und KI-Assistenten. Es hilft bei der Fehlersuche und wenn du nachvollziehen musst, ob etwas mit Absicht geschah.

![Seite „Audit-Log“ mit Filtern und Einträgen wie login.success, course.created und backup.created von erfundenen Konten](../bilder/admin/audit-log-1.png)

## Filtern und blättern

- **Action**: Art des Ereignisses, z. B. `login.success`, `login.failed`, `token.invite.issued` (Einladung), `user.role_changed`, `settings.changed`.
- **Actor (User-ID)**: wer es ausgelöst hat (die Nummer des Kontos).
- **Ziel-Typ**: worauf es sich bezieht, z. B. `user` oder `api_token`.
- **Filtern** bzw. **Filter zurücksetzen**. Je Seite stehen 100 Einträge, die neuesten oben; mit **Älter** und **Neuer** blätterst du.

Die Spalte **Payload** zeigt Einzelheiten, z. B. welche Einstellungen geändert wurden – nie die Werte selbst, also keine Passwörter oder Schlüssel. Bei fehlgeschlagenen Anmeldungen steht dort die eingegebene E-Mail-Adresse.

## Datenschutz

- Die IP-Adresse wird nicht gespeichert, sondern nur ein *Hash* davon (eine Prüfsumme, aus der sich die Adresse nicht zurückrechnen lässt). Die Spalte **IP-Hash** zeigt den Anfang; gleiche Werte bedeuten dieselbe Adresse.
- Die Browser-Kennung (User-Agent) steht im Klartext.
- Wie lange Einträge bleiben, stellt der Superadmin unter [Konfiguration](konfiguration.md) → **Audit-Log** ein. Standard ist „nie löschen“; eine Frist ist datenschutzfreundlicher. Siehe [Datenschutz](datenschutz.md).
