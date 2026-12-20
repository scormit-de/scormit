# Variante B mit Nginx Proxy Manager

Nginx Proxy Manager (NPM) ist eine Weboberfläche für Nginx und holt die
Zertifikate selbst bei Let's Encrypt. Scormit braucht dort **einen
Proxy-Host** mit einem Hostnamen.

Die Pflichtangaben für jeden Proxy stehen in
[`../02-tls-und-proxy.md`](../02-tls-und-proxy.md).

## Proxy-Host anlegen

Unter **Hosts → Proxy Hosts → Add Proxy Host**:

| Reiter | Feld | Wert |
|---|---|---|
| Details | Domain Names | `scormit.example.org` |
| Details | Scheme | `http` |
| Details | Forward Hostname / IP | Adresse des Hosts mit dem Scormit-Stapel |
| Details | Forward Port | `APP_PORT` aus der `.env` (Vorgabe `8000`) |
| Details | Websockets Support | aus (Scormit braucht keine) |
| SSL | SSL Certificate | „Request a new SSL Certificate“ |
| SSL | Force SSL | an |
| SSL | HTTP/2 Support | an |
| SSL | HSTS Enabled | an (Scormit setzt HSTS auch selbst, sobald es die Anfrage als HTTPS erkennt) |

Im Reiter **Advanced** (Custom Nginx Configuration):

```nginx
client_max_body_size 600m;
proxy_read_timeout 300s;
proxy_send_timeout 300s;
```

`client_max_body_size` muss mindestens so groß sein wie die größte Grenze
unter Admin → **Einstellungen**, Karte „Funktionen“. Die Vorgaben dort: Bilder
10 MB, Video und Audio 100 MB, Konto-Sicherung 500 MB.

NPM gibt den Host-Header von sich aus unverändert weiter und setzt
`X-Forwarded-For` und `X-Forwarded-Proto`. Trag **keine** eigenen Kopfzeilen
für `X-Frame-Options` oder `Content-Security-Policy` ein: Scormit setzt sie
selbst, je Seite passend.

## In der `.env` des Stapels

```sh
# Adresse, unter der die App den NPM sieht (meist die IP des NPM-Hosts)
TRUSTED_PROXIES=192.0.2.20
# Adresse des Hosts, auf der die App für den NPM erreichbar ist
APP_BIND=192.0.2.10
```

Danach neu starten: `sh scripts/deploy.sh --rebuild`.

## Prüfen

- `https://scormit.example.org/healthz` meldet `"status":"ok"`.
- `docker compose logs --tail 5 app` zeigt nach einem Aufruf vorn die Adresse
  des Browsers, nicht die des NPM. Steht dort die NPM-Adresse, stimmt
  `TRUSTED_PROXIES` nicht.
- Als Lehrkraft ein größeres Video hochladen. Bricht es mit `413`
  ab, fehlt `client_max_body_size` im Reiter **Advanced**.
