# Fehlersuche

Erst eingrenzen, dann suchen. Alle Befehle laufen im Verzeichnis der
Installation (`/opt/scormit`).

```sh
docker compose ps                       # laufen alle Dienste, ist app (healthy)?
curl -fsS http://127.0.0.1:8000/healthz # antwortet die App am Proxy vorbei?
docker compose logs --tail 80 app       # was meldet die App?
```

Antwortet `/healthz` mit `"status":"ok"`, läuft die App. Dann liegt der
Fehler bei DNS, Zertifikat oder Proxy. Statt `8000` gilt dein `APP_PORT`, und
statt `127.0.0.1` die Adresse aus `APP_BIND`, wenn du dort eine bestimmte
eingetragen hast.

Fehler, die man in der Oberfläche sieht (Anmeldung, IServ, Mail, H5P,
HTMLShare, Video), beschreibt die Hilfe
[`../hilfe/admin/fehlersuche.md`](../hilfe/admin/fehlersuche.md).

## Start

| Wenn … | dann … |
|---|---|
| `docker compose` einen Fehler zu `!override` meldet | ist Compose zu alt. `docker compose version` muss 2.24.4 oder neuer zeigen. |
| Compose meldet `SCORMIT_HOST fehlt in der .env (Variante A)` oder `TLS_CERT_DIR fehlt …` | fehlt der genannte Wert in der `.env`, siehe [`02-tls-und-proxy.md`](02-tls-und-proxy.md). |
| ein Skript meldet „Keine .env im …“ | rufst du es nicht im Verzeichnis der Installation auf, oder die `.env` fehlt noch (Schnellstart, Schritt 4). |
| `app` immer neu startet oder `(unhealthy)` bleibt | steht der Grund im Protokoll der App. Häufig: `APP_SECRET` oder `ENCRYPTION_KEY` fehlt oder ist zu kurz, oder die Datenbank lehnt die Anmeldung ab (nächste Zeile). |
| im Protokoll `password authentication failed` steht | wurde `POSTGRES_PASSWORD` nach dem ersten Start geändert. Postgres übernimmt das Passwort nur beim allerersten Start. Alten Wert zurück in die `.env`, oder das Passwort in der Datenbank ändern (`ALTER USER`). |
| `scripts/deploy.sh` mit `permission denied … docker.sock` abbricht | ist dein Benutzer nicht in der Gruppe `docker` (Schnellstart, Schritt 1), oder du hast dich danach nicht neu angemeldet. |
| `scripts/deploy.sh` mit `Abgelehnt: …` endet | steht der Grund in der Zeile; nichts wurde geändert. Siehe [`05-updates.md`](05-updates.md). |
| `scripts/deploy.sh` „lokale Änderungen im Stack-Verzeichnis“ meldet | hast du eine mitgelieferte Datei geändert. `git status` zeigt, welche; `git diff` zeigt, was. Eigene Anpassungen gehören in die `.env` oder in eine eigene, neue Datei. |
| der Bau abbricht | fehlt meist der Weg ins Netz (GitHub, Docker Hub, Debian-Pakete, npm) oder Platz auf der Platte. Die Meldung steht über der letzten Zeile. |
| `h5p` nicht startet, die App aber schon | `docker compose logs --tail 50 h5p`. Die App läuft ohne H5P-Dienst weiter, nur ohne H5P-Inhalte. Siehe [`09-h5p.md`](09-h5p.md). |

## DNS

```sh
getent hosts scormit.example.org
```

Der Name muss auf die öffentliche Adresse des Servers (A, C) oder des Proxys
(B) zeigen. Ein neuer Eintrag braucht je nach Anbieter Minuten bis Stunden.

## Zertifikat (Variante A und C)

```sh
docker compose logs --tail 100 caddy | grep -iE 'error|challenge|certificate'
```

| Meldung von Caddy | Ursache |
|---|---|
| `NXDOMAIN`, `no valid A records` | DNS-Eintrag fehlt oder gilt noch nicht |
| `Timeout during connect`, `connection refused` | Port 80 oder 443 ist von außen zu (Firewall des Servers oder des Anbieters) |
| `rateLimited`, `too many certificates` | zu viele Versuche; Let's Encrypt sperrt für einige Zeit. Fehler beheben und warten, nicht ständig neu starten |
| `loading certificates: open /certs/…` (C) | Datei fehlt oder heißt anders: `fullchain.pem` und `privkey.pem` in `TLS_CERT_DIR` |
| `certificate is valid for …, not …` im Browser (C) | das Zertifikat deckt den Hostnamen nicht ab |

Von einem Rechner außerhalb prüfen, ob Port 80 ankommt:

```sh
curl -sI http://scormit.example.org/ | head -1
```

Erwartet: `HTTP/1.1 308 Permanent Redirect` (Caddy leitet auf https um).

## Ports

```sh
sudo ss -ltnp | grep -E ':(80|443|8000) '
```

Meldet Compose `port is already allocated` oder `address already in use`,
belegt schon ein anderes Programm den Port, oft ein Webserver aus dem
System (`apache2`, `nginx`). Dann diesen beenden, einen anderen `APP_PORT`
wählen oder Variante B nehmen.

Meldet Docker beim Start von Variante A `Pool overlaps with other one on this
address space`, ist das Subnetz des Netzes `edge` schon vergeben, siehe
[`02-tls-und-proxy.md`](02-tls-und-proxy.md), Variante A.

