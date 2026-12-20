# HTTPS und Reverse Proxy

Scormit spricht selbst nur HTTP auf `APP_PORT`. HTTPS macht ein Reverse Proxy
davor: ein Programm, das die Anfragen aus dem Netz annimmt, verschlüsselt und
an die App weiterreicht. Es gibt drei Wege:

| Variante | Proxy | Zertifikate | Dateien |
|---|---|---|---|
| **A** | eingebauter Caddy | holt Caddy selbst bei Let's Encrypt | `docker-compose.caddy.yml`, `deploy/caddy/Caddyfile` |
| **B** | dein eigener (Nginx, Caddy, Nginx Proxy Manager, …) | macht dein Proxy | Beispiele in [`beispiele/`](beispiele/) |
| **C** | eingebauter Caddy | eigene Dateien, etwa vom Schulträger | zusätzlich `docker-compose.tls-dateien.yml`, `deploy/caddy/Caddyfile.dateien` |

Ohne weitere Einstellung gilt B: Die App lauscht auf `APP_PORT` (Vorgabe
`8000`), und du leitest deinen Proxy darauf. A und C schaltest du über
`COMPOSE_FILE` in der `.env` ein. Die Skripte in `scripts/` lesen denselben
Wert.

## Welche Variante?

1. **Läuft auf dem Server schon ein Webserver auf Port 80 oder 443, oder steht
   ein Proxy davor** (Nginx Proxy Manager, Proxy des Schulnetzes, Load
   Balancer des Anbieters)? → **B**.
2. **Bekommst du die Zertifikate als Dateien** (Schulträger, eigene CA,
   Wildcard-Zertifikat aus einem anderen System)? → **C**.
3. **Sonst**, wenn der Server aus dem Internet auf Port 80 und 443 erreichbar
   ist → **A**. Das ist der kürzeste Weg.
4. Ist der Server gar nicht aus dem Internet erreichbar (nur im Schulnetz), kann
   Let's Encrypt kein Zertifikat per HTTP ausstellen. → **C** mit Zertifikaten
   aus deinem Netz, oder **B** mit einem Proxy, der die DNS-Challenge kann.

Für alle Varianten gilt: Der Hostname braucht einen DNS-Eintrag, und das
Zertifikat muss ihn abdecken. Den Hostnamen trägst du außerdem im
Einrichtungsassistenten als **Adresse der App** ein, genau gleich geschrieben.
Er steht dann in Einladungslinks, Mails und in der Anmeldung über IServ.

## Was jeder Proxy tun muss

Das gilt für alle drei Varianten. Bei A und C ist es schon eingerichtet.

1. Den **Host-Header unverändert** weitergeben. `X-Forwarded-Host` wertet die
   App nicht aus.
2. **`X-Forwarded-For`** mit der Adresse des Browsers und
   **`X-Forwarded-Proto`** setzen. Nur dann erkennt die App HTTPS und zählt
   Zugriffsgrenzen (etwa für Anmeldeversuche) je Browser statt für alle
   gemeinsam. Der Proxy soll `X-Forwarded-For` **ersetzen**, nicht ergänzen:
   Das Audit-Log nimmt den ersten Eintrag dieser Kopfzeile.
3. In der `.env` unter **`TRUSTED_PROXIES`** stehen, mit der Adresse, unter der
   die App den Proxy sieht. Mehrere Adressen trennst du mit Komma.
4. **Große Anfragen durchlassen.** Die Grenzen je Art von Datei stehen unter
   Admin → **Einstellungen**, Karte „Funktionen“:

   | Was | Vorgabe | höchstens einstellbar |
   |---|---|---|
   | Bild | 10 MB | 100 MB |
   | Video oder Audio | 100 MB | 500 MB |
   | Konto-Sicherung (beim Einspielen ein Upload) | 500 MB | 5000 MB |

   Die Beispiele erlauben **600 MB** (`client_max_body_size 600m` bei Nginx,
   `request_body` mit `max_size` bei Caddy). Wer in der App mehr erlaubt, hebt
   den Wert im Proxy mit an. Ist er zu klein, bricht der Upload mit `413` ab.
