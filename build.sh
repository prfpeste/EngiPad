#!/usr/bin/env bash
set -euo pipefail

# Change to this script's directory
cd "$(dirname "$0")"

# Another Python than python3:  PYTHON=python3.13 ./build.sh
PY="${PYTHON:-python3}"
"$PY" -c 'import sys; sys.exit(not (3, 12) <= sys.version_info[:2] <= (3, 14))' || {
  echo "Python 3.12, 3.13 or 3.14 is needed (CoolProp), found: $("$PY" --version 2>&1)"; exit 1; }

"$PY" -m venv --clear .venv
source .venv/bin/activate
pip install --upgrade pip -c requirements-lock.txt

pip install pyinstaller -c requirements-lock.txt
pip install -r requirements.txt -c requirements-lock.txt

python -m PyInstaller \
  --clean \
  --onefile \
  --name EngiPad \
  --add-data "templates:templates" \
  --add-data "static:static" \
  run.py

mv dist/EngiPad EngiPad
rm -rf build dist EngiPad.spec .venv
