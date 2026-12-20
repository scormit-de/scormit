# Gemeinsame Helfer der Betriebs-Skripte (backup.sh, restore.sh, deploy.sh).
# Wird mit ". scripts/lib-env.sh" im Stack-Verzeichnis eingebunden.

if [ ! -f .env ]; then
    echo "Keine .env im $(pwd) – im Stack-Verzeichnis der Instanz aufrufen." >&2
    exit 2
fi
env_get() { grep -E "^$1=" .env | tail -n1 | cut -d= -f2- ; }
PROJECT=$(env_get COMPOSE_PROJECT_NAME); PROJECT=${PROJECT:-scormit}
APP_PORT=$(env_get APP_PORT); APP_PORT=${APP_PORT:-8000}
APP_BIND=$(env_get APP_BIND); APP_BIND=${APP_BIND:-0.0.0.0}
BACKUP_DIR=$(env_get BACKUP_DIR); BACKUP_DIR=${BACKUP_DIR:-/srv/backups/scormit}
BACKUP_KEEP_DAYS=$(env_get BACKUP_KEEP_DAYS); BACKUP_KEEP_DAYS=${BACKUP_KEEP_DAYS:-14}
PGUSER_=$(env_get POSTGRES_USER); PGUSER_=${PGUSER_:-scormit}
PGDB_=$(env_get POSTGRES_DB); PGDB_=${PGDB_:-scormit}
# COMPOSE_FILE aus der .env schaltet die HTTPS-Varianten A und C ein
# (docs/selfhosting/02-tls-und-proxy.md): Liste von Compose-Dateien, mit ':'
# getrennt. Ohne Wert bleibt es bei docker-compose.yml allein.
COMPOSE_FILES=$(env_get COMPOSE_FILE); COMPOSE_FILES=${COMPOSE_FILES:-docker-compose.yml}
COMPOSE="docker compose -p $PROJECT --env-file .env"
for compose_file in $(printf '%s' "$COMPOSE_FILES" | tr ':' ' '); do
    COMPOSE="$COMPOSE -f $compose_file"
done
HEALTH_HOST=$APP_BIND
if [ "$HEALTH_HOST" = "0.0.0.0" ]; then HEALTH_HOST=127.0.0.1; fi
# Mit dem eingebauten Caddy lauscht die App am Host nur auf 127.0.0.1.
case ":$COMPOSE_FILES:" in *:docker-compose.caddy.yml:*) HEALTH_HOST=127.0.0.1 ;; esac
