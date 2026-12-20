#!/bin/sh
# Ausrollen einer Scormit-Instanz. Im Stack-Verzeichnis der Instanz
# (Git-Klon mit .env):
#
#   sh scripts/deploy.sh v0.11.0            genau diese Version ausrollen
#   sh scripts/deploy.sh v0.11.0 --rebuild  dieselbe Version neu bauen
#   sh scripts/deploy.sh --rebuild          laufenden Stand neu bauen (z. B. nach .env-Änderung)
#   sh scripts/deploy.sh v0.12.0 --umzug    einmalig: Wechsel auf ein Repo mit eigener
#                                           Historie (origin vorher umstellen)
#   sh scripts/deploy.sh                    ALT: neuester Stand von origin/main (Übergang)
#   sh scripts/deploy.sh <commit|zweig>     Entwicklung: beliebiger Stand, ohne Versionsprüfung
#
# Bei einer Version (Git-Tag vX.Y.Z oder vX.Y.Z-rcN) prüft das Skript vor dem
# ersten Schreiben: Tag vorhanden, auf main, neuer als der laufende Stand (kein
# Downgrade), Kanal (UPDATE_CHANNEL), Sperre (PINNED_VERSION), Zwischenstopp
# (deploy/upgrade.json: min_from). Dann Sicherung (scripts/backup.sh), Checkout,
# Holen bzw. Bauen der Images, Start, Healthcheck mit Versionsvergleich.
# Scheitert der Start und hat sich die Datenbank-Revision nicht geändert, läuft
# automatisch wieder der alte Stand; sonst nennt das Skript die Sicherung für
# scripts/restore.sh.
#
# --umzug gilt nur, wenn laufender Stand und Ziel keinen gemeinsamen Commit
# haben (neues Repo mit frischer Historie). Statt der Vorfahren-Prüfung zählt
# dann nur die Nummer: Das Ziel muss neuer sein als der laufende Stand (Tag auf
# HEAD, sonst die Version aus /healthz). Kanal, Sperre und Zwischenstopp gelten
# wie sonst. Der alte Commit bleibt als Zweig `umzug-alt` erreichbar.
#
# Einstellungen in der .env der Instanz (alle optional):
#   UPDATE_CHANNEL=stable|rc   rc nimmt auch Vorabversionen (Vorgabe stable)
#   PINNED_VERSION=vX.Y.Z      Instanz bleibt auf dieser Version (aufheben: --unpin)
#   PULL_IMAGES=1              fertige Images holen statt bauen (Vorgabe 0)
#   IMAGE_BASE=ghcr.io/…       <IMAGE_BASE>:<tag> und <IMAGE_BASE>-h5p:<tag>
#   HEALTH_TIMEOUT=180         Sekunden bis zum Abbruch des Healthchecks
#
# Exit 0 = ok, 2 = abgelehnt (nichts geändert), 3 = gescheitert und zurückgerollt,
# 1 = gescheitert (Handarbeit, Sicherung siehe Ausgabe).
# Die letzte Zeile beginnt immer mit „[deploy] RESULT“ (für einen Update-Dienst).
set -eu
cd "$(dirname "$0")/.."
. scripts/lib-env.sh
. scripts/lib-versions.sh

TARGET=""
REF=""
REBUILD=0
UNPIN=0
UMZUG=0
for arg in "$@"; do
    case "$arg" in
        --rebuild) REBUILD=1 ;;
        --unpin) UNPIN=1 ;;
        --umzug) UMZUG=1 ;;
        -*) echo "Aufruf: sh scripts/deploy.sh [vX.Y.Z[-rcN]] [--rebuild] [--unpin] [--umzug]" >&2; exit 2 ;;
        v[0-9]*) TARGET="$arg" ;;
        *) REF="$arg" ;;
    esac
done

FROM=""
TO="$TARGET"
BACKUP="(keine)"

result() {
    # result <state> <exit> <meldung>
    echo "[deploy] RESULT state=$1 from=${FROM:-none} to=${TO:-none} backup=$BACKUP message=$3"
    exit "$2"
}
reject() { echo "[deploy] Abgelehnt: $*" >&2; result rejected 2 "$*"; }
log() { echo "[deploy] $*"; }
short() { git rev-parse --short "$1"; }

CHANNEL=$(env_get UPDATE_CHANNEL); CHANNEL=${CHANNEL:-stable}
PINNED=$(env_get PINNED_VERSION)
PULL_IMAGES=$(env_get PULL_IMAGES); PULL_IMAGES=${PULL_IMAGES:-0}
IMAGE_BASE=$(env_get IMAGE_BASE); IMAGE_BASE=${IMAGE_BASE:-ghcr.io/scormit-de/scormit}
HEALTH_TIMEOUT=$(env_get HEALTH_TIMEOUT); HEALTH_TIMEOUT=${HEALTH_TIMEOUT:-180}