5. **Genug Zeit lassen.** Große Uploads, Exporte und das Einspielen einer
   Konto-Sicherung dauern. Die Beispiele für Nginx setzen `proxy_read_timeout`
   und `proxy_send_timeout` auf 300 Sekunden. Caddy hat von sich aus keine
   solche Grenze.
6. **HSTS setzen** (`Strict-Transport-Security`): Damit merkt sich der Browser,
   dass es die Adresse nur mit HTTPS gibt. Die App setzt den Header selbst
   und markiert ihre Cookies als `Secure`, sobald sie die Anfrage als HTTPS
   erkennt. Das klappt nur, wenn Punkt 2 und `TRUSTED_PROXIES` stimmen; setz
   HSTS deshalb auch im Proxy.
7. **Nicht** setzen: `X-Frame-Options` und `Content-Security-Policy`. Die setzt
   Scormit selbst, je Seite passend; die Vorschau braucht andere Werte als der
   Rest.

Websockets braucht Scormit nicht. Gepuffert werden darf.

## Variante A: eingebauter Caddy mit Let's Encrypt

In die `.env`:

```sh
COMPOSE_FILE=docker-compose.yml:docker-compose.caddy.yml
SCORMIT_HOST=scormit.example.org
ACME_EMAIL=admin@example.org
```

Dann starten oder neu starten mit `sh scripts/deploy.sh --rebuild`, siehe
[Schnellstart](01-schnellstart.md).

Was die Datei ändert:

- Ein Dienst `caddy` (feste Version) nimmt Port 80 und 443 an, leitet http auf
  https um und holt das Zertifikat. Es liegt im Volume `caddy-data`.
- Caddy und die App teilen ein eigenes Netz `edge` mit festen Adressen. Die App
  glaubt Angaben zur Client-Adresse nur von Caddy; `TRUSTED_PROXIES` aus der
  `.env` gilt dann nicht.
- Die App lauscht am Host nur noch auf `127.0.0.1:${APP_PORT}`; `APP_BIND` aus
  der `.env` gilt dann nicht. Dort prüft `scripts/deploy.sh`, ob sie läuft. Von
  außen ist nur Caddy erreichbar.
- Datenbank und H5P-Dienst hängen nicht im Netz `edge`.

Voraussetzungen: Port 80 und 443 sind aus dem Internet offen, der DNS-Eintrag
zeigt auf den Server. Let's Encrypt prüft über Port 80 oder 443, ob der Server
zum Namen gehört.

Das Netz `edge` nutzt das Subnetz `10.250.41.0/24`. Ist es auf dem Host schon
vergeben, ändere in `docker-compose.caddy.yml` das Subnetz und beide Adressen
gemeinsam, am besten in einer eigenen Compose-Datei, die du hinten an
`COMPOSE_FILE` anhängst. Eine Änderung an der mitgelieferten Datei selbst
lehnt `scripts/deploy.sh` beim nächsten Update ab („lokale Änderungen“).

**Wildcard-Zertifikat** (`*.example.org`): Das geht nur über die DNS-Challenge.
Caddy braucht dafür ein Modul für deinen DNS-Anbieter und damit ein eigenes
Image. Das Projekt liefert das nicht mit. Wer es braucht, nimmt Variante B
oder C.

## Variante B: eigener Reverse Proxy

Dein Proxy leitet den Hostnamen an `http://<server>:<APP_PORT>` weiter und
erfüllt die sieben Punkte oben. In der `.env` stellst du zwei Werte ein:

- **`APP_BIND`**: auf welcher Adresse des Hosts die App lauscht. Läuft der
  Proxy auf demselben Host, nimm `127.0.0.1`. Steht er auf einem anderen Host,
  nimm die Adresse des Servers im internen Netz. Mit `0.0.0.0` (Vorgabe) ist
  der Port auf allen Schnittstellen offen; dann muss eine Firewall ihn von
  außen sperren, denn dort spricht die App unverschlüsselt.
