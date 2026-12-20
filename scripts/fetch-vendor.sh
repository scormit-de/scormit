#!/usr/bin/env bash
# Holt pinned Versionen von Bootstrap, Bootstrap Icons, htmx und Alpine.js
# in app/static/vendor/. Feste Versionen, kein CDN zur Laufzeit.
# Übernommen aus HTML-Share, gekürzt auf das, was Scormit braucht.
#
# Einmal nach `git clone` ausfuehren:
#     bash scripts/fetch-vendor.sh

set -euo pipefail

BOOTSTRAP_VERSION="5.3.3"
BOOTSTRAP_ICONS_VERSION="1.11.3"
HTMX_VERSION="2.0.3"
ALPINE_VERSION="3.14.1"

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VENDOR="$ROOT/app/static/vendor"

mkdir -p "$VENDOR/bootstrap" "$VENDOR/bootstrap-icons" "$VENDOR/htmx" "$VENDOR/alpine"

echo "[vendor] Bootstrap $BOOTSTRAP_VERSION ..."
curl -fsSL -o "$VENDOR/bootstrap/bootstrap.min.css" \
  "https://cdn.jsdelivr.net/npm/bootstrap@${BOOTSTRAP_VERSION}/dist/css/bootstrap.min.css"
curl -fsSL -o "$VENDOR/bootstrap/bootstrap.bundle.min.js" \
  "https://cdn.jsdelivr.net/npm/bootstrap@${BOOTSTRAP_VERSION}/dist/js/bootstrap.bundle.min.js"

echo "[vendor] Bootstrap Icons $BOOTSTRAP_ICONS_VERSION ..."
curl -fsSL -o "$VENDOR/bootstrap-icons/bootstrap-icons.css" \
  "https://cdn.jsdelivr.net/npm/bootstrap-icons@${BOOTSTRAP_ICONS_VERSION}/font/bootstrap-icons.min.css"
mkdir -p "$VENDOR/bootstrap-icons/fonts"
curl -fsSL -o "$VENDOR/bootstrap-icons/fonts/bootstrap-icons.woff2" \
  "https://cdn.jsdelivr.net/npm/bootstrap-icons@${BOOTSTRAP_ICONS_VERSION}/font/fonts/bootstrap-icons.woff2"
curl -fsSL -o "$VENDOR/bootstrap-icons/fonts/bootstrap-icons.woff" \
  "https://cdn.jsdelivr.net/npm/bootstrap-icons@${BOOTSTRAP_ICONS_VERSION}/font/fonts/bootstrap-icons.woff"

echo "[vendor] htmx $HTMX_VERSION ..."
curl -fsSL -o "$VENDOR/htmx/htmx.min.js" \
  "https://cdn.jsdelivr.net/npm/htmx.org@${HTMX_VERSION}/dist/htmx.min.js"

echo "[vendor] Alpine.js $ALPINE_VERSION ..."
curl -fsSL -o "$VENDOR/alpine/alpine.min.js" \
  "https://cdn.jsdelivr.net/npm/alpinejs@${ALPINE_VERSION}/dist/cdn.min.js"

# Lizenztexte der gepinnten Versionen, siehe THIRD_PARTY_LICENSES.md. Jede
# Instanz liefert sie unter /static/vendor/licenses/ mit aus.
echo "[vendor] Lizenztexte ..."
LICENSES="$VENDOR/licenses"
mkdir -p "$LICENSES"
lic() { curl -fsSL -o "$LICENSES/$1" "$2"; }

lic bootstrap.txt       "https://cdn.jsdelivr.net/npm/bootstrap@${BOOTSTRAP_VERSION}/LICENSE"
lic bootstrap-icons.txt "https://cdn.jsdelivr.net/npm/bootstrap-icons@${BOOTSTRAP_ICONS_VERSION}/LICENSE"
lic htmx.txt            "https://cdn.jsdelivr.net/npm/htmx.org@${HTMX_VERSION}/LICENSE"
lic alpine.txt          "https://cdn.jsdelivr.net/gh/alpinejs/alpine@v${ALPINE_VERSION}/LICENSE.md"

echo "[vendor] Fertig — Dateien liegen in app/static/vendor/."
