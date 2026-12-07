#!/usr/bin/env bash
# Run tests/blender inside downloaded Blender builds (background mode).
# Usage: bash scripts/run_blender_tests.sh 4.2 [5.0 ...]      (default: 3.3 4.2 5.0 and the newest 5.x)
#
# For each version: fetch Blender into .cache/blender, install requirement.txt for its bundled
# Python into .cache/deps/<version> (with uv, the Blender bundle itself is not modified), then run
# Blender with a throw-away HOME so no user configuration or library is touched.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$(pwd)"

PYTHON="${PYTHON:-python3}"
if [ -x "$ROOT/.venv/bin/python" ]; then
    PYTHON="$ROOT/.venv/bin/python"
fi
if ! command -v uv >/dev/null 2>&1; then
    echo "uv is required, see https://docs.astral.sh/uv/getting-started/installation/" >&2
    exit 1
fi

if [ "$#" -eq 0 ]; then
    set -- 3.3 4.2 5.0 5.3
fi

failed=""
for version in "$@"; do
    echo "==> Blender $version"
    info="$("$PYTHON" scripts/fetch_blender.py "$version")"
    full="$(printf '%s' "$info" | "$PYTHON" -c 'import json,sys; print(json.load(sys.stdin)["version"])')"
    blender="$(printf '%s' "$info" | "$PYTHON" -c 'import json,sys; print(json.load(sys.stdin)["blender"])')"
    bpython="$(printf '%s' "$info" | "$PYTHON" -c 'import json,sys; print(json.load(sys.stdin)["python"])')"

    deps="$ROOT/.cache/deps/$full"
    if [ ! -f "$deps/.installed" ]; then
        rm -rf "$deps"
        uv pip install --quiet --python "$bpython" --target "$deps" -r requirement.txt
        touch "$deps/.installed"
    fi

    home="$(mktemp -d "${TMPDIR:-/tmp}/sublender-home.XXXXXX")"
    set +e
    HOME="$home" \
        BLENDER_USER_CONFIG="$home/config" \
        BLENDER_USER_SCRIPTS="$home/scripts" \
        BLENDER_USER_RESOURCES="$home/resources" \
        SUBLENDER_ROOT="$ROOT" \
        SUBLENDER_TEST_DEPS="$deps" \
        "$blender" --background --factory-startup --python-exit-code 1 \
        --python "$ROOT/tests/blender/run_tests.py"
    code=$?
    set -e
    rm -rf "$home"
    if [ "$code" -ne 0 ]; then
        echo "==> Blender $full: FAILED (exit code $code)"
        failed="$failed $full"
    else
        echo "==> Blender $full: OK"
    fi
done

if [ -n "$failed" ]; then
    echo "Failed:$failed"
    exit 1
fi
echo "All Blender tests passed"
