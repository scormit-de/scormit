---
titel: Sicherung deiner Kurse
rolle: lehrkraefte
routen: ["/profil"]
stand: 2026-12-01
---

Unter **Profil** → **Sicherung** packst du alle Kurse, die du besitzt, in eine ZIP-Datei: mit allen Versionen, Bildern, Videos und H5P-Inhalten. Damit kannst du sie sicher aufbewahren oder auf eine andere Scormit-Instanz mitnehmen, z. B. von einer Fortbildungs-Instanz an die Instanz deiner Schule.

![Karte „Sicherung“ im Profil mit fertiger Sicherung, Knöpfen „Herunterladen“ und „Sicherung erstellen“, Auswahl „Regelmäßig“ und „Sicherung einspielen“](../bilder/lehrkraefte/sicherung-1.png)

## Sicherung erstellen

1. **Sicherung erstellen** antippen.
2. Kurz warten. Die Sicherung entsteht im Hintergrund („Sicherung wird erstellt …“); du kannst weiterarbeiten.
3. Ist sie fertig, steht dort „Sicherung vom …: … Kurse“. **Herunterladen** speichert die Datei `scormit-sicherung-<Datum>.zip`.

Die Datei bleibt einige Tage auf dem Server (meist 7, „Verfügbar bis …“). Es bleibt immer nur die neueste Sicherung liegen. **Löschen** entfernt sie sofort vom Server.

**Was ist drin, was nicht?**

- Drin: deine eigenen Kurse (Rolle **Besitzer:in**) mit Arbeitsstand, allen Versionen, Medien und H5P-Inhalten, dazu deine Darstellung.
- Nicht drin: Kurse, an denen du nur mitarbeitest, die Mitglieder deiner Kurse, Passwörter, API-Tokens und Verbindungen zu KI-Assistenten.

Hast du noch keinen eigenen Kurs, steht dort „Du besitzt noch keinen Kurs.“ Je Tag sind nur wenige Sicherungen erlaubt (meist 3).

Ein [KI-Assistent oder ein API-Token](api-tokens-und-ki.md) mit dem Recht **Konto-Sicherung** kann eine Sicherung anfordern und die Erinnerung einstellen, mehr nicht: Herunterladen, Löschen und Einspielen gehen nur hier im Profil.

## Regelmäßig sichern

Unter **Regelmäßig** wählst du:

- **Nein** – du denkst selbst daran.
- **Per Mail an die Sicherung erinnern** – Scormit schreibt dir im gewählten **Abstand** (**jede Woche**, **alle 2 Wochen**, **jeden Monat**) eine Mail.
- **Automatisch sichern und per Mail Bescheid geben** – Scormit erstellt die Sicherung selbst und schreibt dir, wenn sie fertig ist. Diese Wahl gibt es nur, wenn der Admin sie erlaubt.

In der Mail steht aus Sicherheitsgründen kein Download-Link. Melde dich an und lade die Datei im Profil herunter. Wann es das nächste Mal so weit ist, steht unter „Nächstes Mal ab …“.

## Sicherung einspielen

1. **ZIP-Datei wählen** und deine Sicherung auswählen.
2. Scormit prüft die Datei („Wird geprüft …“) und zeigt, welche Kurse angelegt werden, mit Zahl der Lektionen und Versionen.
3. **Jetzt einspielen** – oder **Abbrechen**.

Die Kurse entstehen als **neue** Kurse; bestehende werden nie überschrieben. Gibt es einen Titel schon, bekommt der neue Kurs den Zusatz „(importiert)“. Das funktioniert auch mit einer Sicherung von einer anderen Scormit-Instanz.

> **Bewahre die Datei sorgfältig auf.** Sie enthält deine Kurse vollständig. Schülerdaten sind nie darin – Scormit hat keine.
