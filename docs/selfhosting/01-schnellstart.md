# Schnellstart: von der leeren VM zur laufenden Instanz

Zehn Schritte für die üblichste Einrichtung: ein eigener Server, der aus dem
Internet erreichbar ist, mit dem eingebauten Caddy für HTTPS (Variante A). Steht
schon ein Reverse Proxy vor dem Server, gilt Schritt 5 anders, siehe
[`02-tls-und-proxy.md`](02-tls-und-proxy.md).

In den Beispielen heißt der Hostname `scormit.example.org`, das Verzeichnis
`/opt/scormit`. Ersetze sie durch deine. Alle Befehle laufen als normaler
Benutzer mit `sudo`-Recht.

## 1. Docker installieren

Installiere die Docker Engine mit dem Compose-Plugin nach der offiziellen
Anleitung für deine Distribution: <https://docs.docker.com/engine/install/>.
Danach deinen Benutzer in die Gruppe `docker` aufnehmen und neu anmelden:

```sh
sudo usermod -aG docker "$USER"
```

Prüfen:

```sh
docker compose version
```

Erwartet: `Docker Compose version v2.24.4` oder neuer. Ältere Versionen kennen
`!override` in den Compose-Dateien für Variante A und C nicht. Dazu brauchst du
`git`, `curl` und `openssl` (unter Debian und Ubuntu:
`sudo apt install git curl openssl`).

## 2. DNS-Eintrag anlegen

Lege bei deinem DNS-Anbieter einen Eintrag an, der auf die öffentliche Adresse
des Servers zeigt: `scormit.example.org` (Typ `A`, bei IPv6 zusätzlich `AAAA`).
Prüfen, sobald er gilt:

```sh
getent hosts scormit.example.org
```

Erwartet: die Adresse des Servers. In der Firewall des Servers und des
Anbieters müssen die Ports 80 und 443 (TCP, für HTTP/3 auch 443/UDP) offen
sein. Über Port 80 holt Caddy das Zertifikat.

## 3. Programmstand holen

```sh
sudo install -d -o "$USER" /opt/scormit /srv/backups/scormit
git clone --branch v0.12.0 https://github.com/scormit-de/scormit.git /opt/scormit
cd /opt/scormit
```

Die erste Zeile legt das Verzeichnis der Installation und den Ordner für
Sicherungen an (`BACKUP_DIR`). Nimm statt `v0.12.0` die neueste Version von
der Release-Seite des Projekts. Alle weiteren Befehle laufen in `/opt/scormit`.

Erwartet: `git describe --tags` gibt die Version aus.

## 4. `.env` anlegen und Geheimnisse erzeugen

```sh
cp .env.example .env
chmod 600 .env
for key in POSTGRES_PASSWORD APP_SECRET ENCRYPTION_KEY H5P_SERVICE_TOKEN; do
  sed -i "s/^$key=.*/$key=$(openssl rand -hex 32)/" .env
done
```

Erwartet: `grep -c change-me .env` gibt `0` aus.

Lege eine Kopie der `.env` an einem sicheren Ort ab, etwa in einem
Passwort-Manager. Ohne `ENCRYPTION_KEY` sind nach einer Wiederherstellung das
Mail-Passwort, die IServ-Zugangsdaten, der HTMLShare-Schlüssel und
Zwei-Faktor-Einrichtungen nicht mehr lesbar.

## 5. Hostname und Variante A eintragen

```sh
cat >> .env <<'ENDE'

COMPOSE_FILE=docker-compose.yml:docker-compose.caddy.yml
SCORMIT_HOST=scormit.example.org
ACME_EMAIL=admin@example.org
ENDE
```

`ACME_EMAIL` ist freiwillig. An diese Adresse schreibt Let's Encrypt, wenn mit
einem Zertifikat etwas nicht stimmt. Prüfen, ob Compose alles findet:

```sh
docker compose config -q && echo ok
```

Erwartet: `ok`. Fehlt ein Wert, nennt Compose ihn, etwa
`SCORMIT_HOST fehlt in der .env (Variante A)`.

## 6. Bauen und starten

```sh
sh scripts/deploy.sh --rebuild
```

