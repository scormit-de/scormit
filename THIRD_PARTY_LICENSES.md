# Bibliotheken anderer Projekte

Scormit selbst steht unter der Lizenz in [`LICENSE`](LICENSE). Es bringt
Bibliotheken anderer Projekte mit, die unter eigenen, freien Lizenzen stehen.

## In der Oberfläche

Diese Dateien sind nicht im Repo. `scripts/fetch-vendor.sh` lädt sie in genau
diesen Versionen nach `app/static/vendor/`, beim Bauen des Images von selbst,
und legt die Lizenztexte daneben nach `app/static/vendor/licenses/`. Jede
Instanz liefert sie unter `/static/vendor/licenses/` mit aus.

| Bibliothek | Version | Lizenz | Lizenztext | Projekt |
|---|---|---|---|---|
| Bootstrap | 5.3.3 | MIT | `bootstrap.txt` | <https://getbootstrap.com> |
| Bootstrap Icons | 1.11.3 | MIT | `bootstrap-icons.txt` | <https://icons.getbootstrap.com> |
| htmx | 2.0.3 | 0BSD | `htmx.txt` | <https://htmx.org> |
| Alpine.js | 3.14.1 | MIT | `alpine.txt` | <https://alpinejs.dev> |

## Im Editor und im Player

Der Editor (React) und der Player, der in jedem exportierten Kurs steckt,
werden aus `editor/` gebaut. Die Versionen stehen in `editor/package.json` und
`editor/package-lock.json`. Der Build schreibt die Lizenztexte aller
gebündelten Pakete in eine Datei `LICENSES.txt` (`editor/scripts/licenses.mjs`):

- im Image unter `/static/editor/LICENSES.txt`,
- in **jedem exportierten Paket** (SCORM 1.2, SCORM 2004, Offline-HTML) als
  `LICENSES.txt` neben `index.html`.

| Bibliothek | Lizenz | Wofür | Projekt |
|---|---|---|---|
| React, React DOM | MIT | Editor und Player | <https://react.dev> |
| dnd-kit | MIT | Blöcke verschieben | <https://dndkit.com> |
| Tiptap, ProseMirror | MIT | Textblöcke | <https://tiptap.dev> |
| Ajv | MIT | Kurs gegen `schema/` prüfen | <https://ajv.js.org> |
| KaTeX | MIT | Formeln | <https://katex.org> |
| scorm-again | MIT | SCORM-Schnittstelle in der Vorschau | <https://github.com/jcputney/scorm-again> |
| h5p-standalone | MIT | H5P-Aufgaben im exportierten Kurs | <https://github.com/tunapanda/h5p-standalone> |
| Atkinson Hyperlegible, Open Sans, Andika (über Fontsource) | SIL OFL 1.1 | Schriften im Kurs | <https://fontsource.org> |

Die weiteren Pakete, die diese Bibliotheken mitbringen, stehen mit ihren
Lizenztexten in `LICENSES.txt`. Alle stehen unter MIT, BSD-3-Clause, 0BSD oder
SIL OFL 1.1.

## Im H5P-Dienst

Der H5P-Dienst (`h5p-service/`) läuft als eigener Prozess in einem eigenen
Container und steht unter der **GPL-3.0-or-later** (`h5p-service/LICENSE`),
der Rest von Scormit unter der AGPL-3.0-or-later (`LICENSE`).

| Bibliothek | Lizenz | Projekt |
|---|---|---|
| @lumieducation/h5p-server, @lumieducation/h5p-express | GPL-3.0-or-later | <https://github.com/Lumieducation/H5P-Nodejs-library> |
| Express | MIT | <https://expressjs.com> |
| H5P-Kern (`h5p-php-library`) und H5P-Editor (`h5p-editor-php-library`), feste Commits in `h5p-service/Dockerfile` | GPL-3.0 | <https://h5p.org> |

Die weiteren npm-Pakete des Dienstes stehen in
`h5p-service/package-lock.json`; ihre Lizenztexte liegen im Image bei den
Paketen (`/srv/node_modules/<paket>/`).

**H5P-Inhaltstypen** (etwa Multiple Choice oder Drag and Drop) gehören nicht
zu Scormit. Ein Admin lädt sie im Betrieb vom H5P-Hub; jede Bibliothek bringt
ihre eigene Lizenz mit (meist MIT). Sie stecken dann auch in exportierten
Kursen, die solche Aufgaben enthalten.

## Im Server

Die Python-Pakete aus `requirements.txt` installiert `pip` beim Bauen des
Images; ihre Lizenztexte liegen im Image bei den Paketen
(`…/site-packages/<paket>.dist-info/`).

| Lizenz | Pakete |
|---|---|
| MIT | FastAPI, Pydantic, pydantic-settings, SQLAlchemy, Alembic, argon2-cffi, PyJWT, slowapi, APScheduler, fastapi-mail, jsonschema, markdown-it-py |
| BSD | Uvicorn, Jinja2, httpx, qrcode |
| Apache-2.0 | python-multipart, cryptography (wahlweise BSD) |
| MIT-CMU (HPND) | Pillow |
| PSF-2.0 | defusedxml |
| LGPL-3.0 | psycopg |

Die Images beruhen auf `python:3.12-slim` (App, mit `ffmpeg` und `git` aus
Debian), `node:22-slim` (H5P-Dienst) und `postgres:16-alpine` (Datenbank). Für
deren Inhalte gelten die Lizenzen dieser Projekte. `ffmpeg` wird als eigenes
Programm aufgerufen, nicht eingebunden.
