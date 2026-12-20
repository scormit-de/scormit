---
titel: Was ist neu?
stand: 2026-12-01
---

Hier steht, was sich in der Hilfe und in der App geändert hat. Das Neueste steht oben.

## 1. Dezember 2026

### Lehrkräfte

- **Papierkorb.** Gelöschte Kurse liegen 30 Tage im Papierkorb unter der Kursliste und lassen sich dort mit einem Tipp **wiederherstellen** – mit allen Versionen und Mitarbeitenden. Siehe [Kurse verwalten](lehrkraefte/kurse.md).
- **Frühere Exporte.** Das Fenster **Exportieren** zeigt die letzten Exporte des Kurses zum erneuten Herunterladen und ob er schon an HTML-Share gesendet wurde. Wer gerade eine Version gespeichert hat, bekommt beim Export keine zweite. Siehe [Export und HTML-Share](lehrkraefte/export.md).
- **Kurs prüfen** meldet leere Lektionen treffender und weist mit einem blauen i darauf hin, wenn ein Kurs bewertete Aufgaben, aber keine Bestehensgrenze hat ([Kurs prüfen und Vorschau](lehrkraefte/pruefen-und-vorschau.md)).

- **KI-Assistent kann mehr.** Ein verbundener Assistent kann jetzt Kurse kopieren und in den Papierkorb legen, einen fertigen Export an HTML-Share senden, einzelne Blöcke und ältere Versionen lesen und eine Sicherung anfordern. Vor dem Löschen und Senden fragt er dich. Siehe [API-Tokens und KI-Assistent](lehrkraefte/api-tokens-und-ki.md).
- **Anleitungen für den Assistenten.** Scormit gibt ihm eigene Regeln mit: wie ein Kurs aufgebaut wird, wie er prüft, veröffentlicht und aufräumt.
- **Neues Recht für Tokens:** „Konto-Sicherung: Stand lesen, anfordern, Automatik“. Herunterladen und Einspielen bleiben im Browser ([Sicherung](lehrkraefte/sicherung.md)).

### Administration

- **Neuer Scope `backups:write`** in den [Berechtigungen](admin/rollen-und-rechte.md), für alle Rollen vorbelegt. Die Karte „Sicherung“ im Profil hängt nicht daran; sie schaltest du weiter unter Konfiguration.
- Der MCP-Endpunkt braucht keinen neuen Schalter: Alles Neue gilt, sobald **MCP-Endpunkt für KI-Assistenten erlauben** an ist ([Konfiguration](admin/konfiguration.md)).

## 20. November 2026 (Nachtrag)

### Lehrkräfte

- **Kurs kopieren und löschen.** Im Editor unter **Kursmenü** (⋮) gibt es jetzt **Kurs kopieren** (für alle, die am Kurs mitarbeiten oder ihn ansehen dürfen) und **Kurs löschen** (nur für Besitzer:innen). Siehe [Kurse verwalten](lehrkraefte/kurse.md).

### Administration

- **Anmeldung mit E-Mail und Passwort für Lehrkräfte** lässt sich jetzt wirklich abschalten – aber erst, wenn die IServ-Anmeldung läuft. Admins und Superadmin behalten den Notzugang. Siehe [Konfiguration](admin/konfiguration.md).
- **IServ-Verknüpfung lösen** gibt es jetzt auch in der [Benutzerverwaltung](admin/benutzer.md).
- **Nutzungsbedingungen:** Die Vorlage nennt jetzt den Namen deiner Instanz statt „HTMLShare“, und **Vorlage einfügen** setzt sie wirklich ein ([Nutzungsbedingungen](admin/nutzungsbedingungen.md)). Einladungs-, Reset- und Test-Mails nennen ebenfalls den Namen der Instanz und die eingestellte Gültigkeit der Links.
- **Berechtigungen:** Gesperrt sind jetzt genau die Häkchen, die der Server schützt (Spalte superadmin, `settings:admin`, „admin only“ für Lehrkräfte).
- Kleinigkeiten: Im Audit-Log blättern **Älter** und **Neuer** jetzt in die richtige Richtung.

## 20. November 2026

### Lehrkräfte

- **Hilfe in der App.** Unter dem Fragezeichen oben rechts findest du jetzt „Alle Hilfethemen“: Anleitungen mit Bildern zu allen Funktionen, vom [Schnellstart](lehrkraefte/schnellstart.md) bis zu den [häufigen Fragen](lehrkraefte/haeufige-fragen.md). Auf dem Handy steckt das Fragezeichen im Menü (☰) unter „Hilfe“.
- **Hilfe zu dieser Seite.** Derselbe Menüpunkt bringt dich direkt zur passenden Anleitung, auch mitten im Editor.
- **Neu im Editor (Stufe 9):** [Video und Audio](lehrkraefte/video-und-audio.md) mit Untertiteln und Transkript, [Formeln](lehrkraefte/texte-bilder-formeln.md) als eigener Block und mitten im Text, die Blöcke Akkordeon, [Zuordnen und Reihenfolge](lehrkraefte/fragen-und-uebungen.md) und die [Sicherung deiner Kurse](lehrkraefte/sicherung.md) im Profil.

### Administration

- **Eigener Hilfebereich für die Administration.** [Installation](admin/installation.md), [Konfiguration](admin/konfiguration.md), [Rollen und Rechte](admin/rollen-und-rechte.md), [Backup und Update](admin/backup-und-update.md), [Datenschutz](admin/datenschutz.md) und [Fehlersuche](admin/fehlersuche.md) stehen jetzt in der App. Lehrkräfte sehen diesen Bereich nicht.
