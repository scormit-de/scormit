---
titel: Installation
rolle: admin
routen: ["/setup"]
nur_superadmin: true
stand: 2026-12-20
---

Diese Seite beschreibt in Kürze, wie du Scormit auf einem eigenen Server einrichtest. Du brauchst dafür Zugang zur Kommandozeile des Servers. Für die tägliche Arbeit in der App ist das nicht nötig.

Die ausführliche Anleitung mit allen Varianten, Beispielen für den Proxy, Sicherung außer Haus und Fehlersuche liegt im Repository unter `docs/selfhosting/`: <https://github.com/scormit-de/scormit/tree/main/docs/selfhosting>. Fang dort mit `01-schnellstart.md` an.

> **Begriffe.** *Docker* führt Programme in abgeschotteten Paketen (Containern) aus. *Docker Compose* startet mehrere solcher Container zusammen. Ein *Reverse Proxy* nimmt die Anfragen aus dem Internet entgegen, kümmert sich um das HTTPS-Zertifikat und leitet sie an Scormit weiter.

## Was Scormit braucht

- Einen Linux-Server oder eine VM mit **Docker** und dem **Compose-Plugin**, dazu `git`, `curl` und `openssl`.
- Rund 2 GB Arbeitsspeicher und genug Platz für Bilder, Videos und Sicherungen (Videos können groß werden).
- Einen Hostnamen für deine Instanz, z. B. `scormit.example.org`, und HTTPS dafür (siehe Schritt 3).
- Ausgehenden Internetzugang für den Bau (GitHub, Docker Hub, Debian-Pakete, npm) und für den H5P-Dienst zu `api.h5p.org` (Inhaltstypen installieren).

Scormit besteht aus drei Containern: der **App** (Oberfläche, Editor, Export), dem **H5P-Dienst** (interaktive H5P-Inhalte, ohne eigenen Zugang von außen) und der **Datenbank** (PostgreSQL). Dazu kommt ein kleiner Container, der die Datenbank täglich sichert.

## Schritt 1: Code holen und `.env` anlegen

```sh
sudo install -d -o "$USER" /opt/scormit /srv/backups/scormit
git clone --branch v0.11.0 https://github.com/scormit-de/scormit.git /opt/scormit
cd /opt/scormit
cp .env.example .env
chmod 600 .env
for key in POSTGRES_PASSWORD APP_SECRET ENCRYPTION_KEY H5P_SERVICE_TOKEN; do
  sed -i "s/^$key=.*/$key=$(openssl rand -hex 32)/" .env
done
```

- Die erste Zeile legt die Ordner für die Installation und für die Sicherungen an.
- `git clone` lädt Scormit in den Ordner `/opt/scormit`. Nimm statt `v0.11.0` die neueste Version von der Release-Seite des Projekts.
- Die übrigen Zeilen legen die Datei `.env` an und füllen sie mit frisch erzeugten Geheimnissen.

Öffne danach die `.env`. Jeder Wert ist dort erklärt. Prüfe vor allem `APP_PORT` (Port, auf dem ein Proxy die App erreicht) und `BACKUP_DIR` (Ordner für die Sicherungen).

> **Wichtig:** Leg eine Kopie der `.env` an einem sicheren Ort ab, z. B. im Passwortmanager. Ohne `ENCRYPTION_KEY` lassen sich verschlüsselte Einstellungen (Mail-Passwort, IServ, HTML-Share-Schlüssel, Zwei-Faktor-Anmeldung) nach einer Wiederherstellung nicht mehr lesen.

## Schritt 2: HTTPS wählen

Scormit spricht selbst nur HTTP. HTTPS macht ein Reverse Proxy davor. Es gibt drei Wege:

