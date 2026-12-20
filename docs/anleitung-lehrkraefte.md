# Scormit – Anleitung für Lehrkräfte

Mit Scormit baust du Lernmodule für deine Klasse: Texte, Bilder, Fragen, Lückentexte und H5P-Aufgaben, aufgeteilt in Lektionen. Abspielen und Ergebnisse sehen geht in **HTML-Share**: Dort lädst du das fertige Paket hoch und gibst den Link an die Klasse. Scormit selbst kennt keine Schülerkonten und speichert keine Schülerdaten.

Alles funktioniert auch auf dem Handy.

## 1. Anmelden

Öffne die Adresse deiner Schule (z. B. `https://scormit.example.org`) und melde dich mit **IServ** an oder mit E-Mail und Passwort, wenn dir der Admin einen Zugang geschickt hat. Beim ersten Mal bestätigst du die Nutzungsbedingungen.

## 2. Einen Kurs anlegen

1. **Meine Kurse** → **Neuer Kurs** → Titel eingeben → **Anlegen**.
2. Ein Kurs besteht aus **Lektionen** (wie Kapitel). Die erste ist schon da. Weitere legst du unten mit **+ Lektion** an.
3. In jeder Lektion: **Block hinzufügen** und einen Typ wählen:
   - **Text**: Überschriften, Listen, Fett, Links (nur sichere `https://`-Links).
   - **Bild**: hochladen oder direkt fotografieren. Schreibe einen **Alternativtext** (was ist zu sehen?), damit auch blinde Kinder den Inhalt verstehen. Reine Verzierung markierst du als **dekorativ**.
   - **Auswahlfrage**: eine oder mehrere richtige Antworten oder Wahr/Falsch, mit Rückmeldung.
   - **Lückentext**: Lücken in eckige Klammern setzen, z. B. `Die Hauptstadt ist [Berlin].` Mehrere richtige Antworten: `[1/2 | 0,5]`. Zum Auswählen statt Tippen falsche Möglichkeiten mit `~`: `[Köln ~ München ~ Leipzig]`.
   - **H5P-Inhalt**: interaktive Aufgaben wie Drag and Drop. Im H5P-Fenster den Typ wählen, ausfüllen, **Speichern**.
   - **Video oder Audio**: Datei vom Handy oder Rechner wählen (MP4, MOV, WebM, MP3, M4A, OGG). Danach fragt Scormit:
     - **Original behalten**: sofort fertig, beste Qualität. Große Handyvideos machen das Paket aber groß, und es lädt bei der Klasse langsam.
     - **Umwandeln**: Der Server rechnet die Datei in ein paar Minuten kleiner (meist 3- bis 10-mal) und so, dass sie auf allen Geräten läuft. Du kannst sofort weiterarbeiten; danach nutzt der Kurs automatisch die kleinere Datei. Manche Formate (z. B. HEVC vom iPhone) gehen nur mit „Umwandeln“.
     Gib einen **Titel** an und, wenn möglich, **Untertitel** (WebVTT-Datei, `.vtt`) oder ein **Transkript**. „Kurs prüfen“ erinnert dich daran. Als erledigt zählt ein Video, wenn es fast ganz angesehen oder das Transkript geöffnet wurde.
   - **Akkordeon**: aufklappbare Abschnitte mit Überschrift und Text (Leerzeile = neuer Absatz). Erledigt, wenn alle Abschnitte einmal geöffnet wurden. Schalter „Mehrere Abschnitte gleichzeitig offen“.
   - **Zuordnen**: Paare aus links (Text oder Bild) und rechts (Text). Falsche rechte Einträge machen es schwerer. Die Klasse wählt zu jedem linken Eintrag den passenden rechten aus einer Liste.
   - **Reihenfolge**: Einträge in der **richtigen** Reihenfolge eintragen; im Kurs werden sie gemischt, und die Klasse sortiert sie mit Pfeilen oder durch Ziehen.
     Bei beiden gibt es Punkte anteilig (oder nur, wenn alles stimmt) und dieselben Einstellungen wie bei Fragen: Versuche, Lösung zeigen, Rückmeldung.
   - **Formel**: LaTeX eintippen, z. B. `\frac{1}{2}` für ½; die Vorschau zeigt sofort das Ergebnis oder den Fehler. Ein **Sprechtext** („ein halb“) hilft Screenreadern.
   - **Formeln mitten im Text**, in Fragen, Antworten und Lückentexten: zwischen Dollarzeichen, z. B. `Die Fläche ist $A = a^2$.` Im Textblock geht das auch über den Knopf **Formel einfügen** (Taschenrechner-Symbol). Ein echtes Dollarzeichen schreibst du als `\$`; „5 $“ oder „$10“ bleiben ohnehin normaler Text. Eckige Klammern in Formeln im Lückentext: `\[` und `\]`.
4. **Speichern musst du nicht**: Jede Änderung wird automatisch gesichert („Gespeichert“ unten im Fenster).

