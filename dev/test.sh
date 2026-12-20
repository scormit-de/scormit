#!/usr/bin/env sh
# Tests im Container (Python 3.12 + Postgres 16), danach aufräumen.
#   dev/test.sh                 alle Tests
#   dev/test.sh -k auth -x      pytest-Argumente durchreichen
#   dev/test.sh --py "import app.main"   nur ein Python-Befehl
set -e
cd "$(dirname "$0")"
C="docker compose -p scormit-test -f compose.test.yml"
$C build -q test
trap '$C down -v --remove-orphans >/dev/null 2>&1' EXIT
if [ "$1" = "--py" ]; then
  shift
  $C run --rm --entrypoint python test -c "$*"
else
  $C run --rm test "$@"
fi
