#!/bin/sh
# Vollständige Sicherung einer Scormit-Instanz.
#
#   sh scripts/backup.sh            im Stack-Verzeichnis der Instanz
#
# Sichert nach $BACKUP_DIR/$COMPOSE_PROJECT_NAME/<Zeitstempel>/:
#   db.sql.gz      Datenbank (pg_dump, alle Kurse, Versionen, Konten, Einstellungen)
#   data.tar.gz    Volume data: Medien, Exporte, Git-Spiegel, eigene Icons
#   h5p.tar.gz     Volume h5p-data: H5P-Bibliotheken und -Inhalte
#   env.txt        Liste der Schlüssel aus .env OHNE Werte (zum Abgleich beim Restore)
# Löscht Sicherungen älter als BACKUP_KEEP_DAYS. Täglich per cron, siehe docs/selfhosting/04-backup-und-restore.md.
# Ohne den ENCRYPTION_KEY aus der .env sind verschlüsselte Einstellungen nach einem
# Restore unlesbar: .env getrennt und sicher aufbewahren.
set -eu
cd "$(dirname "$0")/.."
. scripts/lib-env.sh

ts=$(date +%Y%m%d-%H%M%S)
target="$BACKUP_DIR/$PROJECT/$ts"
mkdir -p "$target"
umask 077

echo "[backup] Datenbank → $target/db.sql.gz"
# pg_dump und gzip laufen im Container mit pipefail: Ein gescheiterter Dump darf
# nicht als (leere) Sicherung durchgehen.
if ! $COMPOSE exec -T db sh -c 'set -o pipefail; pg_dump -U "$1" --clean --if-exists "$2" | gzip' sh "$PGUSER_" "$PGDB_" \
        > "$target/db.sql.gz.tmp" || ! gzip -t "$target/db.sql.gz.tmp" 2>/dev/null; then
    rm -rf "$target"
    echo "[backup] FEHLER: Sicherung der Datenbank gescheitert, nichts gesichert." >&2
    exit 1
fi
mv "$target/db.sql.gz.tmp" "$target/db.sql.gz"

for vol in data h5p-data; do
    name="${PROJECT}_${vol}"
    file=$( [ "$vol" = data ] && echo data.tar.gz || echo h5p.tar.gz )
    if docker volume inspect "$name" >/dev/null 2>&1; then
        echo "[backup] Volume $name → $target/$file"
        # Konto-Sicherungen der Lehrkräfte (backups/) und Zwischendateien (media/work) gehören nicht dazu.
        docker run --rm -v "$name":/v:ro -v "$target":/b alpine:3.20 \
            tar czf "/b/$file" --exclude=./backups --exclude=./media/work -C /v .
    fi
done
cut -d= -f1 .env | grep -v '^#' | grep -v '^$' > "$target/env.txt"

find "$BACKUP_DIR/$PROJECT" -mindepth 1 -maxdepth 1 -type d -mtime +"$BACKUP_KEEP_DAYS" -exec rm -rf {} +
du -sh "$target" | sed 's/^/[backup] fertig: /'