if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
    reject "lokale Änderungen im Stack-Verzeichnis (git status)"
fi

FROM=$(current_tag)
PREV_COMMIT=$(git rev-parse HEAD)
TARGET_COMMIT=$PREV_COMMIT

running_version() {
    curl -fsS "http://$HEALTH_HOST:$APP_PORT/healthz" 2>/dev/null \
        | sed -n 's/.*"version"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p'
}

if [ "$UMZUG" = 1 ]; then
    [ -n "$TARGET" ] || reject "--umzug braucht eine Zielversion"
    if [ -z "$FROM" ]; then
        v=$(running_version || true)
        if is_tag "v$v"; then FROM="v$v"; fi
    fi
    [ -n "$FROM" ] || reject "--umzug: laufende Version unbekannt (kein Tag auf HEAD, /healthz ohne Version)"
fi

# --- Ziel bestimmen und prüfen ------------------------------------------------

if [ -n "$TARGET" ]; then
    is_tag "$TARGET" || reject "$TARGET hat nicht die Form vX.Y.Z oder vX.Y.Z-rcN"
    log "Hole Tags von origin"
    git fetch --quiet --tags --force --prune --prune-tags origin
    git rev-parse -q --verify "refs/tags/$TARGET" >/dev/null || reject "Tag $TARGET gibt es nicht"
    TARGET_COMMIT=$(git rev-parse "$TARGET^{commit}")
    git merge-base --is-ancestor "$TARGET_COMMIT" origin/main || reject "$TARGET liegt nicht auf main"

    if [ "$UMZUG" = 1 ]; then
        # Nur für getrennte Historien; sonst gilt der normale Weg mit der
        # Vorfahren-Prüfung, und --umzug darf sie nicht aushebeln.
        if git merge-base "$PREV_COMMIT" "$TARGET_COMMIT" >/dev/null 2>&1; then
            reject "--umzug nur beim Wechsel auf ein Repo mit eigener Historie; $TARGET hängt mit dem laufenden Stand zusammen (ohne --umzug ausrollen)"
        fi
        vgt "$TARGET" "$FROM" || reject "$TARGET ist nicht neuer als $FROM (kein Downgrade)"
    elif [ "$TARGET_COMMIT" = "$PREV_COMMIT" ]; then
        [ "$REBUILD" = 1 ] || reject "$TARGET läuft schon (neu bauen mit --rebuild)"
    else
        # Kein Downgrade: Das Ziel muss den laufenden Stand enthalten …
        git merge-base --is-ancestor "$PREV_COMMIT" "$TARGET_COMMIT" \
            || reject "$TARGET ist älter als der laufende Stand oder liegt daneben (kein Downgrade)"
        # … und eine höhere Nummer tragen.
        if [ -n "$FROM" ] && ! vgt "$TARGET" "$FROM"; then
            reject "$TARGET ist nicht neuer als $FROM (kein Downgrade)"
        fi
    fi
    if [ "$CHANNEL" != rc ] && is_rc "$TARGET"; then
        reject "$TARGET ist eine Vorabversion, diese Instanz nimmt nur Versionen (UPDATE_CHANNEL=$CHANNEL)"
    fi
    if [ -n "$PINNED" ] && [ "$UNPIN" != 1 ] && [ "$TARGET" != "$PINNED" ]; then
        reject "Instanz $PROJECT ist auf $PINNED festgesetzt (PINNED_VERSION in .env)"
    fi
    MIN_FROM=$(min_from_of "$TARGET")
    if [ -n "$MIN_FROM" ]; then
        if [ -z "$FROM" ] || ! vge "$FROM" "v${MIN_FROM#v}"; then
            reject "Zwischenstopp nötig: erst v${MIN_FROM#v}, dann $TARGET"
        fi
    fi
elif [ "$REBUILD" = 1 ]; then
    TO="$FROM"
    log "Baue den laufenden Stand neu (${FROM:-$(short HEAD)})"
else
    [ -z "$PINNED" ] || [ "$UNPIN" = 1 ] || reject "Instanz $PROJECT ist auf $PINNED festgesetzt (PINNED_VERSION in .env)"
    git fetch --quiet --tags origin
    if [ -n "$REF" ]; then
        TARGET_COMMIT=$(git rev-parse -q --verify "$REF^{commit}") || reject "Stand $REF gibt es nicht"
        log "WARNUNG: $REF ist keine Version – ohne Versionsprüfung."
    else
        TARGET_COMMIT=$(git rev-parse "origin/main^{commit}")
        log "WARNUNG: Aufruf ohne Version nimmt origin/main (Übergang). Künftig: sh scripts/deploy.sh vX.Y.Z"
    fi
    if [ "$TARGET_COMMIT" = "$PREV_COMMIT" ]; then
        log "Schon auf $(git describe --tags --always "$PREV_COMMIT"). Neu bauen: --rebuild"
        TO="$FROM"
        result unchanged 0 "nichts zu tun"
    fi
    TO=$(git tag --points-at "$TARGET_COMMIT" | highest_tag)
