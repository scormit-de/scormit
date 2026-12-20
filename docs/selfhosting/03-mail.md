# Mailversand

Scormit schickt Mails für Einladungen, für „Passwort zurücksetzen“ und als
Erinnerung an die Konto-Sicherung, wenn eine Lehrkraft das für sich gewählt
hat. Es braucht dafür ein Postfach oder einen Dienst, der SMTP annimmt. Mail
ist freiwillig: Ohne sie zeigt die Benutzerverwaltung Einladungs- und
Reset-Links zum Kopieren.

## Wo man es einstellt

- beim ersten Start im Einrichtungsassistenten, Schritt 4 „SMTP — Mailversand“,
- später als Superadmin unter Admin → **Einstellungen**, Karte „SMTP-Mailversand“.

Die Werte stehen in der Datenbank, nicht in der `.env`. Das Passwort wird mit
`ENCRYPTION_KEY` verschlüsselt abgelegt.

| Feld | Bedeutung |
|---|---|
| SMTP-Host | Server deines Mailanbieters, etwa `smtp.example.org` |
| Port | meist `587` (STARTTLS) oder `465` (SSL/TLS) |
| Verschlüsselung | **STARTTLS**, **SSL/TLS** oder **keine** (nur für einen Mailserver im eigenen Netz) |
| Benutzer, Passwort / API-Key | Zugangsdaten des Postfachs; nimmt der Mailserver Mails ohne Anmeldung an, im Admin-Bereich den Schalter **Anmeldung mit Benutzer und Passwort** ausschalten |
| Absenderadresse | erscheint als Absender, etwa `scormit@example.org` |
| Test-Empfänger | bekommt eine Testmail |

Im Assistenten schickt **Testen & speichern** sofort eine Testmail. Im
Admin-Bereich speicherst du zuerst mit **Mail-Einstellungen speichern** und
prüfst dann unter **Live-Test** mit **Test senden**. Klappt es, steht dort
„Test-Mail wurde erfolgreich versendet.“, sonst die Meldung des Mailservers.
Die Schritte stehen auch in der Hilfe
[`../hilfe/admin/konfiguration.md`](../hilfe/admin/konfiguration.md),
Abschnitt „SMTP-Mailversand“.

## Beispiele

**Postfach mit STARTTLS** (die meisten Anbieter):

| Feld | Wert |
|---|---|
| SMTP-Host | `smtp.example.org` |
| Port | `587` |
| Verschlüsselung | STARTTLS |
| Benutzer | `scormit@example.org` |
| Passwort / API-Key | Passwort des Postfachs oder ein App-Passwort |
| Absenderadresse | `scormit@example.org` |

**Postfach mit SSL/TLS ab der ersten Verbindung:** wie oben, Port `465`,
Verschlüsselung SSL/TLS.

**Versanddienst mit API-Key** (etwa ein Transaktionsmail-Dienst): Host und
Port nach dessen Anleitung, als Benutzer oft ein fester Name wie `apikey`, als
Passwort der Schlüssel. Die Absenderadresse muss beim Dienst bestätigt sein.

**Mailserver im Schulnetz ohne Anmeldung:** Host des Servers, Port `25`,
Verschlüsselung keine, Anmeldung aus. Nur, wenn der Weg zwischen Scormit und
dem Mailserver nicht durch fremde Netze führt.

## Damit Mails ankommen

- Die Absenderadresse gehört zur Domain des Postfachs. Fremde Absender lehnen
  viele Server ab oder sortieren sie aus.
- Für die Domain des Absenders sollten SPF und DKIM eingerichtet sein. Das
  sind zwei DNS-Einträge, an denen der Empfänger erkennt, dass die Mail
  wirklich von dieser Domain kommt. Meist richtet sie der Mailanbieter ein;
  prüfe es in seiner Verwaltung.
- Viele Anbieter von Servern sperren ausgehend Port 25. Nimm dann 587 oder 465.
- Mails von einer neuen Adresse landen anfangs gern im Spam. Lass die erste
  Einladung an dich selbst gehen und prüfe den Spam-Ordner.
- Die **Adresse der App** aus dem Einrichtungsassistenten steht in jedem Link
  der Mails. Stimmt sie nicht, führen Einladungen ins Leere.

Prüfen, ob der Server den Mailserver überhaupt erreicht:

```sh
docker compose exec app python -c "import socket; socket.create_connection(('smtp.example.org', 587), 5); print('ok')"
```

Erwartet: `ok`. Sonst blockiert eine Firewall den Weg, oder der Hostname ist falsch.

Weitere Fehler: [`07-fehlersuche.md`](07-fehlersuche.md), Abschnitt „Mail“.
