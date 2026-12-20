#!/bin/sh
# Wiederherstellen einer Scormit-Instanz aus einer Sicherung von scripts/backup.sh.
#
#   sh scripts/restore.sh /srv/backups/scormit/scormit/20261108-031500
#
# Überschreibt Datenbank, Medien und H5P-Daten DIESER Instanz. Fragt vorher nach.
# Die .env muss dieselben APP_SECRET und ENCRYPTION_KEY haben wie beim Sichern.
set -eu
cd "$(dirname "$0")/.."
. scripts/lib-env.sh

src=${1:-}
if [ -z "$src" ] || [ ! -f "$src/db.sql.gz" ]; then
    echo "Aufruf: sh scripts/restore.sh <Ordner mit db.sql.gz>" >&2
    exit 2
fi
printf 'Instanz %s aus %s wiederherstellen? Alle jetzigen Daten werden ersetzt. [ja/NEIN] ' "$PROJECT" "$src"
read -r answer
[ "$answer" = "ja" ] || { echo "Abgebrochen."; exit 2; }

echo "[restore] App und H5P anhalten"
$COMPOSE stop app h5p db-backup >/dev/null 2>&1 || true
$COMPOSE up -d db
i=0; until $COMPOSE exec -T db pg_isready -U "$PGUSER_" >/dev/null 2>&1; do i=$((i+1)); [ $i -gt 30 ] && exit 1; sleep 2; done

echo "[restore] Datenbank"
gunzip -c "$src/db.sql.gz" | $COMPOSE exec -T db psql -q -v ON_ERROR_STOP=1 -U "$PGUSER_" "$PGDB_" >/dev/null

for pair in "data:data.tar.gz" "h5p-data:h5p.tar.gz"; do
    vol=${pair%%:*}; file=${pair#*:}
    [ -f "$src/$file" ] || continue
    name="${PROJECT}_${vol}"
    echo "[restore] Volume $name"
    docker volume create "$name" >/dev/null
    docker run --rm -v "$name":/v -v "$src":/b:ro alpine:3.20 sh -c "rm -rf /v/* /v/.[!.]* 2>/dev/null; tar xzf /b/$file -C /v"
done

echo "[restore] Starten"
$COMPOSE up -d
i=0; until curl -fsS "http://$HEALTH_HOST:$APP_PORT/healthz" >/dev/null 2>&1; do
    i=$((i+1)); [ $i -gt 60 ] && { echo "[restore] App antwortet nicht – Logs: $COMPOSE logs app"; exit 1; }; sleep 2
done
echo "[restore] fertig."
