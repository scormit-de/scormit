---
titel: Nutzungsbedingungen
rolle: admin
routen: ["/admin/nutzungsbedingungen"]
nur_superadmin: true
stand: 2026-11-20
---

Alle Konten bestätigen beim ersten Anmelden die **Nutzungsbedingungen**. Text und Regeln dafür legst du unter Admin → **Nutzungsbedingungen** fest.

![Seite „Nutzungsbedingungen“ mit Version, Intervall, Textfeld und Häkchen für eine Trivial-Korrektur](../bilder/admin/nutzungsbedingungen-1.png)

> **Vorlage – keine Rechtsberatung.** Lass den Text mindestens von der Schulleitung oder der oder dem Datenschutzbeauftragten gegenlesen, bevor du ihn verwendest.

## Text ändern

1. **Text der Nutzungsbedingungen** bearbeiten.
2. **Speichern**.

Die **Version** berechnet Scormit selbst aus dem Text. Ändert sich der Text, müssen alle beim nächsten Seitenaufruf neu zustimmen. Für eine reine Tippfehler-Korrektur setzt du vorher das Häkchen **Trivial-Korrektur (kein Re-Trigger für User)** – dann bleibt die Zustimmung bestehen.

**Vorlage einfügen** ersetzt den Text im Feld durch die mitgelieferte Vorlage mit dem Namen deiner Instanz. Gespeichert wird erst mit **Speichern**.

> **Ältere Instanzen:** Bis November 2026 nannte die Vorlage noch „HTMLShare“. Steht das bei dir im Text, ersetze es durch den Namen deiner Instanz oder füge die Vorlage neu ein.

## Regelmäßig neu bestätigen

**Re-Acceptance-Intervall (Tage, 0 = nur bei Versionswechsel)**: Nach so vielen Tagen fragt Scormit erneut nach, auch ohne Textänderung (Standard 90).

## Was Nutzer:innen sehen

Ein Fenster „Nutzungsbedingungen — Zustimmung erforderlich“ mit dem Text und zwei Häkchen:

- „Ich habe die Nutzungsbedingungen gelesen und verstanden.“
- „Ich verpflichte mich, keine rechtswidrigen oder schul-fremden Inhalte zu veröffentlichen, und übernehme die volle Verantwortung für die von mir bereitgestellten Inhalte.“

**Zustimmen und fortfahren** – oder **Ablehnen und abmelden**. Wer ablehnt, wird abgemeldet und kann Scormit nicht nutzen. Zustimmungen und Ablehnungen stehen im [Audit-Log](audit-log.md) (`terms.accepted`, `terms.rejected`).
