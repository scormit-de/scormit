# Überblick: Scormit selbst betreiben

Scormit ist ein Autorentool für Lehrkräfte. Sie bauen Kurse aus Blöcken:
Texte, Bilder, Videos, Formeln, Fragen und H5P-Aufgaben. Den fertigen Kurs
exportieren sie als SCORM-Paket (ein genormtes ZIP für Lernplattformen) oder
als Offline-HTML. Abgespielt wird der Kurs woanders, in einer Lernplattform
oder in HTMLShare. **Scormit hat keine Konten für Lernende und speichert keine
Daten über sie.**

Diese Anleitung richtet sich an Menschen, die einen Linux-Server mit Docker
betreuen können, aber Scormit noch nie gesehen haben. Sie beschreibt eine
Instanz für eine Schule oder einen Schulverbund.

> Das Projekt kommt ohne Support und ohne Garantie für Wartung. Wer eine
> Instanz betreibt, ist für sie verantwortlich: für Updates, Sicherungen und
> den Datenschutz (siehe [`06-datenschutz-hinweise.md`](06-datenschutz-hinweise.md)).

## Aufbau in zehn Zeilen

1. `app`: die Anwendung (FastAPI). Sie liefert Oberfläche, Editor und API aus,
   baut die Exporte und spielt beim Start neue Datenbank-Versionen ein.
2. `db`: PostgreSQL 16. Nur `app` und `db-backup` erreichen sie.
3. `db-backup`: zieht einmal am Tag eine Sicherung der Datenbank und hält 30 Tage vor.
4. `h5p`: der H5P-Dienst für interaktive Aufgaben. Er hat keine Datenbank und
   keinen Port nach außen; nur die App spricht mit ihm. Siehe [`09-h5p.md`](09-h5p.md).
5. Ein Reverse Proxy macht HTTPS: der eingebaute `caddy` (Variante A oder C)
   oder ein eigener (Variante B), siehe [`02-tls-und-proxy.md`](02-tls-und-proxy.md).
6. Scormit braucht **einen** Hostnamen, etwa `scormit.example.org`.
7. Netze: `internal` (app, db, db-backup), `h5p` (app, h5p), `h5p-egress` (nur
   h5p, ausgehend zum H5P-Hub), bei A und C dazu `edge` (app, caddy).
8. Daten liegen in Docker-Volumes: `db-data`, `db-backups`, `data` (Medien,
   Exporte, Git-Spiegel, Konto-Sicherungen), `h5p-data`, bei A und C `caddy-data`.
9. Was vor dem Start feststehen muss, steht in der `.env`. Alles Weitere stellt
   man im Browser ein (Einrichtungsassistent, Admin-Bereich).
10. Updates laufen über `scripts/deploy.sh`, siehe [`05-updates.md`](05-updates.md).

Mehr zum Aufbau: [`../ARCHITEKTUR.md`](../ARCHITEKTUR.md).

## Was der Server braucht

| | Empfehlung | Anmerkung |
|---|---|---|
| CPU | 2 vCPU | das Umwandeln von Videos kostet Rechenzeit; es läuft immer nur ein Auftrag |
| RAM | 2 GB, besser 4 GB | der H5P-Dienst darf bis 512 MB nehmen |
| Platte | 20 GB plus Medien | Videos und Konto-Sicherungen können groß werden |
| System | Linux mit Docker Engine und Compose-Plugin, dazu `git`, `curl`, `openssl` | für Variante A und C Docker Compose 2.24.4 oder neuer |
| Netz | ein DNS-Eintrag; bei Variante A die Ports 80 und 443 aus dem Internet | |
| Ausgehend | GitHub, Docker Hub, Debian-Pakete und npm zum Bauen; `api.h5p.org` für H5P-Inhaltstypen | |
| Optional | ein Mailkonto (SMTP) | ohne Mail gibt es Einladungslinks zum Kopieren |

Die Zahlen für CPU, RAM und Platte sind Erfahrungswerte, keine gemessenen
Grenzen. Den Platz für Medien bestimmen die Lehrkräfte: Ein Video darf in der
Vorgabe bis 100 MB groß sein, eine Konto-Sicherung bis 500 MB. Beides stellst
du im Admin-Bereich ein. Sicherungen des Servers brauchen noch einmal so viel
Platz, am besten auf einem anderen System (siehe
[`04-backup-und-restore.md`](04-backup-und-restore.md)).

## Was es grob kostet

Eine gemietete VM dieser Größe kostet je nach Anbieter einige Euro bis etwa
fünfzehn Euro im Monat. Dazu kommen die Domain und Speicher für die Sicherung
außer Haus, jeweils meist wenige Euro. Ein vorhandener Server der Schule oder
des Schulträgers tut es auch. Wichtiger als der Preis: Der Anbieter verarbeitet
personenbezogene Daten von Lehrkräften im Auftrag und braucht einen Vertrag
dafür (siehe [`06-datenschutz-hinweise.md`](06-datenschutz-hinweise.md)).

## Die Anleitungen

| Datei | Inhalt |
|---|---|
| [`01-schnellstart.md`](01-schnellstart.md) | in zehn Schritten von der leeren VM zur laufenden Instanz; alle Werte der `.env` |
| [`02-tls-und-proxy.md`](02-tls-und-proxy.md) | HTTPS: eingebauter Caddy, eigener Proxy oder eigene Zertifikate |
| [`03-mail.md`](03-mail.md) | Mailversand einrichten |
| [`04-backup-und-restore.md`](04-backup-und-restore.md) | Sicherung nach 3-2-1 und Wiederherstellung |
| [`05-updates.md`](05-updates.md) | Updates und Rückweg |
| [`06-datenschutz-hinweise.md`](06-datenschutz-hinweise.md) | was Scormit speichert und was der Betreiber klären muss |
| [`07-fehlersuche.md`](07-fehlersuche.md) | typische Fehler und wie man sie findet |
| [`08-htmlshare-anbinden.md`](08-htmlshare-anbinden.md) | Kurse direkt an eine HTMLShare-Instanz senden |
| [`09-h5p.md`](09-h5p.md) | H5P-Dienst und Inhaltstypen |

Die Hilfe für Admins und Lehrkräfte steckt in der App selbst (Menü **?**)
und liegt als Text unter [`../hilfe/`](../hilfe/).
