# Sicherung und Wiederherstellung

## Was von Haus aus gesichert wird und was nicht

| Was | Wo | von Haus aus |
|---|---|---|
| Datenbank: Konten, Kurse, Versionen, Einstellungen, Audit-Log | Volume `db-data` | täglich `pg_dump` durch `db-backup` ins Volume `db-backups`, 30 Tage |
| Medien (Bilder, Videos, Audio), Exporte, Git-Spiegel der Kursversionen, eigene Icons | Volume `data` | **nicht** |
| H5P-Inhaltstypen und H5P-Inhalte | Volume `h5p-data` | **nicht** |
| `.env` mit den Schlüsseln | Verzeichnis der Installation | **nicht** |
| alles außer der `.env`, vor jedem Update | `BACKUP_DIR` | durch `scripts/deploy.sh`, das dafür `scripts/backup.sh` aufruft |

Die vollständige Sicherung macht also erst `scripts/backup.sh`. Richte es
ein, bevor Lehrkräfte arbeiten.

Daneben gibt es die **Konto-Sicherung**: Jede Lehrkraft kann im Profil ihre
eigenen Kurse als Datei sichern und wieder einspielen. Sie ersetzt die
Sicherung des Servers nicht und ist in ihr nicht enthalten.

## Sicherung mit `scripts/backup.sh`

```sh
cd /opt/scormit
sh scripts/backup.sh
```

Das Skript legt unter `BACKUP_DIR/<instanz>/<Datum-Uhrzeit>/` vier Dateien an.
`<instanz>` ist `COMPOSE_PROJECT_NAME`; mit den Vorgaben also
`/srv/backups/scormit/scormit/…`.

| Datei | Inhalt |
|---|---|
| `db.sql.gz` | die Datenbank |
| `data.tar.gz` | das Volume `data`, ohne die Konto-Sicherungen der Lehrkräfte und ohne Zwischendateien vom Umwandeln der Videos |
| `h5p.tar.gz` | das Volume `h5p-data` |
| `env.txt` | nur die **Namen** der Einträge aus der `.env`, ohne Werte, zum Abgleich beim Wiederherstellen |

Sicherungen, die älter sind als `BACKUP_KEEP_DAYS` Tage (Vorgabe 14), löscht
das Skript dabei. Der Ordner `BACKUP_DIR` muss dem Benutzer gehören, der das
Skript aufruft (im [Schnellstart](01-schnellstart.md), Schritt 3, angelegt).
Die App läuft während der Sicherung weiter.

### Jede Nacht

`crontab -e` öffnen und diese Zeile eintragen:

```sh
15 2 * * * cd /opt/scormit && sh scripts/backup.sh >> /srv/backups/scormit/backup.log 2>&1
```

Sieh ab und zu in `/srv/backups/scormit/backup.log` nach. Eine Sicherung,
deren Fehler niemand bemerkt, gibt es nicht.

## 3-2-1

Alle diese Sicherungen liegen **auf demselben Server**. Sie helfen bei einem
Bedienfehler, nicht bei einem kaputten Server, einem gelöschten VM-Image oder
Verschlüsselung durch Schadsoftware.

Die übliche Regel: **3** Kopien der Daten, auf **2** verschiedenen Speichern,
**1** davon außer Haus. Für Scormit heißt das:

1. die laufende Instanz,
2. die tägliche Sicherung auf dem Server (`BACKUP_DIR`),
3. eine Kopie bei einem anderen Anbieter oder auf einem Speicher der Schule,
   verschlüsselt, weil sie personenbezogene Daten von Lehrkräften enthält.

Die `.env` gehört nicht in diese Kopie. Leg sie einmal in einen
Passwort-Manager und nach jeder Änderung erneut. Dort gehört auch das Passwort
der Verschlüsselung hin, sonst ist die Kopie außer Haus nach einem Ausfall
nicht lesbar.

## Kopie außer Haus mit rclone

[rclone](https://rclone.org) kopiert Dateien zu fast jedem Speicher (SFTP,
S3, WebDAV, Nextcloud, …) und verschlüsselt sie auf Wunsch vorher. Das ist ein
Vorschlag; jedes andere Werkzeug, das `BACKUP_DIR` verschlüsselt wegkopiert,
tut es auch.

### Einmal einrichten

```sh
sudo apt install rclone
rclone config
```

Lege in `rclone config` zwei Ziele an:

1. `extern`: den Speicher selbst, etwa Typ `sftp` mit Host, Benutzer und
   Schlüssel deines Speicheranbieters.
