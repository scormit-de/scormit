#!/bin/sh
# Neue Instanz vorbereiten: .env mit frischen Geheimnissen aus .env.example.
#
#   sh scripts/new-instance.sh <projektname> <port> [lan-ip] [npm-ip]
#   z. B. sh scripts/new-instance.sh scormit 8100 192.0.2.20 192.0.2.2
#         sh scripts/new-instance.sh scormit-gast 8101 192.0.2.20 192.0.2.2
#
# Schreibt .env (Rechte 600) im aktuellen Stack-Verzeichnis; bricht ab, wenn es sie schon gibt.
set -eu
cd "$(dirname "$0")/.."
[ $# -ge 2 ] || { echo "Aufruf: sh scripts/new-instance.sh <projektname> <port> [lan-ip] [npm-ip]" >&2; exit 2; }
[ -f .env ] && { echo ".env gibt es schon – nichts geändert." >&2; exit 2; }
rnd() { openssl rand -hex 32; }
umask 077
sed -e "s/^COMPOSE_PROJECT_NAME=.*/COMPOSE_PROJECT_NAME=$1/" \
    -e "s/^APP_PORT=.*/APP_PORT=$2/" \
    -e "s/^APP_BIND=.*/APP_BIND=${3:-0.0.0.0}/" \
    -e "s/^TRUSTED_PROXIES=.*/TRUSTED_PROXIES=${4:-127.0.0.1}/" \
    -e "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=$(rnd)/" \
    -e "s/^APP_SECRET=.*/APP_SECRET=$(rnd)/" \
    -e "s/^ENCRYPTION_KEY=.*/ENCRYPTION_KEY=$(rnd)/" \
    -e "s/^H5P_SERVICE_TOKEN=.*/H5P_SERVICE_TOKEN=$(rnd)/" \
    .env.example > .env
echo ".env für $1 auf Port $2 angelegt. Bitte sicher aufbewahren (gehört zu jeder Sicherung)."
