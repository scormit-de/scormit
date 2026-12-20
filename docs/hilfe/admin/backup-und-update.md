---
titel: Backup und Update
rolle: admin
routen: ["/admin/updates"]
nur_superadmin: true
stand: 2026-12-20
---

Diese Seite richtet sich an alle, die den Server betreuen. Alle Befehle laufen auf dem Server im Ordner der Instanz, z. B. `/opt/scormit`.

Es gibt zwei Arten von Sicherungen, die nichts miteinander zu tun haben:

| | Server-Sicherung | Konto-Sicherung |
|---|---|---|
| Wer macht sie? | du, per Befehl oder Zeitplan | jede Lehrkraft selbst im Profil |
| Was ist drin? | die ganze Instanz: Datenbank, Medien, H5P | die eigenen Kurse einer Person |
| Wo liegt sie? | im Sicherungsordner auf dem Server | zum Herunterladen, höchstens 7 Tage auf dem Server |

Die Konto-Sicherung ist in der Hilfe für Lehrkräfte unter „Sicherung deiner Kurse“ beschrieben. Ob sie erlaubt ist und wie groß sie werden darf, stellst du unter [Konfiguration](konfiguration.md) ein.

## Server-Sicherung von Hand

```sh
sh scripts/backup.sh
```

Der Befehl legt unter `/srv/backups/scormit/<instanz>/<Datum-Uhrzeit>/` vier Dateien an:

- `db.sql.gz` – die Datenbank mit allen Konten, Kursen, Versionen und Einstellungen
- `data.tar.gz` – hochgeladene Bilder, Videos und Audios, Exporte und der Git-Spiegel der Kursversionen
- `h5p.tar.gz` – installierte H5P-Inhaltstypen und alle H5P-Inhalte
- `env.txt` – nur die **Namen** der Einträge aus der `.env`, ohne Werte (zum Abgleich beim Wiederherstellen)

Sicherungen, die älter als `BACKUP_KEEP_DAYS` Tage sind (Standard 14), löscht der Befehl dabei. Konto-Sicherungen der Lehrkräfte und Zwischendateien beim Umwandeln von Videos sind nicht dabei.

> **Die `.env` gehört dazu, liegt aber nicht in der Sicherung.** Bewahre sie getrennt und sicher auf. Ohne den `ENCRYPTION_KEY` sind verschlüsselte Einstellungen (Mail-Passwort, IServ-Geheimnis, HTML-Share-Schlüssel) nach dem Wiederherstellen unlesbar und müssen neu eingegeben werden.

## Server-Sicherung täglich

Am einfachsten per cron. `crontab -e` öffnen und diese Zeile eintragen:

```sh
15 3 * * * cd /opt/scormit && sh scripts/backup.sh >> /srv/backups/scormit/backup.log 2>&1
```

Damit läuft die Sicherung jede Nacht um 3:15 Uhr; was dabei passiert, steht in `backup.log`. Der Ordner `/srv/backups` sollte zusätzlich von deiner normalen Server-Sicherung erfasst werden, damit die Daten nicht nur auf derselben Maschine liegen.

Prüfen, ob es klappt: Am nächsten Morgen `ls /srv/backups/scormit/scormit/` – es sollte ein Ordner mit dem Datum der Nacht da sein.

## Wiederherstellen

```sh
sh scripts/restore.sh /srv/backups/scormit/scormit/20261108-031500
```

Den Ordnernamen ersetzt du durch die gewünschte Sicherung. Der Befehl fragt vorher nach: Erst wenn du `ja` eintippst, ersetzt er **alle** jetzigen Daten der Instanz durch den Stand der Sicherung, startet die App neu und wartet, bis sie antwortet. Am Ende steht `[restore] fertig.`

Danach im Browser prüfen: Anmeldung klappt, Kurse sind da, Bilder laden, H5P-Inhalte spielen in der Vorschau.

> **Übung:** Spiel eine Wiederherstellung einmal im Halbjahr durch, am besten auf einer Test-Instanz. Nur so weißt du sicher, dass die Sicherungen im Ernstfall taugen.

## Update

Scormit erscheint in Versionen wie `v0.12.0`. Was sich geändert hat, steht im Änderungsprotokoll des Projekts und, wenn der Update-Dienst läuft, direkt neben der Version.

### Aus der Oberfläche

Unter **Admin → Updates** siehst du die laufende Version, neuere Versionen mit ihren Änderungen und den Verlauf.

1. Bei der gewünschten Version **Einspielen** wählen.
2. Den Code aus deiner Authenticator-App eingeben und **Jetzt einspielen** wählen.
3. Warten. Der Server sichert, spielt die Version ein und startet neu; die Seite fragt von selbst nach und zeigt am Ende das Ergebnis im Verlauf.

Das geht nur als Superadmin und nur mit eingerichteter Zwei-Faktor-Anmeldung (siehe [Konfiguration](konfiguration.md)). Über API-Tokens und KI-Assistenten lässt sich kein Update starten.

Steht auf der Seite „Auf diesem Server ist kein Update-Dienst eingerichtet“, fehlt der Dienst, der die Aufträge der App ausführt. Einmal auf dem Server, als root:

```sh
cd /opt/scormit
sudo sh deploy/updater/install.sh scormit /opt/scormit
sudo -u scormupd sh scripts/deploy.sh --rebuild
```

`scormit` ist der Name der Instanz, `/opt/scormit` ihr Verzeichnis. Der Dienst läuft als eigener Benutzer `scormupd`; das Verzeichnis gehört danach ihm. Mit `--auto` am Ende der ersten Zeile spielt der Server jede Nacht um 3 Uhr die neueste Version von selbst ein.

### Auf dem Server

```sh
sh scripts/deploy.sh v0.12.0
```

Der Befehl prüft die Version (vorhanden, neuer als die laufende), sichert wie `backup.sh`, baut die Container, startet sie und wartet, bis die App die neue Version meldet. Läuft der Update-Dienst, gehört das Verzeichnis dem Benutzer `scormupd`; dann `sudo -u scormupd` davorsetzen.

Das Ergebnis steht in der letzten Zeile:

- `[deploy] RESULT state=succeeded` – die neue Version läuft.
- `state=rejected` – abgelehnt, nichts geändert. Der Grund steht dahinter, etwa „kein Downgrade“ oder „Zwischenstopp nötig: erst v0.12.0“.
- `state=rolled_back` – die neue Version kam nicht hoch, an der Datenbank hatte sich nichts geändert, es läuft wieder die vorige. In Ruhe nachsehen (siehe [Fehlersuche](fehlersuche.md)).
- `state=failed` – Handarbeit nötig: Die Datenbank ist schon angepasst. Hinter `backup=` steht die Sicherung von vor dem Update; mit ihr und `restore.sh` kommst du zurück.

Die laufende Version siehst du unter **Admin → Updates** oder unter `https://scormit.example.org/healthz` (Feld `version`).

Hast du nur etwas in der `.env` geändert, reicht ein Neustart mit dem gleichen Stand:

```sh
sh scripts/deploy.sh --rebuild
```

> **Wartungsfenster ankündigen.** Ein Update dauert meist ein bis drei Minuten. In dieser Zeit ist Scormit nicht erreichbar; was jemand genau dann im Editor tippt, wird nicht gespeichert. Unter [Wartung und Banner](wartung.md) kündigst du das vorher an.