fi

# --- Sicherung ----------------------------------------------------------------

db_running() { $COMPOSE ps --status running --services 2>/dev/null | grep -q '^db$'; }
db_rev() { $COMPOSE exec -T db psql -tA -U "$PGUSER_" "$PGDB_" -c "select version_num from alembic_version" 2>/dev/null || true; }

REV_BEFORE=""
if db_running; then
    if ! sh scripts/backup.sh; then
        reject "Sicherung gescheitert, nichts geändert"
    fi
    BACKUP=$(ls -1d "$BACKUP_DIR/$PROJECT"/*/ 2>/dev/null | tail -n1)
    BACKUP=${BACKUP:-"(keine)"}
    REV_BEFORE=$(db_rev)
else
    log "Kein laufender db-Container – Erststart, keine Sicherung."
fi

# --- Ausrollen ----------------------------------------------------------------

start_stack() {
    # start_stack <tag oder leer>: Images holen oder bauen, starten.
    tag="$1"
    GIT_COMMIT=$(git rev-parse HEAD)
    APP_VERSION=${tag:-$(git describe --tags --always HEAD)}
    export GIT_COMMIT APP_VERSION
    if [ "$PULL_IMAGES" = 1 ] && [ -n "$tag" ]; then
        SCORMIT_APP_IMAGE=$IMAGE_BASE
        SCORMIT_H5P_IMAGE=$IMAGE_BASE-h5p
        APP_TAG=$tag
        export SCORMIT_APP_IMAGE SCORMIT_H5P_IMAGE APP_TAG
        if $COMPOSE pull --quiet app h5p; then
            $COMPOSE up -d --no-build
            return
        fi
        log "Images unter $IMAGE_BASE nicht erreichbar – baue aus dem Tag"
        unset SCORMIT_APP_IMAGE SCORMIT_H5P_IMAGE APP_TAG
    fi
    $COMPOSE build --pull app h5p && $COMPOSE up -d
}

wait_healthy() {
    # wait_healthy <erwartete Version oder leer>
    want="$1"
    i=0
    while [ "$i" -lt "$((HEALTH_TIMEOUT / 2))" ]; do
        body=$(curl -fsS "http://$HEALTH_HOST:$APP_PORT/healthz" 2>/dev/null || true)
        if [ -n "$body" ]; then
            got=$(printf '%s' "$body" | sed -n 's/.*"version"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p')
            if [ -z "$want" ] || [ "$got" = "$want" ]; then
                return 0
            fi
        fi
        i=$((i + 1))
        sleep 2
    done
    return 1
}

if [ "$TARGET_COMMIT" != "$PREV_COMMIT" ]; then
    if [ "$UMZUG" = 1 ]; then
        git branch -f umzug-alt "$PREV_COMMIT"
        log "Umzug: alter Stand bleibt als Zweig umzug-alt ($(short "$PREV_COMMIT"))"
    fi
    log "$(git describe --tags --always "$PREV_COMMIT") → ${TO:-$(short "$TARGET_COMMIT")}"
    git -c advice.detachedHead=false checkout --quiet --detach "$TARGET_COMMIT"
fi

NOW=${TO:-$(short HEAD)}
log "Bauen und starten (Migrationen laufen beim Start der App)"
if start_stack "$TO" && wait_healthy "${TO#v}"; then
    log "ok: $NOW läuft (http://$HEALTH_HOST:$APP_PORT), Sicherung: $BACKUP"
    result succeeded 0 "$NOW läuft"
fi

# --- Gescheitert ----------------------------------------------------------------

echo "[deploy] Start fehlgeschlagen. Letzte Logzeilen:" >&2
$COMPOSE logs --tail 40 app >&2 || true
REV_AFTER=$(db_rev)
WAS=${FROM:-$(short "$PREV_COMMIT")}
if [ "$(git rev-parse HEAD)" = "$PREV_COMMIT" ]; then
    result failed 1 "Neubau von $WAS kam nicht hoch, Sicherung: $BACKUP (sh scripts/restore.sh <Ordner>)"
fi
if [ "$REV_AFTER" = "$REV_BEFORE" ]; then
    log "Datenbank unverändert – zurück auf $WAS"
    git -c advice.detachedHead=false checkout --quiet --detach "$PREV_COMMIT"
    if start_stack "$FROM" && wait_healthy "${FROM#v}"; then
        result rolled_back 3 "Start von $NOW gescheitert, $WAS läuft wieder"
    fi
    result failed 1 "Start gescheitert, auch die Rücknahme auf $WAS kam nicht hoch"
fi
result failed 1 "Start gescheitert nach Migration ($REV_BEFORE → $REV_AFTER), Rücknahme nur aus der Sicherung $BACKUP (sh scripts/restore.sh <Ordner>)"