2. `extern-crypt`: Typ `crypt`, als `remote` den Ordner `extern:scormit`,
   mit zwei neuen Passwörtern. Beide gehören in den Passwort-Manager.

Prüfen:

```sh
rclone lsd extern:
rclone mkdir extern-crypt:
```

Erwartet: keine Fehlermeldung.

### Sichern und kopieren in einem Lauf

Ersetze die Zeile in der crontab von oben durch diese (eine Zeile):

```sh
15 2 * * * cd /opt/scormit && sh scripts/backup.sh >> /srv/backups/scormit/backup.log 2>&1 && rclone copy /srv/backups/scormit/scormit extern-crypt: >> /srv/backups/scormit/backup.log 2>&1 && rclone delete extern-crypt: --min-age 30d >> /srv/backups/scormit/backup.log 2>&1
```

Die Kopie läuft nur, wenn die Sicherung geklappt hat. `--min-age 30d` löscht
am Ziel, was älter als 30 Tage ist. Prüfen nach der ersten Nacht:

```sh
rclone lsd extern-crypt:
```

Erwartet: je Sicherung ein Ordner mit Datum und Uhrzeit.

Wer den ganzen Server sichert (Snapshot beim Anbieter, Backup der VM), hat
die Volumes schon dabei. Das ersetzt die Kopie außer Haus nur, wenn diese
Sicherung woanders liegt als der Server.

## Wiederherstellen auf demselben Server

```sh
cd /opt/scormit
sh scripts/restore.sh /srv/backups/scormit/scormit/20261108-021500
```

Den Ordnernamen ersetzt du durch die gewünschte Sicherung. Das Skript fragt
vorher nach. Erst wenn du `ja` eintippst, hält es App und H5P-Dienst an,
ersetzt **alle** jetzigen Daten der Instanz (Datenbank, Medien, H5P) durch den
Stand der Sicherung, startet alles neu und wartet, bis die App antwortet. Am
Ende steht `[restore] fertig.`

Die `.env` muss denselben `ENCRYPTION_KEY` haben wie beim Sichern. Sonst sind
Mail-Passwort, IServ-Zugang, Git-Token, HTMLShare-Schlüssel und
Zwei-Faktor-Einrichtungen nicht mehr lesbar und müssen neu eingetragen werden.

Der Programmstand darf nicht älter sein als die Sicherung. Ist er neuer, spielt
die App beim Start die fehlenden Datenbank-Versionen selbst ein.

## Wiederherstellen auf einem neuen Server

Für den Fall, dass der Server weg ist. Du brauchst die `.env` aus dem
Passwort-Manager, die Zugangsdaten zu `extern-crypt` und eine Sicherung.

1. **Neuer Server:** Schritte 1 bis 3 aus dem [Schnellstart](01-schnellstart.md).
2. **`.env` zurück:** die gesicherte `.env` nach `/opt/scormit/.env` legen
   (`chmod 600`). Keine neuen Schlüssel erzeugen.
3. **Sicherung holen:** rclone wie oben einrichten, mit denselben Passwörtern
   für `extern-crypt`, dann:

   ```sh
   rclone lsd extern-crypt:
   rclone copy extern-crypt:20261108-021500 /srv/backups/scormit/scormit/20261108-021500
   ```

   Setze Datum und Uhrzeit deiner Sicherung ein.

4. **Einspielen:**

   ```sh
   cd /opt/scormit
   sh scripts/restore.sh /srv/backups/scormit/scormit/20261108-021500
   ```

   Das Skript startet zuerst nur die Datenbank, spielt die Sicherung ein, füllt
   die Volumes und baut und startet dann den Rest. Das dauert beim ersten Mal
   einige Minuten.

5. **Mit Versionsangabe neu bauen:**

   ```sh
   sh scripts/deploy.sh --rebuild
   ```

   Erst danach zeigt `/healthz` den richtigen Stand an.

6. **Prüfen:** Anmelden, einen Kurs öffnen, Bilder laden, einen H5P-Inhalt in
   der Vorschau spielen, einen Export herunterladen.

## Geprüft

**Nicht durchgespielt** sind bisher die Wiederherstellung auf einem neuen
Server nach den Schritten oben und die Kopie mit rclone. Übe beides einmal auf
einem zweiten Server, bevor du dich darauf verlässt, und danach einmal im
Jahr. Erst dann weißt du, dass die Sicherung taugt.
