# Scormit — App-Image (Kurs-API, Admin-UI, Editor, Exporter).
# Aufbau übernommen aus HTML-Share (docs/herkunft.md). Die Node-Stufe baut den
# Editor (und ab Stufe 3 den Player); Node läuft nicht zur Laufzeit (ADR 0001).

# --- Stufe 1: Editor bauen ---------------------------------------------------
FROM node:22-slim AS editor
WORKDIR /build/editor
COPY editor/package.json editor/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY schema/ /build/schema/
COPY editor/ ./
RUN npx tsc --noEmit && npx vitest run && npx vite build --outDir /build/out \
    && node scripts/licenses.mjs /build/out/LICENSES.txt \
    && PLAYER_OUT=/build/player node scripts/build-player.mjs

# --- Stufe 2: Laufzeit -------------------------------------------------------
FROM python:3.12-slim

# curl für den Healthcheck, git für den Git-Spiegel der Kursversionen (ADR 0003),
# ffmpeg/ffprobe für Video und Audio (Stufe 9a: prüfen, Metadaten entfernen, umwandeln).
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl git fonts-dejavu-core ffmpeg \
    && rm -rf /var/lib/apt/lists/*

# Keinen Root-Prozess im Container fahren.
RUN groupadd --system app && useradd --system --gid app --create-home app

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/
COPY --from=editor /build/out/ ./app/static/editor/
COPY --from=editor /build/player/ ./app/player_dist/
COPY schema/ ./schema/
# Hilfeseiten und Bilder (services/help.py liest docs/hilfe).
COPY docs/hilfe/ ./docs/hilfe/
COPY alembic.ini docker-entrypoint.sh ./
COPY scripts/ ./scripts/
RUN chmod +x docker-entrypoint.sh scripts/fetch-vendor.sh

# Vendor-Bundle (Bootstrap, Icons, htmx, Alpine) in den Build ziehen — kein CDN zur Laufzeit.
RUN bash scripts/fetch-vendor.sh

# PWA-Platzhalter-Icons, Daten-Verzeichnis für Medien, Exporte, Git-Spiegel.
RUN python app/static/icons/gen.py \
    && mkdir -p /app/data \
    && chown -R app:app /app

ARG GIT_COMMIT=unknown
ARG APP_VERSION=
ENV GIT_COMMIT=$GIT_COMMIT APP_VERSION=$APP_VERSION DATA_DIR=/app/data SCHEMA_DIR=/app/schema
LABEL org.opencontainers.image.source="https://github.com/scormit-de/scormit" \
      org.opencontainers.image.revision=$GIT_COMMIT \
      org.opencontainers.image.version=$APP_VERSION \
      org.opencontainers.image.licenses="AGPL-3.0-or-later"

USER app
EXPOSE 8000
ENTRYPOINT ["./docker-entrypoint.sh"]
