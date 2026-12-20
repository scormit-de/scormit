#!/bin/sh
# Richtet den Update-Dienst für eine Instanz ein (als root, wiederholbar).
#
#   sudo sh deploy/updater/install.sh <instanz> <stack-verzeichnis> [--deploy-key <datei>] [--auto]
#
# Legt an bzw. aktualisiert:
#   - Benutzer scormupd (System, Gruppe docker), Home /var/lib/scormit-updater
#   - /etc/scormit-updater/<instanz>.conf (nur neu)
#   - /var/lib/scormit-updater/<instanz>/{queue,requests,logs}
#   - /usr/local/bin/scormit-updater, /usr/local/lib/scormit-updater/*
#   - systemd-Units (Path, Refresh-Timer; Auto-Timer nur mit --auto)
#   - Besitz des Checkouts und des Sicherungsordners → scormupd
#   - .env: UPDATE_QUEUE_HOST_DIR
# Danach muss die App einmal neu starten (Bind-Mount):
#   sudo -u scormupd sh scripts/deploy.sh --rebuild
# --deploy-key braucht nur ein privates Repo (Lese-Schlüssel für git fetch).
set -eu

[ "$(id -u)" = 0 ] || { echo "Bitte als root (sudo) ausführen." >&2; exit 2; }

INSTANCE=${1:-}; STACK_DIR=${2:-}
[ -n "$INSTANCE" ] && [ -n "$STACK_DIR" ] || { sed -n '2,17p' "$0" >&2; exit 2; }
case "$INSTANCE" in *[!a-z0-9_-]*) echo "Instanzname nur a-z, 0-9, _ und -" >&2; exit 2 ;; esac
shift 2
DEPLOY_KEY=""; AUTO=0
while [ $# -gt 0 ]; do
    case "$1" in
        --deploy-key) DEPLOY_KEY=$2; shift 2 ;;
        --auto) AUTO=1; shift ;;
        *) echo "Unbekannte Option $1" >&2; exit 2 ;;
    esac
done
STACK_DIR=$(cd "$STACK_DIR" && pwd)
[ -d "$STACK_DIR/.git" ] && [ -f "$STACK_DIR/.env" ] || { echo "$STACK_DIR ist kein Stack mit .env" >&2; exit 2; }
SRC=$(cd "$(dirname "$0")" && pwd)
HOME_DIR=/var/lib/scormit-updater
STATE_DIR=$HOME_DIR/$INSTANCE
QUEUE_DIR=$STATE_DIR/queue
ETC=/etc/scormit-updater

say() { echo "[install] $*"; }
env_get() { grep -E "^$1=" "$STACK_DIR/.env" | tail -n1 | cut -d= -f2- ; }

for bin in git jq curl flock docker; do
    command -v "$bin" >/dev/null 2>&1 && continue
    case "$bin" in
        jq) say "installiere jq"; apt-get install -y -q jq >/dev/null ;;
        *) echo "$bin fehlt" >&2; exit 2 ;;
    esac
done

if ! id scormupd >/dev/null 2>&1; then
    say "lege Benutzer scormupd an"
    useradd --system --home-dir "$HOME_DIR" --create-home --shell /usr/sbin/nologin scormupd
fi
usermod -aG docker scormupd

install -d -m 0755 "$ETC"
CONF=$ETC/$INSTANCE.conf
if [ ! -f "$CONF" ]; then
    say "lege $CONF an"
    cat > "$CONF" <<CONF_EOF
# Scormit-Instanz $INSTANCE – gelesen von scormit-updater.
# Nur root darf diese Datei ändern; die App sieht sie nicht.
# Kanal und Sperre stehen in der .env der Instanz (UPDATE_CHANNEL, PINNED_VERSION).
STACK_DIR="$STACK_DIR"
# 1 = jede Nacht um 03:00 die neueste erlaubte Version ausrollen
AUTO_UPDATE="$AUTO"
CONF_EOF
    chmod 0644 "$CONF"
else
    say "$CONF besteht, bleibt unverändert"
fi

