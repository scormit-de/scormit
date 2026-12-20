---
titel: Export und HTML-Share
rolle: lehrkraefte
routen: []
stand: 2026-12-01
---

Scormit ist das Werkzeug zum Bauen. Damit die Klasse den Kurs bearbeiten kann, exportierst du ihn als Paket und bringst ihn nach **HTML-Share**. Dort gibst du den Link frei und siehst später die Ergebnisse.

## Exportieren

1. **Kursmenü** (⋮) → **Exportieren**.
2. **Format** wählen:
   - **SCORM 2004** – empfohlen für HTML-Share. Speichert auch den Zwischenstand von H5P-Aufgaben.
   - **SCORM 1.2** – für ältere Lernplattformen.
   - **Offline-HTML** – zum Öffnen per Doppelklick, ohne Lernplattform (siehe unten).
3. **Export starten**. Nach ein paar Sekunden steht dort „Version … ist fertig“.

![Fenster „Exportieren“ mit Formatwahl, fertigem Export, Knopf „ZIP herunterladen“ und „An HTML-Share senden“](../bilder/lehrkraefte/export-1.png)

Der Export speichert den jetzigen Stand als neue [Version](versionen.md) – außer du hast ihn gerade erst als Version gespeichert und seither nichts geändert; dann nimmt er diese. Hat der Kurs noch Fehler, bricht der Export mit „Der Kurs hat noch Fehler: …“ ab und öffnet „Kurs prüfen“ (siehe [Kurs prüfen und Vorschau](pruefen-und-vorschau.md)). Welche Formate es gibt, legt der Admin fest; ein ausgeschaltetes Format meldet „… ist auf dieser Instanz ausgeschaltet.“

## Weg 1: Direkt an HTML-Share senden

Ist dein Konto mit HTML-Share verbunden, erscheint nach dem Export der Knopf **An HTML-Share senden**.

1. **An HTML-Share senden** antippen.
2. Scormit meldet „Neue Seite in HTML-Share angelegt (nicht öffentlich)“ bzw. „Neue Version … in HTML-Share“ und zeigt den Link **In HTML-Share öffnen**.
3. In HTML-Share den Freigabe-Link anlegen, den Modus wählen („Weitermachen“ oder „Einsammeln“) und bei Bedarf ein Passwort setzen.

Sendest du denselben Kurs später noch einmal, wird daraus eine neue Version derselben Seite in HTML-Share. Link und QR-Code für die Klasse bleiben gleich.

Statt des Knopfs steht dort ein Hinweis, wenn die Verbindung fehlt („Bitte den Admin, dein Konto zu verbinden.“) oder noch auf die Freigabe in HTML-Share wartet. Den Stand siehst du auch im [Profil](profil.md).

## Weg 2: ZIP herunterladen

**ZIP herunterladen** speichert das Paket auf deinem Gerät. In HTML-Share lädst du es wie eine Seite hoch. Der Download bleibt **7 Tage** auf dem Server; danach startest du den Export einfach neu.

## Frühere Exporte

Unten im Fenster **Exportieren** stehen die letzten Exporte dieses Kurses mit Format, Version und Datum. Solange ein Export nicht abgelaufen ist, lädst du ihn dort über den Pfeil noch einmal herunter. Wurde der Kurs schon einmal an HTML-Share gesendet, steht das ebenfalls dort.

## Offline-HTML

Für Kurse ohne Lernplattform, z. B. auf einem Stick oder in einer Klasse ohne Internet:

1. Als **Offline-HTML** exportieren und das ZIP herunterladen.
2. ZIP entpacken und `index.html` per Doppelklick öffnen.

Ergebnisse werden dann nirgends gemeldet, und H5P-Inhalte laufen dort nicht. Videos spielen; Untertitel zeigen manche Browser beim Öffnen per Doppelklick nicht an, das Transkript geht immer.

> **Datenschutz:** Die Pakete laden nichts von fremden Servern nach – Schriften, Formeln und Player stecken im ZIP. Schülerdaten entstehen erst in HTML-Share bzw. der Lernplattform, nicht in Scormit.
