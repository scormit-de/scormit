# Updates

Scormit erscheint in Versionen mit Git-Tags der Form `vX.Y.Z`, Vorabversionen
als `vX.Y.Z-rcN`. Was sich geändert hat, steht in `CHANGELOG.md` und auf der
Release-Seite des Projekts. Lies vor jedem Update den Abschnitt der neuen
Version, vor allem, was unter „Geändert“ steht.

## Update von Hand

Im Verzeichnis der Installation:

```sh
cd /opt/scormit
sh scripts/deploy.sh v0.12.0
```

Das Skript

1. lehnt ab, wenn im Verzeichnis mitgelieferte Dateien geändert sind
   (`git status`). Die `.env` und eigene, neue Dateien stören nicht.
2. holt die Tags vom Repo und prüft, bevor es etwas ändert: Gibt es den Tag,
   liegt er auf `main`, ist er neuer als der laufende Stand (kein Downgrade),
   passt er zu Kanal, Sperre und Zwischenstopp (siehe unten)?
3. sichert mit `scripts/backup.sh` Datenbank, Medien und H5P-Daten nach
   `BACKUP_DIR` (siehe [`04-backup-und-restore.md`](04-backup-und-restore.md)).
   Scheitert die Sicherung, bricht es ab und ändert nichts.
4. checkt den Tag aus, baut die Images von App und H5P-Dienst (oder holt sie
   fertig, siehe unten) und startet die Dienste neu. Neue Datenbank-Versionen
   spielt die App beim Start selbst ein.
5. wartet bis zu drei Minuten, dass `http://127.0.0.1:${APP_PORT}/healthz`
   die neue Version meldet. Lauscht die App nach `APP_BIND` auf einer anderen
   Adresse, fragt es dort.

Die letzte Zeile sagt, wie es ausging:

| Ende | Exit | Bedeutung |
|---|---|---|
| `[deploy] RESULT state=succeeded` | 0 | die neue Version läuft |
| `[deploy] RESULT state=unchanged` | 0 | es gab nichts zu tun |
| `[deploy] RESULT state=rejected` | 2 | abgelehnt, nichts geändert; der Grund steht davor und hinter `message=` |
| `[deploy] RESULT state=rolled_back` | 3 | die neue Version kam nicht hoch, die Datenbank war noch unverändert, die alte läuft wieder |
| `[deploy] RESULT state=failed` | 1 | gescheitert, Rücknahme von Hand nötig (siehe unten); der Ordner der Sicherung steht hinter `backup=` |

Weitere Aufrufe:

```sh
sh scripts/deploy.sh --rebuild          # laufenden Stand neu bauen, etwa nach einer Änderung der .env
sh scripts/deploy.sh v0.12.0 --unpin    # trotz Sperre auf genau diese Version
```

`sh scripts/deploy.sh` ganz ohne Angabe nimmt den neuesten Stand des Zweigs
`main`, ohne Versionsprüfung, und warnt dabei. Das ist ein Übergang für
ältere Instanzen; gib eine Version an.

## Updates aus der Oberfläche

Mit dem Update-Dienst spielt der Superadmin Versionen im Browser ein: Admin →
**Updates** zeigt die laufende Version, neuere Versionen mit ihren Änderungen
und den Verlauf.

Einrichten, einmal je Instanz, als root:

```sh
cd /opt/scormit
sudo sh deploy/updater/install.sh scormit /opt/scormit
sudo -u scormupd sh scripts/deploy.sh --rebuild
```

`scormit` ist der Name der Instanz (Kleinbuchstaben, Ziffern, `-`, `_`). Das
Skript

- legt den Benutzer `scormupd` an (Gruppe `docker`) und macht ihm das
  Verzeichnis der Installation und `BACKUP_DIR` zu eigen. `deploy.sh`,
  `backup.sh` und `restore.sh` rufst du danach mit `sudo -u scormupd` auf.
- installiert `/usr/local/bin/scormit-updater` und systemd-Units: eine startet,
  sobald die App einen Auftrag hinterlegt, eine holt stündlich die Liste der
  Versionen.
