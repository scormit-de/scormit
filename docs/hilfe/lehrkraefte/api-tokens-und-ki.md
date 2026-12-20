---
titel: API-Tokens und KI-Assistent
rolle: lehrkraefte
routen: ["/einstellungen", "/oauth/authorize"]
stand: 2026-12-01
---

Wenn der Admin es freigeschaltet hat, kann ein KI-Assistent wie Claude Kurse für dich anlegen und ändern: „Bau mir eine Lektion zu den Satzgliedern mit fünf Lückentexten.“ Alles, was der Assistent tut, siehst du danach im Editor und kannst es über [Versionen](versionen.md) zurückholen. Dasselbe gilt für eigene Werkzeuge und Skripte, die über die Schnittstelle (API) arbeiten.

## Was der Assistent kann

- **Kurse bauen und ändern:** Kurse, Lektionen und Blöcke anlegen, ändern, verschieben, kopieren und löschen; Bilder hochladen; H5P-Aufgaben anlegen.
- **Prüfen und zeigen:** Fehler und Hinweise wie bei **Kurs prüfen**, dazu ein Vorschau-Link für dich.
- **Versionen:** speichern, ansehen, wiederherstellen.
- **Exportieren und senden:** frühere Exporte eines Kurses ansehen, SCORM-Paket oder Offline-HTML erzeugen und – wenn dein Konto verbunden ist – [an HTML-Share senden](export.md). Herunterladen kannst nur du im Browser.
- **Aufräumen:** einen Kurs kopieren oder in den Papierkorb legen. Löschen geht nur bei Kursen, die du besitzt, und der Assistent muss dafür den genauen Titel nennen. Der Kurs liegt dann 30 Tage im [Papierkorb](kurse.md); der Assistent kann ihn in dieser Zeit auch selbst zurückholen.
- **Sicherung:** den Stand deiner [Sicherung](sicherung.md) lesen, eine neue anfordern und die Erinnerung einstellen. Herunterladen und Einspielen bleiben dir im Browser vorbehalten.
- **Mitglieder:** sehen, wer an einem Kurs mitarbeitet. Einladen und Rollen ändern kann er nicht.

Scormit gibt dem Assistenten eigene Anleitungen mit („Skills“): wie ein guter Kurs aufgebaut ist, wie er prüft, veröffentlicht und aufräumt. Dazu gehört, dass er dich vor dem Löschen und vor dem Senden fragt. Du kannst ihn auch bitten: „Lies zuerst die Regeln von Scormit.“

Oben im Menü steht dafür **API-Tokens** – fehlt der Eintrag, sind Tokens bei euch ausgeschaltet.

## Mit claude.ai verbinden (ohne Token)

1. In claude.ai unter „Connectors“ eine eigene Verbindung anlegen und als Adresse `https://<eure Scormit-Adresse>/api/v1/mcp` eintragen.
2. claude.ai leitet dich zu Scormit. Melde dich an, falls nötig.
3. Die Seite **App verbinden** zeigt, wer zugreifen will und was die App darf. Prüf, ob du die Verbindung gerade selbst gestartet hast, und tippe auf **Erlauben**.

Die App arbeitet nur an Kursen, in denen du Mitglied bist, und nur so weit, wie deine Rolle im Kurs es erlaubt. Verwaltungsrechte bekommt sie nie. Unter **API-Tokens** → **Verbundene Apps** siehst du alle Verbindungen und beendest sie mit **Trennen** sofort.

Hast du claude.ai schon früher verbunden und der Assistent meldet bei der Sicherung, ihm fehle ein Recht: Verbindung **Trennen** und neu anlegen. Ältere Verbindungen kennen das Recht für die Sicherung noch nicht.

## API-Token anlegen

Für Claude Code und eigene Skripte brauchst du einen Token – einen langen geheimen Schlüssel, mit dem ein Programm so arbeitet, als wärst du angemeldet.

![Seite „API-Tokens“ mit Formular für einen neuen Token (Bezeichnung, Gültigkeit, Scopes) und der Liste bestehender Tokens](../bilder/lehrkraefte/api-tokens-und-ki-1.png)

1. Unter **Neuen Token anlegen** eine **Bezeichnung** eintragen, z. B. „Claude Code Laptop“.
2. **Gültigkeit** wählen: **30 Tage**, **90 Tage**, **1 Jahr**, **Unbegrenzt** oder **Eigenes Datum** (Anzahl Tage). Kürzer ist sicherer.
3. **Scopes** ankreuzen, also was der Token darf:
   - **Kurse auflisten & lesen**
   - **Kurse, Lektionen, Blöcke anlegen und ändern**
   - **Kurse exportieren (SCORM, Offline-HTML)**
   - **Bilder und Medien hochladen**
   - **Konto-Sicherung: Stand lesen, anfordern, Automatik**
4. **Token erstellen**. Kopiere ihn **sofort** – er wird kein zweites Mal angezeigt.

Claude Code verbindest du dann mit:

```sh
claude mcp add --transport http scormit https://<eure Scormit-Adresse>/api/v1/mcp --header "Authorization: Bearer sk_…"
```

Der Befehl meldet bei Claude Code einen neuen Werkzeugkasten „scormit“ an, der mit deinem Token arbeitet. Den MCP-Zugang (die Schnittstelle für KI-Assistenten) muss der Admin eigens einschalten; für eigene Skripte reicht die normale REST-API, Beispiele stehen unter **Beispiel-Aufrufe**.

## Tokens im Blick behalten

Die Liste **Bestehende Tokens** zeigt für jeden Token, wann er zuletzt benutzt wurde und bis wann er gilt („läuft bald ab“, „abgelaufen“). Brauchst du einen Token nicht mehr oder ist er in falsche Hände geraten: **Widerrufen**. Er funktioniert dann sofort nicht mehr.

> **Datenschutz:** Was der KI-Assistent liest, geht an dessen Anbieter. Gib ihm keine personenbezogenen Daten von Schüler:innen – in Scormit gibt es ohnehin keine, aber achte auch darauf, was du in den Chat schreibst.
