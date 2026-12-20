# H5P-Dienst für Scormit (ADR 0002). Kein Port nach außen, keine Datenbank.
FROM node:22-slim

# H5P-Kern- und Editor-Dateien in der Fassung, die @lumieducation/h5p-server
# 10.x festlegt (scripts/install.sh im Lumi-Repo).
ARG H5P_CORE_COMMIT=2aeb0b83fa603e331381b3a6b8bf42c3773ba140
ARG H5P_EDITOR_COMMIT=ab2daa18bd61b19e7f8729e22eec88f3b637a868

WORKDIR /srv
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Abruf über Git statt über GitHub-Archive (die lieferten zeitweise nur 502/504).
# Der Commit ist fest; der Vergleich mit rev-parse bricht ab, falls etwas anderes ankommt.
RUN set -e; \
    for spec in "h5p-php-library ${H5P_CORE_COMMIT} core" "h5p-editor-php-library ${H5P_EDITOR_COMMIT} editor"; do \
      set -- $spec; \
      mkdir -p "h5p/$3"; cd "h5p/$3"; git init -q; \
      for i in 1 2 3 4 5; do git fetch -q --depth 1 "https://github.com/h5p/$1" "$2" && break; sleep 10; done; \
      git checkout -q FETCH_HEAD; \
      test "$(git rev-parse HEAD)" = "$2"; \
      rm -rf .git; cd /srv; \
    done

COPY package.json package-lock.json ./
RUN npm ci --omit=dev --no-audit --no-fund
COPY server.js LICENSE ./

RUN mkdir -p /data && chown node:node /data
USER node
ENV H5P_DATA_DIR=/data NODE_ENV=production
EXPOSE 8080
CMD ["node", "server.js"]
