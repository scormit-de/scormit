# Scormit

Ein Open-Source-Autorentool für den Schulalltag. Lehrkräfte bauen Kurse aus
Blöcken: Texte, Bilder, Videos, Formeln, Fragen und H5P-Aufgaben. Das geht am
Rechner und am Handy. Den fertigen Kurs exportieren sie als SCORM-Paket (ein
genormtes ZIP für Lernplattformen) oder als Offline-HTML.

Scormit ist **nur** das Werkzeug zum Bauen. Abgespielt wird der Kurs woanders:
in einer Lernplattform oder in HTMLShare. Scormit hat keine Konten für
Lernende und speichert keine Daten über sie.

Eine Schule oder ein Schulträger betreibt Scormit selbst, auf einem eigenen
oder gemieteten Server mit Docker.

![Editor mit Kurstitel, Knöpfen für Vorschau, Prüfen und Kursmenü sowie zwei Lektionen mit mehreren Blöcken](docs/hilfe/bilder/lehrkraefte/lektionen-und-bloecke-1.png)

> **Ohne Support und ohne Garantie für Wartung.** Das Projekt bietet kein
> Hosting an und betreut keine Instanzen. Wer Scormit betreibt, ist dafür
> verantwortlich: für Updates, Sicherungen und den Datenschutz.

## Was es kann

**Für Lehrkräfte**

- Kurse aus Lektionen und Blöcken: Text, Bild mit Alternativtext, Video und
  Audio mit Untertiteln und Transkript, Formeln, Akkordeon
- Aufgaben mit Punkten: Auswahlfrage, Lückentext, Zuordnen, Reihenfolge; dazu
  H5P-Inhalte wie Drag and Drop oder interaktive Videos
- „Kurs prüfen“ findet Fehler und Hürden für die Barrierefreiheit; die
  Vorschau zeigt den Kurs so, wie ihn die Klasse sieht
- Export als SCORM 1.2, SCORM 2004 oder Offline-HTML; die Pakete laufen ohne
  Netz und laden nichts von fremden Servern
- Versionen mit Rückweg, Kurse kopieren, Papierkorb, Mitarbeit von
  Kolleg:innen mit Rollen je Kurs
- Sicherung der eigenen Kurse in einer Datei, zum Wiedereinspielen
- KI-Assistenten können auf Wunsch Kurse bauen, prüfen und exportieren (MCP)

**Für Admins**

- Einrichtungsassistent im Browser, Einladungen, Rollen und Rechte
- Anmeldung über IServ, Zwei-Faktor-Anmeldung für den Admin-Bereich
- Freigabeliste für H5P-Inhaltstypen, Grenzen für Dateien, Audit-Log,
  Nutzungsbedingungen, Wartungs-Banner
- Updates mit Versionsnummer, Sicherung vorher und Rückweg; auf Wunsch per
  Klick im Admin-Bereich oder nachts von selbst
- Hilfe für Lehrkräfte und Admins in der App

**Technik**

- FastAPI, PostgreSQL 16, React-Editor (als PWA am Handy nutzbar), Bootstrap,
  ein abgeschotteter H5P-Dienst; alles in Docker Compose
- ein Hostname genügt; die Vorschau läuft abgeschottet von der Anmeldung
- was die Oberfläche kann, geht auch über die REST-API (`/docs` in jeder
  Instanz); Rechte der Tokens und die wenigen Ausnahmen:
  [docs/api-scopes.md](docs/api-scopes.md)
- Werkzeuge für KI-Assistenten: [docs/mcp-werkzeuge.md](docs/mcp-werkzeuge.md)

## Scormit und HTMLShare

[HTMLShare](https://github.com/htmlshare-de/htmlshare) ist das
Schwesterprojekt: Dort laden Lehrkräfte HTML-Seiten und SCORM-Pakete hoch,
geben sie mit einem Link an die Klasse und sehen die Ergebnisse. Scormit baut
die Kurse, HTMLShare spielt sie ab. Beide laufen unabhängig voneinander.

Wer beide betreibt, kann sie verbinden: Dann schickt eine Lehrkraft den
exportierten Kurs mit einem Klick in ihr HTMLShare-Konto. Wie das geht, steht
in [HTMLShare anbinden](docs/selfhosting/08-htmlshare-anbinden.md). Ohne
HTMLShare lädt man das SCORM-Paket in jede Lernplattform, die SCORM abspielt.

## Selbst betreiben

Du brauchst einen Linux-Server mit Docker, einen DNS-Eintrag und etwa eine
Stunde. Los geht es mit dem [Schnellstart](docs/selfhosting/01-schnellstart.md).

| Anleitung | |
|---|---|
| [Überblick](docs/selfhosting/00-ueberblick.md) | Aufbau, was der Server braucht, Kosten |
| [Schnellstart](docs/selfhosting/01-schnellstart.md) | von der leeren VM zur laufenden Instanz |
| [HTTPS und Proxy](docs/selfhosting/02-tls-und-proxy.md) | eingebauter Caddy, eigener Proxy oder eigene Zertifikate |
| [Mail](docs/selfhosting/03-mail.md) | Mailversand einrichten |
| [Sicherung](docs/selfhosting/04-backup-und-restore.md) | 3-2-1 und Wiederherstellung |
| [Updates](docs/selfhosting/05-updates.md) | Versionen, Zwischenstopps, Rückweg |
| [Datenschutz](docs/selfhosting/06-datenschutz-hinweise.md) | was Scormit speichert und was der Betreiber klären muss |
| [Fehlersuche](docs/selfhosting/07-fehlersuche.md) | typische Fehler mit Diagnose |
| [HTMLShare anbinden](docs/selfhosting/08-htmlshare-anbinden.md) | Kurse direkt an HTMLShare senden |
| [H5P](docs/selfhosting/09-h5p.md) | H5P-Dienst und Inhaltstypen |

Die Hilfe für Lehrkräfte und Admins steckt in der App (Menü **?**) und liegt
unter [`docs/hilfe/`](docs/hilfe/), etwa
[Schnellstart für Lehrkräfte](docs/hilfe/lehrkraefte/schnellstart.md) oder
[Konfiguration](docs/hilfe/admin/konfiguration.md).

## Mitmachen

Fehler melden, Ideen vorschlagen, Code beitragen: siehe
[CONTRIBUTING.md](CONTRIBUTING.md). Sicherheitslücken bitte nicht als
öffentliches Issue, sondern wie in [SECURITY.md](SECURITY.md) beschrieben.
Für alle Beiträge gilt der [Verhaltenskodex](CODE_OF_CONDUCT.md).

Wie die Teile zusammenspielen: [docs/ARCHITEKTUR.md](docs/ARCHITEKTUR.md),
Entscheidungen in [docs/adr/](docs/adr/). Was sich von Version zu Version
ändert: [CHANGELOG.md](CHANGELOG.md).

## Lizenz und Name

Scormit steht unter der Lizenz in [LICENSE](LICENSE): GNU Affero General
Public License, Version 3 oder später (AGPL-3.0-or-later). Wer Scormit
verändert und anderen als Dienst anbietet, muss ihnen den geänderten
Quelltext zugänglich machen.

Der H5P-Dienst (`h5p-service/`) ist ein eigenes Programm und steht unter der
GNU General Public License, Version 3 oder später (GPL-3.0-or-later), siehe
[h5p-service/LICENSE](h5p-service/LICENSE).

Mitgelieferte Bibliotheken und ihre Lizenzen:
[THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md). Zum Namen „Scormit“:
[TRADEMARK.md](TRADEMARK.md).