Das Skript baut die Images aus dem ausgecheckten Stand, startet alle Dienste
und wartet, bis die App sich mit dieser Version meldet. Beim ersten Mal dauert das einige Minuten:
Der Bau lädt Pakete und lässt die Tests des Editors laufen.

Erwartet: Die letzte Zeile beginnt mit `[deploy] RESULT state=succeeded`. Danach zeigt
`docker compose ps` die Dienste `app`, `caddy`, `db`, `db-backup` und `h5p`,
`app` mit `(healthy)`.

```sh
curl -fsS https://scormit.example.org/healthz
```

Erwartet: `{"status":"ok","version":"0.12.0","commit":"…"}`. Kommt stattdessen ein
Zertifikatsfehler, sieh in `docker compose logs caddy` nach (siehe
[`07-fehlersuche.md`](07-fehlersuche.md)).

## 7. Einrichtungsassistent

Öffne `https://scormit.example.org` im Browser. Der Einrichtungsassistent
(`/setup`) führt in sechs Schritten durch:

1. **Willkommen!**
2. **Superadmin-Konto.** Das erste Konto darf alles und ist danach angemeldet.
3. **Adresse & Branding:** **Adresse der App** `scormit.example.org`, genau wie
   `SCORMIT_HOST` in der `.env`. Dazu Name und Farbe.
4. **SMTP — Mailversand**, siehe [`03-mail.md`](03-mail.md). **Überspringen**
   geht auch.
5. **Zusammenfassung.**
6. **Einrichtung abgeschlossen.**

Die Schritte mit allen Feldern beschreibt die Hilfe
[`../hilfe/admin/installation.md`](../hilfe/admin/installation.md), Abschnitt
„Schritt 4: Einrichtungsassistent“.

> Mach diesen Schritt gleich nach dem Start. Solange der Assistent offen ist,
> kann jede Person, die die Adresse kennt, das erste Konto anlegen.

## 8. Funktionstest

1. Unter Admin → **H5P-Inhaltstypen** einen Typ installieren, etwa
   `H5P.MultiChoice` ([`09-h5p.md`](09-h5p.md)).
2. Unter **Kurse** mit **Neuer Kurs** einen Kurs anlegen, eine Lektion und einen Textblock
   hinzufügen, ein Bild hochladen.
3. Die Vorschau öffnen (Knopf mit dem Abspiel-Symbol).
4. Im Kursmenü (⋮) **Exportieren** wählen, **SCORM 2004**, **Export starten**,
   dann **ZIP herunterladen**.

Erwartet: Die Vorschau zeigt den Kurs, und das ZIP enthält eine
`imsmanifest.xml`. Danach den Testkurs wieder löschen.

## 9. Sicherung einrichten

Die tägliche Sicherung des Containers `db-backup` liegt auf demselben Server
und enthält weder Medien noch H5P-Inhalte. Richte jetzt die Sicherung nach
[`04-backup-und-restore.md`](04-backup-und-restore.md) ein und lass sie einmal
von Hand laufen:

```sh
sh scripts/backup.sh
```

Erwartet: Die letzte Zeile beginnt mit `[backup] fertig:`, und unter
`/srv/backups/scormit/scormit/` liegt ein Ordner mit `db.sql.gz`,
`data.tar.gz`, `h5p.tar.gz` und `env.txt`.

## 10. Was danach kommt

- Einen zweiten Superadmin anlegen, damit du dich nicht aussperrst
  ([`../hilfe/admin/rollen-und-rechte.md`](../hilfe/admin/rollen-und-rechte.md)).
- Impressum, Datenschutzerklärung und Nutzungsbedingungen eintragen
  ([`06-datenschutz-hinweise.md`](06-datenschutz-hinweise.md)).
- Die Zwei-Faktor-Anmeldung für den Admin-Bereich einschalten
  ([`../hilfe/admin/konfiguration.md`](../hilfe/admin/konfiguration.md)).
- HTMLShare anbinden, wenn die Schule es nutzt
  ([`08-htmlshare-anbinden.md`](08-htmlshare-anbinden.md)).
- Updates planen: [`05-updates.md`](05-updates.md).
- Lehrkräfte einladen ([`../hilfe/admin/benutzer.md`](../hilfe/admin/benutzer.md)).