- legt den Austausch-Ordner `/var/lib/scormit-updater/<instanz>/queue` an und
  trägt ihn als `UPDATE_QUEUE_HOST_DIR` in die `.env` ein. Der zweite Befehl
  oben startet die App mit diesem Ordner neu.
- braucht `git`, `curl`, `flock`, `docker` und `jq`; `jq` installiert es über
  `apt-get`, wenn es fehlt.

Mit `--auto` spielt der Dienst jede Nacht um 03:00 Uhr die neueste erlaubte
Version ein. Abschalten: `AUTO_UPDATE="0"` in
`/etc/scormit-updater/<instanz>.conf` und `install.sh` noch einmal aufrufen.
Für ein privates Repo gibst du mit `--deploy-key <datei>` einen
Lese-Schlüssel mit.

So ist es abgesichert:

- Die App hat keinen Zugriff auf Docker. Sie schreibt nur einen Auftrag mit
  dem Namen der Version in den Austausch-Ordner. Der Dienst prüft den Namen
  selbst noch einmal (Tag vorhanden, auf `main`, neuer, Kanal, Sperre,
  Zwischenstopp) und ruft dann `scripts/deploy.sh` auf.
- Starten darf nur der Superadmin in einer Browser-Sitzung, mit eingerichteter
  Zwei-Faktor-Anmeldung und einem frischen Code. API-Tokens und MCP erreichen
  den Endpunkt nicht. Jeder Auftrag und sein Ausgang stehen im Audit-Log.
- Kanal und Sperre (`UPDATE_CHANNEL`, `PINNED_VERSION`) gelten auch hier.

Nachsehen auf dem Server:

```sh
systemctl status 'scormit-updater@scormit.path' 'scormit-updater-refresh@scormit.timer'
journalctl -u 'scormit-updater@scormit.service' -n 50
ls /var/lib/scormit-updater/scormit/logs/
```

Nicht erprobt ist der Dienst bisher auf einem echten Server; die Tests im Repo
fahren ihn gegen ein Wegwerf-Repo mit Attrappen für Docker.

## Laufende Version prüfen

```sh
curl -fsS http://127.0.0.1:8000/healthz
git describe --tags --always
```

`APP_PORT` statt `8000`, falls geändert. Im Browser zeigen Admin → **Updates** und Admin → **Wartung &
Banner** die Version.

## Zwischenstopps

Manche Versionen setzen eine bestimmte Vorversion voraus, etwa weil eine
Datenbank-Anpassung in zwei Schritten geschieht. Das steht im Tag selbst in
`deploy/upgrade.json` (`min_from`). Fehlt der Zwischenstopp, lehnt das Skript
ab:

```text
[deploy] Abgelehnt: Zwischenstopp nötig: erst v0.13.0, dann v0.15.0
```

Dann erst auf die genannte Version gehen, danach auf die gewünschte.

## Kanal, Sperre, fertige Images

Diese Einstellungen stehen, wenn gewünscht, in der `.env` der Instanz. Alle
sind freiwillig.

| Variable | Bedeutung | Vorgabe |
|---|---|---|
| `UPDATE_CHANNEL` | `stable` nimmt nur Versionen, `rc` auch Vorabversionen | `stable` |
| `PINNED_VERSION` | etwa `v0.12.0`: Die Instanz bleibt auf dieser Version, bis du die Zeile entfernst oder `--unpin` angibst | leer |
| `PULL_IMAGES` | `1`: fertige Images aus der Registry holen statt auf dem Server bauen | `0` |
| `IMAGE_BASE` | woher die fertigen Images kommen: `<IMAGE_BASE>:<tag>` und `<IMAGE_BASE>-h5p:<tag>` | `ghcr.io/scormit-de/scormit` |
| `HEALTH_TIMEOUT` | so viele Sekunden wartet das Skript auf `/healthz` | `180` |
| `UPDATE_QUEUE_HOST_DIR` | Ordner auf dem Host, den die App unter `/app/update-queue` einbindet, für den Austausch mit dem Update-Dienst (siehe oben). `install.sh` trägt ihn ein; ohne Dienst bleibt er leer. | `./update-queue` |

