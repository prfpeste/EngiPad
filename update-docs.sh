#!/usr/bin/env bash
# Puts the web version built by build-web.sh (dist_web/) into docs/, the
# folder GitHub Pages shows. Files that no longer exist are removed there.
set -euo pipefail
cd "$(dirname "$0")"

[ -f dist_web/web_manifest.json ] && [ -f dist_web/index.html ] || {
  echo "dist_web/ is missing. Run ./build-web.sh first."; exit 1; }

program=$(sed -n 's/.*<dt>Version<\/dt><dd>\([^<]*\).*/\1/p' templates/base.html)
web=$(sed -n 's/.*"engipad": *"\([^"]*\)".*/\1/p' dist_web/web_manifest.json)
[ -n "$program" ] && [ "$program" = "$web" ] || {
  echo "dist_web/ is version ${web:-?}, EngiPad is ${program:-?}. Run ./build-web.sh again."; exit 1; }

rm -rf docs
cp -r dist_web docs
echo "docs/ now contains the web version $web, built $(sed -n 's/.*"built": *"\([^"]*\)".*/\1/p' docs/web_manifest.json)."
