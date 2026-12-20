#!/usr/bin/env sh
# E2E-Tests des Editors (Stufe 2b) gegen einen Wegwerf-Stapel.
#   dev/e2e.sh                 alle E2E-Tests
#   dev/e2e.sh -g Konflikt     Playwright-Argumente durchreichen
# Baut App-Image und Datenbank im aktuellen Docker-Kontext (kann die Test-VM
# sein), startet Playwright lokal mit installiertem Chrome (SCORMIT_E2E_CHANNEL=msedge
# für Edge) und baut danach alles samt Volumes wieder ab.
set -e
cd "$(dirname "$0")/.."
ROOT=$(pwd)
HOST=${E2E_HOST:-$(sh dev/docker-host.sh)}
PORT=${E2E_PORT:-18081}
ENV_FILE="$ROOT/dev/.env.e2e"
rnd() { python -c "import secrets; print(secrets.token_hex(32))"; }
cat > "$ENV_FILE" <<ENV
COMPOSE_PROJECT_NAME=scormit-e2e
APP_PORT=$PORT
APP_TAG=e2e
UPDATE_QUEUE_HOST_DIR=/tmp/scormit-e2e-update-queue
TRUSTED_PROXIES=127.0.0.1
POSTGRES_USER=scormit
POSTGRES_PASSWORD=$(rnd)
POSTGRES_DB=scormit
APP_SECRET=$(rnd)
ENCRYPTION_KEY=$(rnd)
H5P_SERVICE_TOKEN=$(rnd)
PUBLIC_BASE_URL=http://$HOST:$PORT
ENV
C="docker compose -p scormit-e2e --env-file $ENV_FILE -f $ROOT/docker-compose.yml"
trap '$C down -v --remove-orphans >/dev/null 2>&1; rm -f "$ENV_FILE"; rm -rf "$ROOT/editor/e2e/.auth"' EXIT
rm -rf editor/e2e/.auth
$C up -d --build app h5p
URL="http://$HOST:$PORT"
i=0
until curl -fsS "$URL/healthz" >/dev/null 2>&1; do
  i=$((i + 1)); [ $i -gt 60 ] && { echo "App antwortet nicht unter $URL"; $C logs app | tail -40; exit 1; }
  sleep 2
done
status=0
# Testlaufzeit (runtime.js) für das Abspielen exportierter Pakete im Test
(cd "$ROOT/editor" && node scripts/build-player.mjs >/dev/null)
(cd "$ROOT/editor" && SCORMIT_E2E_URL="$URL" npx playwright test "$@") || status=$?
exit $status
