---
titel: Konfiguration
rolle: admin
routen: ["/admin/settings"]
nur_superadmin: true
stand: 2026-12-01
---

Alle Einstellungen der Instanz stehen auf einer Seite: Admin → **Einstellungen** („System-Einstellungen“). Nur Superadmins sehen sie. Oben stehen Kennzahlen (Benutzer, Kurse, Kursversionen), darunter folgen Karten. **Jede Karte hat ihren eigenen Knopf zum Speichern**; nach dem Speichern erscheint „Gespeichert.“ Geheimnisse wie Passwörter und Schlüssel werden verschlüsselt gespeichert und nie wieder angezeigt – ein leeres Feld heißt dort „unverändert“.

Jede Änderung landet im [Audit-Log](audit-log.md) (welche Einstellung, nie der Wert).

![Seite „System-Einstellungen“ mit Kennzahlen und den Karten App-Icon und Branding & Adresse](../bilder/admin/konfiguration-1.png)

## App-Icon

Quadratisches PNG hochladen (am besten 512×512 Pixel, höchstens 5 MB) und **Icon hochladen**. Scormit erzeugt daraus alle Größen für Browser-Tab, Startbildschirm und Navigation. Ein Neuladen im Browser zeigt das neue Icon. **Auf Standard zurücksetzen** entfernt es wieder.

## Branding & Adresse

- **Adresse der App**: die Adresse, unter der Scormit erreichbar ist, ohne `https://`. Sie steht in Einladungslinks, QR-Codes und Mails. Weicht sie von der Adresse im Browser ab, fragt Scormit nach („Adresse weicht ab.“).
- **App-Name (Anzeige)** und **Akzentfarbe**: Name und Farbe in Navigation, Mails und auf dem Startbildschirm.

## SMTP-Mailversand

Damit verschickt Scormit Einladungen, Passwort-Links und Sicherungs-Erinnerungen.

1. **SMTP-Host** und **Port** deines Mailanbieters eintragen.
2. **Verschlüsselung**: meist **STARTTLS** (Port 587) oder **SSL/TLS** (Port 465). **keine** nur für einen Mailserver im eigenen Netz.
3. **Anmeldung mit Benutzer und Passwort** an und **Benutzer** sowie **Passwort / API-Key** eintragen – oder aus, wenn der Mailserver Mails dieser Instanz ohne Anmeldung annimmt.
4. **Absenderadresse** eintragen, **Mail-Einstellungen speichern**.
5. Unter **Live-Test** eine **Test-Empfänger**-Adresse eintragen und **Test senden**. Kommt „Test-Mail wurde erfolgreich versendet.“ und die Mail im Postfach an, passt alles.

Ohne Mailversand funktioniert Scormit trotzdem: Die Benutzerverwaltung zeigt Einladungs- und Reset-Links dann zum Kopieren an.

## Anmeldung über IServ

Mit IServ melden sich Lehrkräfte mit ihrem Schulkonto an, ohne zweites Passwort. *OIDC* ist das Verfahren dahinter: IServ bestätigt Scormit, wer sich anmeldet.

**In IServ** (Verwaltung → System → Single-Sign-on → OAuth-Clients) einen neuen Client anlegen. Die Werte dafür zeigt die Karte unter **Was in IServ einzutragen ist**:

- **Weiterleitungs-URI** (mit „kopieren“) und **Scopes** übernehmen
- **Grant-Typ**: nur „Autorisierungs-Code“, alle anderen abschalten
- **Client-Typ**: Vertraulich
- **Vertrauenswürdig**: Ja (erspart den Zustimmungsdialog bei jeder Anmeldung)
- **Gruppen / Rollen**: auf das Kollegium beschränken

**In Scormit:**

1. **IServ-Adresse** eintragen, ohne Pfad, z. B. `https://schule.example.org`.
2. **Client-ID** und **Client-Secret** aus IServ übernehmen.
3. **Kennzeichen für Lehrkräfte** prüfen (Standard `lehrer,teacher,kollegium`): Ein Konto gilt als Lehrkraft, wenn eine IServ-Rolle oder -Gruppe eines dieser Wörter enthält.
4. **IServ-Einstellungen speichern**, dann **Verbindung prüfen**.
5. **Anmeldung über IServ einschalten** – erst jetzt erscheint der Knopf „Mit IServ anmelden“ auf der Anmeldeseite.
6. Optional **Lehrkräfte ohne Konto automatisch anlegen**: Wer die Kennzeichen mitbringt, bekommt beim ersten Anmelden ein Konto als Lehrkraft. Admin-Rechte vergibt IServ nie.