PROJECT=$(env_get COMPOSE_PROJECT_NAME); PROJECT=${PROJECT:-scormit}
BACKUP_DIR=$(env_get BACKUP_DIR); BACKUP_DIR=${BACKUP_DIR:-/srv/backups/scormit}
APP_GID=$(cd "$STACK_DIR" && docker compose -p "$PROJECT" --env-file .env exec -T app id -g 2>/dev/null || echo 999)
install -d -m 0750 -o scormupd -g scormupd "$STATE_DIR" "$STATE_DIR/requests" "$STATE_DIR/logs"
# Die App (Container-Benutzer, GID $APP_GID) schreibt hier request.json.
install -d -m 2775 -o scormupd -g "$APP_GID" "$QUEUE_DIR"
chmod 0755 "$HOME_DIR" "$STATE_DIR"
install -d -m 0700 "$BACKUP_DIR"
chown -R scormupd:scormupd "$BACKUP_DIR"

install -d -m 0755 /usr/local/lib/scormit-updater
install -m 0644 "$STACK_DIR/scripts/lib-versions.sh" "$STACK_DIR/scripts/changelog-section.sh" /usr/local/lib/scormit-updater/
install -m 0755 "$SRC/scormit-updater" /usr/local/bin/scormit-updater

if [ -n "$DEPLOY_KEY" ]; then
    install -d -m 0700 -o scormupd -g scormupd "$HOME_DIR/.ssh"
    install -m 0600 -o scormupd -g scormupd "$DEPLOY_KEY" "$HOME_DIR/.ssh/scormit_deploy"
    printf 'Host github.com\n  IdentityFile ~/.ssh/scormit_deploy\n  IdentitiesOnly yes\n' > "$HOME_DIR/.ssh/config"
    chown scormupd:scormupd "$HOME_DIR/.ssh/config"
    chmod 0600 "$HOME_DIR/.ssh/config"
    if ! grep -q '^github.com ' "$HOME_DIR/.ssh/known_hosts" 2>/dev/null; then
        ssh-keyscan -t ed25519 github.com 2>/dev/null >> "$HOME_DIR/.ssh/known_hosts"
        chown scormupd:scormupd "$HOME_DIR/.ssh/known_hosts"
    fi
fi

say "Checkout gehört jetzt scormupd"
chown -R scormupd:scormupd "$STACK_DIR"

if grep -q "^UPDATE_QUEUE_HOST_DIR=" "$STACK_DIR/.env"; then
    sed -i "s#^UPDATE_QUEUE_HOST_DIR=.*#UPDATE_QUEUE_HOST_DIR=$QUEUE_DIR#" "$STACK_DIR/.env"
else
    printf 'UPDATE_QUEUE_HOST_DIR=%s\n' "$QUEUE_DIR" >> "$STACK_DIR/.env"
fi

for u in "$SRC"/systemd/*; do
    install -m 0644 "$u" /etc/systemd/system/
done
for unit in scormit-updater@ scormit-updater-refresh@ scormit-updater-auto@; do
    d=/etc/systemd/system/$unit$INSTANCE.service.d
    install -d -m 0755 "$d"
    printf '[Service]\nReadWritePaths=%s %s\n' "$STACK_DIR" "$BACKUP_DIR" > "$d/stack.conf"
done
systemctl daemon-reload
systemctl enable --now "scormit-updater@$INSTANCE.path" "scormit-updater-refresh@$INSTANCE.timer" >/dev/null
if [ "$(. "$CONF"; echo "${AUTO_UPDATE:-0}")" = 1 ]; then
    systemctl enable --now "scormit-updater-auto@$INSTANCE.timer" >/dev/null
else
    systemctl disable --now "scormit-updater-auto@$INSTANCE.timer" >/dev/null 2>&1 || true
fi
systemctl start "scormit-updater-refresh@$INSTANCE.service" || true

say "fertig. Noch nötig: App mit Bind-Mount neu starten:"
say "  cd $STACK_DIR && sudo -u scormupd sh scripts/deploy.sh --rebuild"
say "Danach zeigt Admin → Updates die möglichen Versionen. Updates startet nur der"
say "Superadmin, mit Zwei-Faktor-Anmeldung und einem frischen Code."