> **Achtung:** `docker compose down -v` löscht die Datenbank, alle Medien und
> alle H5P-Inhalte. Zum Anhalten genügt `docker compose stop`.

## Die `.env` im Überblick

Die Datei `.env.example` erklärt jeden Wert. Hier dieselben Werte mit dem Ort,
an dem die Anleitung mehr dazu sagt. Eine Änderung wirkt erst nach
`sh scripts/deploy.sh --rebuild`.

| Variable | Bedeutung | Vorgabe |
|---|---|---|
| `COMPOSE_PROJECT_NAME` | Präfix für Container, Netze und Volumes; je Instanz auf einem Host ein eigener Name. Auch der Name des Unterordners in `BACKUP_DIR`. | `scormit` |
| `APP_NAME` | Anzeigename, bis der Einrichtungsassistent ihn setzt | `Scormit` |
| `APP_THEME_COLOR` | Akzentfarbe als Hex, bis der Assistent sie setzt | `#0d6efd` |
| `APP_PORT` | Port der App am Host. Dorthin leitet dein Proxy, dort prüft `scripts/deploy.sh` `/healthz`. | `8000` |
| `APP_BIND` | Adresse des Hosts, auf der `APP_PORT` lauscht ([`02-tls-und-proxy.md`](02-tls-und-proxy.md)). Bei A und C ohne Wirkung. | `0.0.0.0` |
| `TRUSTED_PROXIES` | Adressen der Proxys, deren `X-Forwarded-For` und `X-Forwarded-Proto` die App glaubt. Bei A und C ohne Wirkung. | `127.0.0.1` |
| `PUBLIC_BASE_URL` | nur für Stapel ohne Proxy (Tests): ganze Adresse mit Schema und Port für Vorschau- und Download-Links | leer |
| `COMPOSE_FILE` | schaltet Variante A oder C ein | nur `docker-compose.yml` |
| `SCORMIT_HOST` | Hostname der Instanz, Pflicht bei A und C | – |
| `ACME_EMAIL` | Mailadresse für Hinweise von Let's Encrypt, nur A | leer |
| `TLS_CERT_DIR` | Ordner mit `fullchain.pem` und `privkey.pem`, Pflicht bei C | – |
| `POSTGRES_USER`, `POSTGRES_DB` | Benutzer und Name der Datenbank | `scormit` |
| `POSTGRES_PASSWORD` | Passwort der Datenbank. Postgres übernimmt es nur beim allerersten Start. | neu erzeugen |
| `APP_SECRET` | geheimer Wert; mit ihm macht die App IP-Adressen vor dem Speichern unkenntlich | neu erzeugen |
| `ENCRYPTION_KEY` | Schlüssel für verschlüsselte Werte in der Datenbank. Nie ändern, in den Passwort-Manager legen. | neu erzeugen |
| `H5P_SERVICE_TOKEN` | Kennwort zwischen App und H5P-Dienst; ohne Wert bleibt H5P aus ([`09-h5p.md`](09-h5p.md)) | neu erzeugen |
| `BACKUP_DIR` | Zielordner von `scripts/backup.sh` ([`04-backup-und-restore.md`](04-backup-und-restore.md)) | `/srv/backups/scormit` |
| `BACKUP_KEEP_DAYS` | so viele Tage bleiben Sicherungen dort liegen | `14` |
| `LOG_LEVEL` | `DEBUG`, `INFO`, `WARNING` oder `ERROR` | `INFO` |
| `UPDATE_CHANNEL`, `PINNED_VERSION`, `PULL_IMAGES`, `IMAGE_BASE`, `HEALTH_TIMEOUT`, `UPDATE_QUEUE_HOST_DIR` | Einstellungen für Updates ([`05-updates.md`](05-updates.md)) | siehe dort |
| `SCORMIT_APP_IMAGE`, `SCORMIT_H5P_IMAGE`, `APP_TAG` | Name und Marke der lokal gebauten Images; nur ändern, wenn die Namen auf dem Host schon vergeben sind. Mit `PULL_IMAGES=1` setzt `scripts/deploy.sh` sie selbst. | `scormit-app`, `scormit-h5p`, `local` |
