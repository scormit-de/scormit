---
titel: Texte, Bilder und Formeln
rolle: lehrkraefte
routen: []
stand: 2026-11-20
---

Diese Blöcke erklären und zeigen: **Text**, **Bild**, **Formel** und **Akkordeon**. Sie gelten als erledigt, sobald die Klasse sie gesehen hat (beim Akkordeon: alle Abschnitte einmal geöffnet).

## Text

Der Textblock ist ein kleiner Textverarbeiter. Die Leiste oben hat Knöpfe für **Fett**, **Kursiv**, **Unterstrichen**, **Überschrift 2** bis **4**, **Aufzählung**, **Nummerierte Liste**, **Zitat**, **Code**, **Tiefgestellt** und **Hochgestellt**, dazu **Rückgängig** und **Wiederholen**.

![Textblock mit Formatleiste und einem Beispieltext mit Überschrift und Formel](../bilder/lehrkraefte/texte-bilder-formeln-1.png)

- **Links:** Wort markieren, **Link einfügen**, Adresse eintragen, **Setzen**. Erlaubt sind nur Adressen mit `https://` oder `mailto:` – unsichere `http://`-Links lehnt Scormit ab. Im Kurs öffnen Links in einem neuen Tab.
- Überschriften nutzen: Sie gliedern den Text auch für Screenreader. Nimm sie in der richtigen Reihenfolge (erst 2, dann 3).

## Bild

1. **Block hinzufügen** → **Bild**.
2. **Bild wählen oder fotografieren** – auf dem Handy kannst du direkt die Kamera nehmen. Erlaubt sind PNG, JPEG, WebP, GIF und SVG.
3. **Alternativtext** schreiben: Was ist auf dem Bild zu sehen, und was davon ist für die Aufgabe wichtig? Diesen Text lesen Screenreader blinden Schüler:innen vor.
4. Optional: **Bildunterschrift**, **Bildnachweis / Lizenz** (z. B. „Foto: M. Muster, CC BY 4.0“) und **Breite im Kurs** (**Volle Breite**, **Breit**, **Mittel**).
5. **Bild einfügen**.

![Fenster „Bild hinzufügen“ mit Vorschau des Bildes, Schalter „Dekorativ“ und dem noch leeren, rot markierten Pflichtfeld Alternativtext](../bilder/lehrkraefte/texte-bilder-formeln-2.png)

Solange der Alternativtext fehlt, ist das Feld rot markiert und **Bild einfügen** gesperrt.

Ist ein Bild reine Verzierung (z. B. ein Trennornament), schalte **Dekorativ** ein; dann braucht es keinen Alternativtext, und Screenreader überspringen es.

> **Datenschutz:** Scormit entfernt beim Hochladen versteckte Fotodaten wie Aufnahmeort und Kameramodell. Zeig trotzdem keine erkennbaren Schüler:innen ohne Einwilligung.

## Formel

Für Mathe, Physik und Chemie gibt es den Block **Formel**. Du schreibst die Formel in LaTeX, der Schreibweise, die auch Mathe-Programme nutzen:

- Bruch: `\frac{1}{2}` – Wurzel: `\sqrt{2}` – Hoch/Tief: `x^2`, `a_1` – mal: `\cdot`
- Die Knöpfe **Bruch**, **Wurzel**, **Hoch**, **Tief**, **mal**, **ungefähr**, **Summe** und **Pi** fügen die Bausteine für dich ein.

Die Vorschau darunter zeigt sofort das Ergebnis – oder einen „Formel-Fehler“ mit Hinweis, was nicht stimmt. Der **Sprechtext für Screenreader** (z. B. „a Quadrat plus b Quadrat gleich c Quadrat“) ist freiwillig; ohne ihn liest der Screenreader die Formel selbst.

![Formelblock mit LaTeX-Eingabe, Bausteinknöpfen und Vorschau des Satzes des Pythagoras](../bilder/lehrkraefte/texte-bilder-formeln-3.png)

### Formeln mitten im Text

In Texten, Fragen, Antworten, Lückentexten, Akkordeons und Transkripten setzt du eine Formel zwischen Dollarzeichen: `Die Fläche ist $A = a^2$.` Im Textblock geht das auch über den Knopf **Formel einfügen** (Taschenrechner-Symbol).

- Ein echtes Dollarzeichen schreibst du als `\$`. „5 $“ oder „$10“ bleiben ohnehin normaler Text.
- Im Lückentext stehen eckige Klammern in Formeln als `\[` und `\]`, damit sie nicht als Lücke zählen.

## Akkordeon

Ein Akkordeon hat aufklappbare Abschnitte mit **Überschrift** und **Text** – gut für Zusatzinfos, Lösungshinweise oder ein Glossar.

- **Abschnitt hinzufügen** (bis zu 20), Reihenfolge mit den Pfeilen ändern.
- Leerzeile im Text = neuer Absatz; Formeln mit `$…$` gehen auch hier.
- **Mehrere Abschnitte gleichzeitig offen** erlaubt, mehrere aufzuklappen; sonst schließt sich der vorige.
