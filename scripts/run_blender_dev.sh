#!/usr/bin/env bash
# Open a downloaded Blender (with UI) with the add-on of this checkout enabled, for manual testing.
# Usage: bash scripts/run_blender_dev.sh [version]          (default: 5.3)
#
# Everything Blender writes (preferences, library) goes to .cache/dev-home/<version>, your own
# Blender configuration is not touched. sbsrender is searched like scripts/run_e2e_tests.sh.
# SUBLENDER_SRE_PATH sets the folder of the Substance 3D Integration Tools (default: Adobe's install folder).
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$(pwd)"

PYTHON="${PYTHON:-python3}"
if [ -x "$ROOT/.venv/bin/python" ]; then
    PYTHON="$ROOT/.venv/bin/python"
fi
version="${1:-5.3}"

info="$("$PYTHON" scripts/fetch_blender.py "$version")"
field() { printf '%s' "$info" | "$PYTHON" -c "import json,sys; print(json.load(sys.stdin)['$1'])"; }
full="$(field version)"
blender="$(field blender)"
bpython="$(field python)"

deps="$ROOT/.cache/deps/$full"
if [ ! -f "$deps/.installed" ]; then
    rm -rf "$deps"
    uv pip install --quiet --python "$bpython" --target "$deps" -r requirement.txt
    touch "$deps/.installed"
fi

home="$ROOT/.cache/dev-home/$full"
mkdir -p "$home/config" "$home/scripts/addons" "$home/scripts/startup" "$home/library"
# The add-on is loaded straight from the checkout
ln -sfn "$ROOT" "$home/scripts/addons/sublender"
# Startup modules run before the enabled add-ons are loaded: make the dependencies importable there
printf 'import sys\nif %s not in sys.path:\n    sys.path.insert(0, %s)\n\n\ndef register():\n    pass\n\n\ndef unregister():\n    pass\n' "'$deps'" "'$deps'" \
    > "$home/scripts/startup/sublender_dev_deps.py"

sbsrender="${SUBLENDER_SBSRENDER:-}"
if [ -z "$sbsrender" ]; then
    for candidate in \
        "/Applications/Adobe Substance 3D Designer.app/Contents/MacOS/sbsrender" \
        "/Applications/Substance Designer.app/Contents/MacOS/sbsrender"; do
        if [ -x "$candidate" ]; then
            sbsrender="$candidate"
            break
        fi
    done
fi

echo "Blender $full, sample sbsar files: $ROOT/.cache/e2e/sbsar"
BLENDER_USER_CONFIG="$home/config" \
    BLENDER_USER_SCRIPTS="$home/scripts" \
    SUBLENDER_DEV_DEPS="$deps" \
    SUBLENDER_DEV_LIBRARY="$home/library" \
    SUBLENDER_SBSRENDER="$sbsrender" \
    SUBLENDER_SRE_PATH="${SUBLENDER_SRE_PATH:-}" \
    "$blender" --python "$ROOT/scripts/dev_startup.py"