| Variante | Für wen | Was du einträgst |
|---|---|---|
| **A: eingebauter Caddy mit Let's Encrypt** | Der Server ist aus dem Internet auf Port 80 und 443 erreichbar, und dort läuft noch kein Webserver. Der kürzeste Weg. | in der `.env`: `COMPOSE_FILE=docker-compose.yml:docker-compose.caddy.yml` und `SCORMIT_HOST=scormit.example.org` |
| **B: eigener Reverse Proxy** | Es gibt schon einen Proxy (Nginx, Caddy, Nginx Proxy Manager, Proxy des Schulnetzes). | im Proxy: Weiterleitung auf `APP_PORT`; in der `.env`: `TRUSTED_PROXIES` mit der Adresse des Proxys |
| **C: eingebauter Caddy mit eigenen Zertifikaten** | Du bekommst die Zertifikate als Dateien, etwa vom Schulträger. | wie A, dazu `docker-compose.tls-dateien.yml` in `COMPOSE_FILE` und `TLS_CERT_DIR` |

Bei Variante B muss dein Proxy große Dateien durchlassen (H5P-Pakete, Videos, Konto-Sicherungen) und ihnen Zeit geben. Für Nginx und den Nginx Proxy Manager sind das diese Zeilen:

```nginx
client_max_body_size 600m;
proxy_read_timeout 300s;
proxy_send_timeout 300s;
```

`client_max_body_size` muss mindestens so groß sein wie die größte erlaubte Datei unter Admin → Einstellungen (Vorgabe für Konto-Sicherungen: 500 MB). Schalte im Proxy „Force SSL“ und HSTS ein. Setz dort **keine** eigenen Kopfzeilen für `X-Frame-Options` oder `Content-Security-Policy`: Scormit setzt sie selbst, je Seite passend.

Alle Einzelheiten und fertige Beispiele stehen in `docs/selfhosting/02-tls-und-proxy.md`.

## Schritt 3: Starten

```sh
sh scripts/deploy.sh --rebuild
```

Der Befehl baut die Container und startet sie. Beim ersten Mal dauert das einige Minuten. Die letzte Zeile beginnt dann mit `[deploy] RESULT state=succeeded`.

## Schritt 4: Einrichtungsassistent

Öffne die Adresse im Browser. Beim ersten Aufruf startet der **Einrichtungsassistent**:

1. **Willkommen!** – Überblick, weiter mit **Los geht's**.
2. **Superadmin-Konto**: Vorname, Nachname, **E-Mail (Login)** und ein starkes Passwort (mindestens 10 Zeichen). Dieses Konto ist auch dein Notzugang, falls die IServ-Anmeldung einmal ausfällt.
3. **Adresse & Branding**: **Adresse der App** (ohne `https://`, z. B. `scormit.example.org`), **App-Name (Anzeige)** und **Akzentfarbe**. Weicht die Adresse von der ab, mit der du gerade im Browser bist, steht dort „Adresse weicht ab.“ – prüfe sie und bestätige mit **Adresse stimmt, trotzdem speichern**.
4. **SMTP — Mailversand**: Zugangsdaten deines Mailservers für Einladungen, Passwort-Links und Erinnerungen. **Testen & speichern** schickt eine Test-Mail. Du kannst den Schritt **überspringen** und später unter [Konfiguration](konfiguration.md) nachtragen; bis dahin zeigt Scormit Einladungslinks zum Kopieren an.
5. **Zusammenfassung** – **Einrichtung abschließen**.
6. **Einrichtung abgeschlossen** – **Zum Dashboard**.

## Schritt 5: Nach der Einrichtung

1. Unter Admin → **Einstellungen** die Anbindungen einrichten: IServ, HTML-Share, Exportformate, Grenzen für Dateien (siehe [Konfiguration](konfiguration.md)).
2. Unter Admin → **H5P-Inhaltstypen** die freigegebenen Typen installieren (siehe [H5P-Inhaltstypen](h5p-inhaltstypen.md)).
3. Die tägliche [Server-Sicherung](backup-und-update.md) einrichten.
4. Prüfen: `https://scormit.example.org/healthz` zeigt `{"status":"ok", …}`. Als Lehrkraft einen Kurs anlegen, ein Bild hochladen, die Vorschau öffnen und einen SCORM-Export herunterladen.
