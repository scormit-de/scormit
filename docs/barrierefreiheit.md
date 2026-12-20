# Barrierefreiheit (Stufe 8): Prüfung und Screenreader-Test

## Automatisch

- **axe (WCAG 2.1 A/AA)** in den E2E-Tests: Player in der Vorschau (Text, Bild, Navigation geöffnet), Aufgaben (Auswahlfrage, Lückentext) – keine Befunde. Läuft lokal (`dev/e2e.sh`) und in der GitHub-CI (Job `e2e`).
- **Tastatur** (E2E): Sprunglink „Zum Inhalt springen“, Weiter/Zurück, Fokus springt beim Lektionswechsel auf die Lektionsüberschrift.
- **Kontrast**: „Kurs prüfen“ warnt bei einer Hauptfarbe unter 4,5 : 1; Knopftexte wählen Schwarz oder Weiß automatisch.
- **Alternativtext**: Pflicht für Bilder, außer ausdrücklich dekorativ (Schema + Editor + Prüfung).

## Von Hand: Screenreader

Mit je einem echten Gerät. Kurs „Abspieltest Aufgaben“ als Vorschau öffnen.

| # | Prüfung | VoiceOver (iPhone, Safari) | NVDA (Windows, Firefox oder Chrome) |
|---|---|---|---|
| 1 | Seite hat Sprache Deutsch, Titel wird vorgelesen | | |
| 2 | „Zum Inhalt springen“ ist das erste Element und funktioniert | | |
| 3 | Menü „Inhalt“: Lektionen werden als Liste mit Zustand vorgelesen („erledigt“, „gesperrt“, aktuelle) | | |
| 4 | Fortschrittsbalken wird mit Prozent vorgelesen | | |
| 5 | Lektionswechsel: neue Überschrift wird vorgelesen | | |
| 6 | Bild: Alternativtext wird vorgelesen; dekoratives Bild wird übergangen | | |
| 7 | Links in Texten: „öffnet in neuem Tab“ wird angesagt | | |
| 8 | Auswahlfrage: Frage als Gruppenname, Antworten als Optionsfelder bzw. Kontrollkästchen | | |
| 9 | Nach „Antwort prüfen“: Rückmeldung („Richtig!“ / „Leider nicht richtig“ und Punkte) wird ohne Fokuswechsel angesagt | | |
| 10 | Lückentext: jede Lücke als „Lücke n“ mit Tipp; Ergebnis je Lücke („richtig“/„falsch“) | | |
| 11 | „Weiter“ gesperrt: Hinweis, warum, wird vorgelesen | | |
| 12 | Kursende: „Geschafft! …“ wird angesagt | | |
| 13 | Editor auf dem Handy (VoiceOver): Block hinzufügen, Text schreiben, Bild mit Alternativtext, Sortieren über „⋯ → Nach oben“ | | — |
| 14 | Zuordnen: jede Auswahlliste wird als „Gehört zu …“ vorgelesen; Ergebnis je Zeile („richtig“/„falsch“) | | |
| 15 | Reihenfolge: Knöpfe „… nach oben/unten“; nach dem Verschieben wird die neue Stelle angesagt | | |
| 16 | Akkordeon: Abschnitte als aufklappbar mit Zustand („erweitert“/„reduziert“) | | |
| 17 | Video: Titel als Name des Players, Untertitel einschaltbar, Transkript aufklappbar; Formeln werden gelesen (MathML) bzw. der Sprechtext | | |

Eintragen: ✓ / ✗ mit kurzer Beschreibung. Befunde als Issue im Repo.

H5P-Inhalte bringen ihre eigene Barrierefreiheit mit (je nach Typ unterschiedlich gut); sie sind nicht Teil dieser Prüfung.
