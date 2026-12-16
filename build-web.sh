#!/usr/bin/env bash
# Builds the web version of EngiPad (Python in the browser, Pyodide):
# dist_web/ and dist_web.zip (upload the ZIP to Moodle and unpack it there).
#
#   ./build-web.sh            fill the package cache if needed, then build
#   ./build-web.sh --test     ... and run the browser tests against dist_web/
#
# Package cache: ./web_cache, or the folder in ENGIPAD_WEB_CACHE. Missing
# files are downloaded once (npm, PyPI, jsDelivr); every file is checked
# against the SHA-256 in tools/web_packages.json by tools/build_web.py.
# Needs: python3 with the packages of requirements.txt, node + npm, curl.
# Other Python: PYTHON=/path/to/python ./build-web.sh
set -euo pipefail
cd "$(dirname "$0")"

CACHE="${ENGIPAD_WEB_CACHE:-$PWD/web_cache}"
PY="${PYTHON:-python3}"
RUN_TESTS=0
BUILD_ARGS=()
for arg in "$@"; do
  case "$arg" in
    --test) RUN_TESTS=1 ;;
    *) BUILD_ARGS+=("$arg") ;;
  esac
done

need() {
  if ! command -v "$1" >/dev/null 2>&1; then
    echo "ERROR: '$1' not found -- $2" >&2
    exit 1
  fi
}
need "$PY" "Python 3 (or set PYTHON=...)"
need node "Node.js 18 or newer (https://nodejs.org)"
need npm "comes with Node.js"
need curl "used to download the Pyodide packages"
NODE_MAJOR=$(node -p "process.versions.node.split('.')[0]")
if [ "$NODE_MAJOR" -lt 18 ]; then
  echo "ERROR: node $(node --version) is too old; Pyodide needs Node.js 18 or newer" >&2
  exit 1
fi
if ! "$PY" -c "import jinja2, sympy" 2>/dev/null; then
  echo "ERROR: $PY lacks the EngiPad packages: $PY -m pip install -r requirements.txt" >&2
  exit 1
fi

mkdir -p "$CACHE/wheels"
echo "Package cache: $CACHE (node $(node --version), $("$PY" --version))"

# What is needed, read from tools/web_packages.json (one line per item).
mapfile -t ITEMS < <("$PY" - <<'EOF'
import json
p = json.load(open("tools/web_packages.json", encoding="utf-8"))
print("pyodide", p["pyodide"]["version"], p["pyodide"]["file"], "-", sep="\t")
print("binaryen", p["binaryen"]["version"], p["binaryen"]["folder"], "-", sep="\t")
for w in p["wheels"]:
    print("wheel", w["name"] + "==" + w["version"], w["file"], w["source"], sep="\t")
EOF
)

PYODIDE_VERSION=""
for item in "${ITEMS[@]}"; do
  IFS=$'\t' read -r kind spec file source <<<"$item"
  case "$kind" in
    pyodide)
      PYODIDE_VERSION="$spec"
      if [ ! -f "$CACHE/$file" ]; then
        echo "  downloading Pyodide $spec (npm) ..."
        (cd "$CACHE" && npm pack --silent "pyodide@$spec" >/dev/null)
      fi
      ;;
    binaryen)
      installed=""
      if [ -f "$CACHE/$file/package.json" ]; then
        installed=$("$PY" -c "import json,sys; print(json.load(open(sys.argv[1]))['version'])" "$CACHE/$file/package.json")
      fi
      if [ "$installed" != "$spec" ]; then
        echo "  installing binaryen $spec (npm) ..."
        npm install --silent --no-save --no-audit --no-fund --prefix "$CACHE" "binaryen@$spec" >/dev/null
      fi
      ;;
    wheel)
      if [ -f "$CACHE/wheels/$file" ] || [ -f "$CACHE/wheels/${file%.whl}.wasm" ]; then
        continue
      fi
      if [ "$source" = "pypi" ]; then
        echo "  downloading $spec (PyPI) ..."
        "$PY" -m pip download --quiet --disable-pip-version-check --no-deps --only-binary=:all: \
          --python-version 3.14 --platform any -d "$CACHE/wheels" "$spec"
      else
        echo "  downloading $file (jsDelivr) ..."
        curl -fsSL -o "$CACHE/wheels/$file" \
          "https://cdn.jsdelivr.net/pyodide/v$PYODIDE_VERSION/full/$file" || {
          rm -f "$CACHE/wheels/$file"
          echo "ERROR: download failed; save the file by hand into $CACHE/wheels/:" >&2
          echo "  https://cdn.jsdelivr.net/pyodide/v$PYODIDE_VERSION/full/$file" >&2
          exit 1
        }
      fi
      ;;
  esac
done

echo "Building the web version ..."
"$PY" tools/build_web.py --cache "$CACHE" "${BUILD_ARGS[@]}"

if [ "$RUN_TESTS" = 1 ]; then
  echo "Browser tests against dist_web/ ..."
  ENGIPAD_WEB_DIST="$PWD/dist_web" "$PY" -m pytest -q tests/test_web_dist.py
fi