Reihenfolge ändern: am **Griff** (⋮⋮) ziehen, auf dem Handy kurz gedrückt halten und ziehen. Oder über **⋯ → Nach oben/unten**.

## 3. Prüfen und ansehen

- **Kurs prüfen** (Klemmbrett-Symbol): zeigt fehlende Alternativtexte, leere Lektionen, zu wenig Kontrast und anderes. Tippe auf eine Meldung, um direkt zum Block zu springen.
- **Vorschau** (Play-Symbol): öffnet den Kurs so, wie die Klasse ihn sieht. Unten steht, was an die Lernplattform gemeldet würde (Status, Punkte). Der Link gilt 2 Stunden.

## 4. Einstellungen des Kurses

Über **⋯ (Kursmenü)**:

- **Kurstitel** ändern.
- **Kurseinstellungen**: Lektionen frei oder nacheinander, wann der Kurs abgeschlossen ist, Bestehensgrenze, Hauptfarbe und Schrift (z. B. die gut lesbare „Atkinson Hyperlegible“ oder „Andika“ für Leseanfänger).
- **Versionen**: einen Stand bewusst speichern („vor dem Umbau“) und später **wiederherstellen**. Beim Wiederherstellen wird der jetzige Stand vorher gesichert, es geht also nichts verloren.
- **Mitarbeit**: Kolleg:innen per E-Mail dazuholen. Rollen: **Besitzer:in** (alles), **Mitautor:in** (Inhalte ändern), **Ansehen** (nur lesen).
- **Lektion ⋯**: Titel ändern, „nächste Lektion erst freigeben, wenn Pflichtblöcke erledigt sind“. Pflichtblöcke markierst du im Block-Menü.

## 5. In HTML-Share bringen

1. **⋯ → Exportieren** → **SCORM 2004** (empfohlen) → **Export starten**. Der Export speichert den Stand als neue Version.
2. Zwei Wege:
   - **An HTML-Share senden** (wenn dein Konto verbunden ist, siehe Profil): Die Seite erscheint in HTML-Share, **nicht öffentlich**. Freigabe-Link, Modus („Weitermachen“ oder „Einsammeln“) und Passwort stellst du dort ein. Erneutes Senden legt eine neue Version derselben Seite an.
   - **ZIP herunterladen** und in HTML-Share selbst hochladen. Der Download bleibt 7 Tage verfügbar.
3. **Offline-HTML** ist für Kurse ohne Lernplattform: ZIP entpacken, `index.html` per Doppelklick öffnen. Ergebnisse werden dann nirgends gemeldet, und H5P-Inhalte laufen dort nicht. Videos spielen, Untertitel zeigen manche Browser über einen Doppelklick nicht an (das Transkript geht immer).

## 6. Punkte und Bestehen

Unter **Kursmenü → Kurseinstellungen** legst du fest, wann ein Kurs abgeschlossen ist; voreingestellt: wenn alle Blöcke erledigt sind. Fragen und Lückentexte bringen Punkte; für **Bestanden** braucht es eine Bestehensgrenze. Erledigt ist eine Frage, sobald sie beantwortet ist, nicht erst, wenn sie richtig ist. Wie oft man es versuchen darf, stellst du je Frage ein.

## 7. Sicherung deiner Kurse

Unter **Profil → Sicherung**:

- **Sicherung erstellen**: Scormit packt deine eigenen Kurse mit allen Versionen, Bildern, Videos und H5P-Inhalten in eine ZIP-Datei. Nach kurzer Zeit erscheint **Herunterladen**; die Datei bleibt 7 Tage auf dem Server. Kurse, an denen du nur mitarbeitest, sind nicht dabei.
- **Regelmäßig**: Scormit erinnert dich per Mail an die Sicherung oder erstellt sie automatisch (jede Woche, alle 2 Wochen oder jeden Monat) und schreibt dir, wenn sie fertig ist. In der Mail steht aus Sicherheitsgründen kein Download-Link.
- **Sicherung einspielen**: ZIP-Datei wählen. Scormit prüft sie und zeigt, welche Kurse angelegt werden. Erst mit **Jetzt einspielen** entstehen sie, als neue Kurse; bestehende werden nie überschrieben. Das geht auch auf einer anderen Scormit-Instanz, z. B. von `gast.scormit.example.org` nach `scormit.example.org`.

## 8. KI-Assistent (optional)

Wenn der Admin es freigeschaltet hat, kann ein KI-Assistent wie Claude Kurse für dich anlegen und ändern: Einstellungen → **API-Tokens** → Token nur mit Kursrechten, oder in claude.ai „Scormit verbinden“. Alles, was der Assistent tut, siehst du im Editor und kannst es über **Versionen** zurückholen.

## Hilfe

- Etwas ist weg? **Versionen** öffnen und einen früheren Stand wiederherstellen.
- Jemand anderes hat denselben Block gleichzeitig geändert? Scormit fragt, welche Fassung gelten soll.
- Fragen zur Instanz (Konten, IServ, HTML-Share-Verbindung): an den Admin deiner Schule.
