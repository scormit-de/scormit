# Anbindung an HTMLShare

Scormit baut Kurse, spielt sie aber nicht für Klassen ab. Dafür gibt es
Lernplattformen oder [HTMLShare](https://github.com/htmlshare-de/htmlshare):
Dort landet das SCORM-Paket, dort gibt die Lehrkraft den Link an die Klasse,
und dort entstehen die Ergebnisse.

Die Anbindung ist freiwillig. Ohne sie lädt die Lehrkraft das exportierte ZIP
herunter und in HTMLShare (oder einer Lernplattform) wieder hoch. Mit ihr
erscheint nach dem Export der Knopf **An HTML-Share senden**, und das Paket
landet direkt im HTMLShare-Konto der Lehrkraft.

In der Oberfläche von Scormit heißt das Gegenstück „HTML-Share“; gemeint ist
dasselbe.

## Wie die Verbindung aufgebaut ist

Es gibt zwei Ebenen, und auf beiden müssen **beide Seiten zustimmen**:

1. **Instanz zu Instanz:** Der Superadmin von HTMLShare legt dort eine
   *Partner-App* an und bekommt einen Partner-Schlüssel (beginnt mit
   `sk_partner_`). Der Superadmin von Scormit trägt Adresse und Schlüssel ein.
2. **Konto zu Konto:** Ein Admin von Scormit schlägt für eine Lehrkraft die
   Verbindung vor. Ein Admin von HTMLShare bestätigt sie. Erst dann kann
   Scormit für diese Person senden.

So kann keine Seite allein Pakete in fremde Konten schieben. Scormit kann in
HTMLShare nur neue SCORM-Seiten anlegen und neue Versionen von Seiten
hochladen, die es selbst angelegt hat. Lesen, löschen oder freigeben kann es
dort nichts.

## Voraussetzungen

- Eine HTMLShare-Instanz, die Partner-Apps kennt, und dort ein Superadmin.
- Der Server von Scormit erreicht die Adresse der HTMLShare-Instanz über
  HTTPS. In die Gegenrichtung ist keine Verbindung nötig.
- In HTMLShare sind API-Tokens, Partner-Apps und SCORM-Pakete eingeschaltet
  (siehe nächster Abschnitt).
- Die Lehrkraft hat in beiden Systemen ein Konto. Vorgeschlagen wird die
  Verbindung über die E-Mail-Adresse ihres Scormit-Kontos; unter dieser
  Adresse muss es in HTMLShare ein Konto geben.

## Schritt 1: Partner-App in HTMLShare anlegen

Das macht der Superadmin der HTMLShare-Instanz. Die Schritte mit allen
Feldern stehen dort in der Hilfe für Admins, Seite „Partner-Apps“. Kurz:

1. Unter Admin → **System** API-Tokens und Partner-Apps erlauben, dazu
   SCORM-Pakete erlauben.
2. Unter Admin → **Partner-Apps** eine neue Partner-App anlegen, etwa mit dem
   Namen „Scormit“. Erlauben: neue SCORM-Seite anlegen und neue Version einer
   selbst angelegten Seite hochladen. Eine Laufzeit eintragen.
3. Den angezeigten Schlüssel kopieren. HTMLShare zeigt ihn nur dieses eine Mal.

Der Schlüssel läuft ab. Trag dir den Termin ein; vorher verlängert der
Superadmin von HTMLShare die Partner-App.

## Schritt 2: Adresse und Schlüssel in Scormit eintragen

Als Superadmin unter Admin → **Einstellungen**, Karte „HTML-Share“:

1. **Adresse** der HTMLShare-Instanz eintragen, mit `https://`, etwa
   `https://share.example.org`.
2. **Partner-Schlüssel** eintragen, **Speichern**.
3. **Verbindung prüfen**.

Erwartet: „Verbunden als …“ mit dem Namen der Partner-App, den ersten Zeichen
des Schlüssels und seiner Gültigkeit. Die Meldung sagt auch, ob SCORM in
HTMLShare eingeschaltet ist.

Der Schlüssel liegt verschlüsselt in der Datenbank (`ENCRYPTION_KEY`) und wird
nie wieder angezeigt.

## Schritt 3: Konten verbinden

Unter Admin → **HTML-Share-Konten**:

1. Das Konto der Lehrkraft suchen und **Vorschlagen** wählen. Scormit schickt
   die E-Mail-Adresse des Kontos an HTMLShare. Der Status wird
   **wartet auf Freigabe**.
2. In HTMLShare bestätigt ein Admin die Zuordnung (Admin → **Partner-Apps**,
   Karte „Zuordnungen“).
3. Zurück in Scormit zeigt **Status prüfen** dann **verbunden**.

Alle Zustände und das Trennen beschreibt die Hilfe
[`../hilfe/admin/html-share-konten.md`](../hilfe/admin/html-share-konten.md).

## Schritt 4: Prüfen

Als verbundene Lehrkraft einen Kurs exportieren (am besten **SCORM 2004**) und
**An HTML-Share senden** wählen.

Erwartet: „Neue Seite in HTML-Share angelegt (nicht öffentlich)“ und der Link
**In HTML-Share öffnen**. Die Seite ist dort noch nicht freigegeben; Link,
Modus und Passwort stellt die Lehrkraft in HTMLShare ein. Sendet sie denselben
Kurs später noch einmal, wird daraus eine neue Version derselben Seite. Der
Link für die Klasse bleibt gleich.

## Grenzen

- **Größe:** HTMLShare hat eine eigene Grenze für SCORM-Pakete und ein
  Speicherkontingent je Konto. Scormit fragt beides vor dem Senden ab und
  meldet, wenn das Paket nicht passt. Kurse mit Videos werden schnell groß;
  dann hebt der Admin von HTMLShare dort die Grenze an. Auch der Reverse Proxy
  vor HTMLShare muss so große Uploads durchlassen.
- **Häufigkeit:** HTMLShare begrenzt die Zahl der Anfragen je Partner-App. Bei
  zu vielen meldet Scormit „Zu viele Anfragen an HTML-Share“.
- **Offline-HTML** lässt sich nicht senden; HTMLShare nimmt über diesen Weg
  nur SCORM-Pakete an.

## Wenn es nicht klappt

| Meldung in Scormit | Ursache |
|---|---|
| „In HTML-Share sind Partner-Apps ausgeschaltet.“ | der Schalter in HTMLShare ist aus (Schritt 1) |
| „Der Partner-Schlüssel stimmt nicht.“ | vertippt, oder der Schlüssel wurde in HTMLShare erneuert oder widerrufen |
| „Der Partner-Schlüssel ist abgelaufen.“ | in HTMLShare verlängern oder erneuern, dann hier neu eintragen |
| „… wartet noch auf die Freigabe …“ | Schritt 3, Punkt 2 fehlt noch |
| „In HTML-Share sind SCORM-Pakete ausgeschaltet.“ | Schalter in HTMLShare |
| „Das Paket ist für HTML-Share zu groß.“ | Grenze in HTMLShare, siehe oben |
| „Dein Speicherplatz in HTML-Share reicht nicht.“ | Kontingent des Kontos in HTMLShare |
| **Verbindung prüfen** läuft in eine Zeitüberschreitung | der Server erreicht die Adresse nicht: Firewall, DNS, Tippfehler |

Prüfen, ob der Server HTMLShare erreicht:

```sh
docker compose exec app curl -fsS https://share.example.org/healthz
```

Erwartet: eine Antwort mit `"status":"ok"`.

## Datenschutz

An HTMLShare gehen nur zwei Dinge: beim Vorschlagen die E-Mail-Adresse des
Kontos, beim Senden das Kurspaket mit seinem Titel. Scormit erfährt von
HTMLShare weder den Freigabe-Link noch Ergebnisse von Lernenden. Beide Seiten
halten das Senden im Audit-Log fest. Betreiben verschiedene Stellen die beiden
Instanzen, gehört die Anbindung in die Datenschutzerklärung
([`06-datenschutz-hinweise.md`](06-datenschutz-hinweise.md)).