- **`TRUSTED_PROXIES`**: die Adresse, unter der die App den Proxy sieht. Bei
  einem Proxy auf einem anderen Host ist das dessen Adresse. Bei einem Proxy
  auf demselben Host ist es meist nicht `127.0.0.1`, sondern die Adresse des
  Docker-Netzes am Host. Welche es ist, zeigt das Protokoll der App (siehe
  „Prüfen“): Die Adresse vorn in der Zeile ist die, die in `TRUSTED_PROXIES`
  gehört, solange der Proxy dort noch nicht eingetragen ist.

Nach einer Änderung:

```sh
sh scripts/deploy.sh --rebuild
```

Beispiele, jeweils mit Kommentaren:

- [`beispiele/caddy-extern.Caddyfile`](beispiele/caddy-extern.Caddyfile): Caddy auf einem anderen Host
- [`beispiele/nginx-extern.conf`](beispiele/nginx-extern.conf): Nginx mit Zertifikaten von certbot
- [`beispiele/npm.md`](beispiele/npm.md): Nginx Proxy Manager

## Variante C: eingebauter Caddy mit eigenen Zertifikaten

Leg das Zertifikat mit der ganzen Kette als `fullchain.pem` und den
Schlüssel als `privkey.pem` in einen Ordner, etwa `/etc/scormit/certs`:

```sh
sudo install -d -m 0755 /etc/scormit/certs
sudo install -m 0644 fullchain.pem /etc/scormit/certs/fullchain.pem
sudo install -m 0600 privkey.pem /etc/scormit/certs/privkey.pem
```

Caddy läuft im Container als root und liest den Schlüssel trotz `0600`. Das
Zertifikat muss den Hostnamen enthalten (als Subject Alternative Name oder
als Wildcard).

In die `.env`:

```sh
COMPOSE_FILE=docker-compose.yml:docker-compose.caddy.yml:docker-compose.tls-dateien.yml
SCORMIT_HOST=scormit.example.org
TLS_CERT_DIR=/etc/scormit/certs
```

Caddy bindet den Ordner nur lesend ein, holt kein Zertifikat und leitet
weiter http auf https um. Nach jeder Verlängerung lädt Caddy die neuen
Dateien mit:

```sh
docker compose exec caddy caddy reload --config /etc/caddy/Caddyfile
```

Am besten hängst du diesen Befehl an das Werkzeug, das die Zertifikate
erneuert. Mit einem eigenen Nginx statt Caddy ist das Variante B; das
Nginx-Beispiel zeigt die Zeilen für Zertifikatsdateien.

## Prüfen

```sh
curl -sI https://scormit.example.org/healthz | grep -iE '^(HTTP|strict-transport)'
```

Erwartet: `HTTP/2 200` und eine Zeile `strict-transport-security`. Fehlt die
zweite, setzt dein Proxy kein HSTS, und die App erkennt die Anfrage nicht als
HTTPS: Dann fehlt `X-Forwarded-Proto` oder `TRUSTED_PROXIES` nennt den Proxy
nicht. In dem Fall bekommen auch die Cookies kein `Secure`.

Ob die App die Adresse des Browsers sieht, zeigt ihr Protokoll. Ruf
`https://scormit.example.org/healthz` im Browser auf und dann auf dem Server:

```sh
docker compose logs --tail 5 app
```

Erwartet: In der Zeile mit `GET /healthz` steht vorn die Adresse deines
Browsers (bzw. deines Internetanschlusses), nicht die des Proxys. Steht dort
der Proxy, fehlt er in `TRUSTED_PROXIES` oder setzt `X-Forwarded-For` nicht.
Die Zeilen mit `127.0.0.1` stammen von der Prüfung im Container selbst.

Was geprüft ist und was nicht: Die Compose-Dateien für A und C sind mit
`docker compose config` geprüft (siehe `deploy/tests/test_compose_varianten.py`),
die drei Caddyfiles mit `caddy validate` (Caddy 2.11.9).
Nicht am laufenden System geprüft sind bisher der eingebaute Caddy mit einem
echten Zertifikat von Let's Encrypt, die Beispiele für Nginx und den Nginx
Proxy Manager und die DNS-Challenge.