Mit `PULL_IMAGES=1` spart der Server das Bauen. Sind die Images nicht
erreichbar, baut das Skript selbst.

## Rückweg

- **Automatisch** (`state=rolled_back`): Nichts tun außer die Ursache suchen,
  `docker compose logs --tail 80 app`.
- **Von Hand** (`state=failed`): Die Datenbank ist schon angepasst und passt
  nicht mehr zur alten Version. Zurück geht es nur mit der Sicherung, die vor
  dem Update entstand; ihr Ordner steht in der letzten Zeile hinter `backup=`:

  ```sh
  git -c advice.detachedHead=false checkout v0.11.0
  sh scripts/restore.sh /srv/backups/scormit/scormit/<ordner>
  sh scripts/deploy.sh --rebuild
  ```

  `v0.11.0` steht hier für die Version, die vorher lief (in der letzten Zeile
  hinter `from=`). Alles, was seit dem Update in die Datenbank kam, geht dabei
  verloren.

Ein Downgrade auf eine ältere Version ohne Sicherung gibt es nicht.

## Vor einem Update

- Den Abschnitt der Version in `CHANGELOG.md` lesen.
- Prüfen, ob die letzte Sicherung außer Haus geklappt hat
  ([`04-backup-und-restore.md`](04-backup-und-restore.md)).
- Platz prüfen: Sicherung und neue Images brauchen Platz auf der Platte
  (`df -h /`, siehe [`07-fehlersuche.md`](07-fehlersuche.md), Abschnitt „Speicher“).
- Nicht während des Unterrichts: Die App ist beim Neustart ein bis drei
  Minuten nicht erreichbar. Was jemand genau dann im Editor tippt, wird nicht
  gespeichert. Unter Admin → **Wartung & Banner** kündigst du das vorher an
  ([`../hilfe/admin/wartung.md`](../hilfe/admin/wartung.md)).

## Mehrere Instanzen auf einem Host

Jede Instanz bekommt ein eigenes Verzeichnis mit eigenem Klon und eigener
`.env`, darin ein eigener `COMPOSE_PROJECT_NAME` und ein eigener `APP_PORT`.
Den eingebauten Caddy (Variante A oder C) kann nur eine Instanz je Host
nutzen, weil er die Ports 80 und 443 belegt. Für mehrere Instanzen nimmst du
einen eigenen Proxy (Variante B). Updates spielst du je Verzeichnis ein.

## Umzug auf ein Repo mit neuer Historie

Das brauchst du nur, wenn deine Instanz aus einem älteren Klon stammt, dessen
Historie nichts mit dem heutigen Repo gemeinsam hat. Wer mit
[01-schnellstart.md](01-schnellstart.md) angefangen hat, überspringt diesen
Abschnitt.

```bash
cd /opt/scormit
git remote set-url origin https://github.com/scormit-de/scormit.git
sh scripts/deploy.sh v0.12.0 --umzug
```

`deploy.sh` holt die Tags vom neuen Repo, legt wie immer eine Sicherung an und
rollt die genannte Version aus. Statt der üblichen Prüfung, ob die neue Version
auf der laufenden aufbaut, zählt hier nur die Nummer: Das Ziel muss neuer sein
als die laufende Version. Kanal, Sperre und Zwischenstopps gelten wie sonst.

- Daten, Einstellungen und `.env` bleiben, wie sie sind.
- Der alte Stand bleibt im Klon als Zweig `umzug-alt` erhalten.
- `--umzug` wird abgelehnt, wenn alter und neuer Stand doch zusammenhängen;
  dann rollst du ohne die Option aus.
- Danach sind Updates wieder der normale Weg ohne `--umzug`.

Geprüft ist der Umzug mit den Tests der Skripte (`deploy/tests/`), nicht an
einer Instanz mit echten Daten.