## Falsche Adresse

| Wenn … | dann … |
|---|---|
| Links in Einladungen oder Mails ins Leere führen | stimmt die **Adresse der App** nicht (Admin → **Einstellungen**, Karte „Branding & Adresse“). |
| beim Speichern der Adresse „Adresse weicht ab.“ steht | rufst du die App gerade unter einem anderen Namen auf, etwa per IP. Prüfe den Namen und bestätige nur, wenn er stimmt. |
| die Anmeldung über IServ mit einer Fehlermeldung zur Weiterleitung endet | passt die Weiterleitungs-URI in IServ nicht zur Adresse der App ([`../hilfe/admin/konfiguration.md`](../hilfe/admin/konfiguration.md)). |

## Proxy und `TRUSTED_PROXIES`

Anzeichen: Die Sperre nach zu vielen Anmeldeversuchen trifft alle
gleichzeitig, oder im Protokoll der App steht bei jedem Aufruf dieselbe
Adresse.

```sh
docker compose logs --tail 5 app
```

Steht im Protokoll die Adresse des Proxys statt die des Browsers, steht der
Proxy nicht in `TRUSTED_PROXIES` oder setzt `X-Forwarded-For` und
`X-Forwarded-Proto` nicht. Bei Variante A und C setzt die Compose-Datei den
Wert selbst. Nach einer Änderung: `sh scripts/deploy.sh --rebuild`.

| Wenn … | dann … |
|---|---|
| große Videos oder Konto-Sicherungen beim Hochladen mit `413` abbrechen | ist im Proxy `client_max_body_size` (oder das Gegenstück) zu klein. Es muss zu den Grenzen unter Admin → **Einstellungen**, Karte „Funktionen“ passen. |
| lange Uploads oder Exporte mit `504` abbrechen | ist die Zeitgrenze im Proxy zu kurz (`proxy_read_timeout`, `proxy_send_timeout`). |
| die Vorschau oder der H5P-Editor leer bleiben | setzt der Proxy womöglich eigene Kopfzeilen `X-Frame-Options` oder `Content-Security-Policy`. Entferne sie; Scormit setzt sie selbst. |
| `scripts/deploy.sh` nach dem Start nicht auf `/healthz` kommt, die App aber läuft | lauscht die App auf einer anderen Adresse, als das Skript fragt. Es fragt die Adresse aus `APP_BIND`, bei `0.0.0.0` und bei Variante A und C `127.0.0.1`. |

## Mail

| Wenn … | dann … |
|---|---|
| die Testmail mit Zeitüberschreitung scheitert | blockiert eine Firewall den Port, oft Port 25 beim Anbieter des Servers. 587 oder 465 nehmen. |
| `authentication failed` kommt | Benutzer oder Passwort falsch, oder der Anbieter verlangt ein App-Passwort. |
| `certificate verify failed` oder `wrong version number` kommt | passt die Verschlüsselung nicht zum Port: 587 mit STARTTLS, 465 mit SSL/TLS. |
| die Testmail ankommt, Einladungen aber im Spam landen | fehlen SPF oder DKIM für die Domain des Absenders. |

Mehr in [`03-mail.md`](03-mail.md).

## Speicher

```sh
df -h /
docker system df
```

Ist die Platte voll, fallen zuerst Uploads, Exporte und Sicherungen aus.
Platz schaffen:

```sh
docker image prune -f      # alte Images nach Updates
docker builder prune -f    # Zwischenstände vom Bauen
```

Was in den Volumes und im Sicherungsordner liegt:

```sh
docker compose exec app du -sh /app/data
docker compose exec db-backup du -sh /backups
du -sh /srv/backups/scormit
```

Den meisten Platz brauchen Videos und Konto-Sicherungen. Die Grenzen dafür
stehen unter Admin → **Einstellungen**, Karte „Funktionen“.

## Sicherung und Rechte

| Wenn … | dann … |
|---|---|
| `scripts/backup.sh` mit `Permission denied` scheitert | gehört `BACKUP_DIR` nicht dem Benutzer, der das Skript aufruft. |
| `scripts/backup.sh` „Sicherung der Datenbank gescheitert“ meldet | läuft der Dienst `db` nicht, oder die Platte ist voll. Das Skript lässt dann keine halbe Sicherung liegen. |
| nach einer Wiederherstellung Mail, IServ oder HTMLShare nicht mehr gehen | ist `ENCRYPTION_KEY` in der `.env` ein anderer als beim Sichern. Den alten Wert eintragen oder die Geheimnisse im Admin-Bereich neu eingeben. |
| Caddy den Schlüssel in `TLS_CERT_DIR` nicht lesen kann | liegen die Dateien auf einem Dateisystem, das der Docker-Daemon nicht einbinden darf, oder ein Sicherheitsmodul (SELinux, AppArmor) verhindert es. `docker compose logs caddy` nennt die Datei. |

## Wenn nichts davon passt

Sammle Version (`curl -fsS http://127.0.0.1:8000/healthz`), die Ausgabe von
`docker compose ps` und die letzten 80 Zeilen des Protokolls, ohne
Passwörter, Tokens und Adressen von Personen. Damit kannst du im Projekt
ein Issue öffnen. Sicherheitslücken gehören nicht in ein Issue, siehe
`SECURITY.md`.
