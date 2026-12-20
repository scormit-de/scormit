#!/usr/bin/env sh
# SCORM-XSDs nur für Tests laden (nicht ins Repo, nicht in Pakete; docs/herkunft.md).
# Quelle: Rustici Software, scorm.com. Die Dateien tragen IMS-/ADL-Hinweise.
#   scripts/fetch-scorm-xsd.sh /pfad/zum/ziel
set -e
DEST=${1:-/xsd}
BASE=https://scorm.com/wp-content/assets/SchemaDefinitionFiles/zips
mkdir -p "$DEST/scorm12" "$DEST/scorm2004"
curl -fsSL --retry 6 --retry-all-errors --retry-delay 10 --connect-timeout 20 -o /tmp/s12.zip "$BASE/scorm12schemadefinition.zip"
curl -fsSL --retry 6 --retry-all-errors --retry-delay 10 --connect-timeout 20 -o /tmp/s2004.zip "$BASE/scorm20044theditionschemadefinition.zip"
python3 -c "
import sys, zipfile
zipfile.ZipFile('/tmp/s12.zip').extractall(sys.argv[1] + '/scorm12')
zipfile.ZipFile('/tmp/s2004.zip').extractall(sys.argv[1] + '/scorm2004')
" "$DEST"
rm -f /tmp/s12.zip /tmp/s2004.zip
echo "XSDs in $DEST"