Ohne automatisches Anlegen verknüpfen Lehrkräfte ihr vorhandenes Konto selbst im Profil. Der Superadmin kann sich immer mit E-Mail und Passwort anmelden – das ist der Notzugang, wenn IServ ausfällt.

![Karte „Anmeldung über IServ“ mit Adresse, Client-ID, Kennzeichen, Schaltern und den Angaben für IServ](../bilder/admin/konfiguration-2.png)

## Token-Gültigkeitsdauer

Wie lange neue **Einladungs-Links** und **Passwort-Reset-Links** gelten, in Stunden (1 bis 720, Standard 168 = 7 Tage).

## Registrierung & Rechtliches

- **Selbstregistrierung per Einladungscode erlauben**: Für Fortbildungs- oder Probier-Instanzen legen sich Personen mit einem Code selbst ein Konto an (siehe [Einladungscodes](einladungscodes.md)). Für eine Schulinstanz bleibt das in der Regel aus.
- **Impressum** und **Datenschutz**: reiner Text. Ist ein Feld gefüllt, gibt es die Seite `/impressum` bzw. `/datenschutz`, einen Link auf der Anmeldeseite und im Hilfe-Menü. Der Datenschutztext steckt außerdem in jedem Offline-HTML-Export.

## Zwei-Faktor-Anmeldung (Admin-Bereich)

Schützt den Admin-Bereich mit einem sechsstelligen Code aus einer Authenticator-App. Die normale Anmeldung und die Arbeit von Lehrkräften ändern sich dadurch nicht.

- **Aus** (Standard): keine Abfrage.
- **Freiwillig für Admins**: Wer die Zwei-Faktor-Anmeldung im Profil eingerichtet hat, wird beim Betreten des Admin-Bereichs nach dem Code gefragt.
- **Pflicht für alle Admins**: Alle Admins müssen sie einrichten. Wählbar erst, wenn du sie selbst eingerichtet und in dieser Sitzung bestätigt hast – damit du dich nicht aussperrst.
- **Bestätigung gilt (Minuten, gleitend)**: So lange fragt Scormit nicht erneut, solange du im Admin-Bereich arbeitest (Standard 30).

Je Konto machst du die Zwei-Faktor-Anmeldung in der [Benutzerverwaltung](benutzer.md) zur Pflicht oder setzt sie zurück. Wie man sie einrichtet, steht unter [Rollen und Rechte](rollen-und-rechte.md).

## Funktionen

| Einstellung | Wirkung | Standard |
|---|---|---|
| **H5P-Block** | H5P-Inhalte im Editor anbieten. Ohne `H5P_SERVICE_TOKEN` in der `.env` bleibt H5P aus. | an |
| **Freigegebene H5P-Typen** | Ein Typ pro Zeile, z. B. `H5P.MultiChoice`. Nur diese lassen sich installieren und nutzen, siehe [H5P-Inhaltstypen](h5p-inhaltstypen.md). | 11 Typen |
| **Exportformate** | **SCORM 1.2**, **SCORM 2004**, **Offline-HTML** | alle |
| **Max. Größe eines Bildes (MB)** | | 10 |
| **Max. Größe eines Videos oder einer Audiodatei (MB)** | Der Reverse Proxy muss mindestens so große Uploads erlauben (`client_max_body_size`). | 100 |
| **Umwandeln von Videos anbieten** | Der Server rechnet Videos kleiner. Kostet Rechenzeit; läuft mit niedriger Priorität, ein Auftrag gleichzeitig. | an |
| **Konto-Sicherung im Profil anbieten** | Lehrkräfte sichern und spielen ihre Kurse selbst ein. | an |
| **Automatische Sicherungen erlauben** | Lehrkräfte können „automatisch sichern“ wählen. | an |
| **Max. Größe einer Sicherung (MB)** | Auch hier muss der Proxy mitspielen. | 500 |
| **Sicherungen je Person und Tag** | | 3 |
| **Sicherung aufbewahren (Tage)** | Danach löscht der nächtliche Aufräumlauf die Datei. | 7 |
| **Max. Laufzeit von Tokens mit Admin-Rechten (Tage)** | höchstens 30 | 30 |

