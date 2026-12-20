#!/usr/bin/env sh
# Bildschirmfotos für die Hilfe (docs/hilfe/bilder) aus einem Wegwerf-Stapel
# mit erfundenen Daten — nie aus einer echten Instanz.
#   dev/doku-screenshots.sh                  alle Bilder
#   dev/doku-screenshots.sh kurs-pruefen     nur Bilder, deren Name so beginnt
# Baut App, H5P-Dienst und Datenbank im aktuellen Docker-Kontext (kann die
# Test-VM sein), startet Playwright lokal mit installiertem Chrome und baut
# danach alles samt Volumes wieder ab. Der Browser erreicht den Stapel unter
# scormit.demo.example.org (Umleitung nur im Aufnahme-Browser), deshalb steht
# in keinem Bild eine echte Adresse. Ablauf: scripts/doku-screenshots/README.md
set -e
cd "$(dirname "$0")/.."
ROOT=$(pwd)
HOST=${DOKU_HOST:-$(sh dev/docker-host.sh)}
PORT=${DOKU_PORT:-18082}
ENV_FILE="$ROOT/dev/.env.doku"
rnd() { python -c "import secrets; print(secrets.token_hex(32))"; }
# DOKU_KEEP=1: Stapel stehen lassen und beim nächsten Lauf wiederverwenden.
if [ -z "$DOKU_KEEP" ] || [ ! -f "$ENV_FILE" ]; then
cat > "$ENV_FILE" <<ENV
COMPOSE_PROJECT_NAME=scormit-doku
APP_PORT=$PORT
APP_TAG=doku
UPDATE_QUEUE_HOST_DIR=/tmp/scormit-doku-update-queue
TRUSTED_PROXIES=127.0.0.1
POSTGRES_USER=scormit
POSTGRES_PASSWORD=$(rnd)
POSTGRES_DB=scormit
APP_SECRET=$(rnd)
ENCRYPTION_KEY=$(rnd)
H5P_SERVICE_TOKEN=$(rnd)
APP_NAME=Scormit
ENV
fi
C="docker compose -p scormit-doku --env-file $ENV_FILE -f $ROOT/docker-compose.yml"
if [ -z "$DOKU_KEEP" ]; then
  trap '$C down -v --remove-orphans >/dev/null 2>&1; rm -f "$ENV_FILE" "$ROOT/dev/.doku-state.json"' EXIT
fi
$C up -d --build app h5p
URL="http://$HOST:$PORT"
i=0
until curl -fsS "$URL/healthz" >/dev/null 2>&1; do
  i=$((i + 1)); [ $i -gt 90 ] && { echo "App antwortet nicht unter $URL"; $C logs app | tail -40; exit 1; }
  sleep 2
done
# IP statt Name: Chrome leitet scormit.demo.example.org darauf um.
IP=$(python -c "import socket,sys; print(socket.gethostbyname(sys.argv[1]))" "$HOST")
export DOKU_COMPOSE="$C"
(cd "$ROOT/editor" && DOKU_TARGET="$IP:$PORT" node ../scripts/doku-screenshots/aufnahmen.mjs "$@")