**Anmeldung mit E-Mail und Passwort für Lehrkräfte** (Standard an): Aus heißt, Lehrkräfte melden sich nur noch über IServ an; der Versuch mit Passwort endet mit „Lehrkräfte melden sich hier mit IServ an.“ Abschalten geht erst, wenn die IServ-Anmeldung (oben) eingeschaltet und vollständig ist – sonst käme niemand mehr hinein. Admins und der Superadmin melden sich immer auch mit Passwort an (Notzugang, wenn IServ ausfällt). Einladungs- und Reset-Links funktionieren weiter; danach geht es aber nur über IServ.

![Karten „Zwei-Faktor-Anmeldung (Admin-Bereich)“ und „Funktionen“ mit H5P-Schalter, Freigabeliste und Exportformaten](../bilder/admin/konfiguration-3.png)

## Git-Spiegel

Jede gespeicherte Kursversion landet zusätzlich als Datei in einem Git-Archiv im Datenordner – eine zweite, lesbare Kopie aller Kursstände. Optional schiebt Scormit sie an ein eigenes Git-Repository weiter, z. B. eine Gitea-Instanz:

1. **Versionen nach Git spiegeln** an (Standard).
2. **Remote (optional)**: Adresse des Repositorys, z. B. `https://gitea.example.org/scormit/kurse.git`.
3. **Zugangstoken** eines eigenen Kontos dort eintragen, **Speichern**.

Die Zeile **Letzter Push** zeigt, ob es geklappt hat. Was nicht übertragen werden konnte, holt Scormit alle 10 Minuten nach.

## HTML-Share

Die Verbindung zur HTML-Share-Instanz, in der die Kurse abgespielt werden.

1. In HTML-Share legt der dortige Admin unter „Partner-Apps“ einen Partner-Schlüssel an (beginnt mit `sk_partner_`).
2. Hier **Adresse** der HTML-Share-Instanz und **Partner-Schlüssel** eintragen, **Speichern**.
3. **Verbindung prüfen** zeigt „Verbunden als …“ mit Gültigkeit des Schlüssels und ob SCORM in HTML-Share eingeschaltet ist.

Welche Lehrkraft mit welchem HTML-Share-Konto verbunden ist, regelst du unter [HTML-Share-Konten](html-share-konten.md).

## Audit-Log

**Einträge löschen nach (Tage)**: Ältere Einträge löscht der nächtliche Aufräumlauf. **0** heißt: nie löschen (Standard). Für den Datenschutz ist eine feste Frist besser, z. B. 180 Tage – stimm sie mit eurer Datenschutzbeauftragten ab (siehe [Datenschutz](datenschutz.md)).

## API-Tokens

- **API-Tokens erlauben** (Standard an): Lehrkräfte und Admins legen unter „API-Tokens“ Schlüssel für Werkzeuge an. Ausschalten weist vorhandene Tokens ab, löscht sie aber nicht; nach dem Einschalten gelten sie wieder.
- **MCP-Endpunkt für KI-Assistenten erlauben** (Standard aus): KI-Assistenten wie Claude arbeiten über `/api/v1/mcp` an den Kursen einer Lehrkraft – nur mit Kurs-, Medien- und Sicherungsrechten, nie mit Admin-Rechten. Sie können Kurse bauen, prüfen, exportieren, an HTML-Share senden, kopieren und in den Papierkorb legen sowie eine Konto-Sicherung anfordern; Scormit liefert ihnen dafür eigene Anleitungen („Skills“) mit. Kursinhalte gehen dabei an den KI-Anbieter, nur auf Wunsch der Lehrkraft. Wirkt nur, solange API-Tokens erlaubt sind.
- **Default-Gültigkeitsdauer neuer Tokens (Tage)**: Vorschlag im Formular (Standard 365).
