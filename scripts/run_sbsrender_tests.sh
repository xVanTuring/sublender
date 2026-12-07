#!/usr/bin/env bash
# End-to-end tests with the real sbsrender: render textures, load them into materials, render
# library previews. Needs Substance 3D Designer (or the Automation Toolkit) installed.
#
# Usage: bash scripts/run_sbsrender_tests.sh [blender versions...]     (default: 4.2 5.0 5.3)
#
# Environment:
#   SUBLENDER_SBSRENDER  sbsrender executable (default: searched in the usual install locations)
#   SUBLENDER_E2E_SBSAR  .sbsar files to test, separated by ":"; by default a few materials shipped
#                        with Designer are compiled with sbscooker into .cache/e2e/sbsar
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$(pwd)"

find_sbsrender() {
    local candidate
    for candidate in \
        "/Applications/Adobe Substance 3D Designer.app/Contents/MacOS/sbsrender" \
        "/Applications/Substance Designer.app/Contents/MacOS/sbsrender" \
        "/Applications/Adobe Substance 3D Automation ToolKit/sbsrender" \
        "/opt/Adobe/Adobe_Substance_3D_Designer/sbsrender" \
        "/opt/Allegorithmic/Substance_Designer/sbsrender"; do
        if [ -x "$candidate" ]; then
            printf '%s\n' "$candidate"
            return 0
        fi
    done
    command -v sbsrender || return 1
}

SBSRENDER="${SUBLENDER_SBSRENDER:-}"
if [ -z "$SBSRENDER" ]; then
    SBSRENDER="$(find_sbsrender)" || {
        echo "sbsrender not found, set SUBLENDER_SBSRENDER" >&2
        exit 1
    }
fi
echo "sbsrender: $SBSRENDER ($("$SBSRENDER" --version 2>&1 | head -1))"

SBSAR="${SUBLENDER_E2E_SBSAR:-}"
if [ -z "$SBSAR" ]; then
    bin_dir="$(dirname "$SBSRENDER")"
    cooker="$bin_dir/sbscooker"
    # macOS app bundle: Contents/MacOS/sbsrender, Contents/Resources/packages
    packages="$(cd "$bin_dir/.." && pwd)/Resources/packages"
    [ -d "$packages" ] || packages="$bin_dir/resources/packages"
    if [ ! -x "$cooker" ] || [ ! -d "$packages/materials/pbr" ]; then
        echo "sbscooker or the bundled materials not found, set SUBLENDER_E2E_SBSAR" >&2
        exit 1
    fi
    out="$ROOT/.cache/e2e/sbsar"
    mkdir -p "$out"
    for name in bricks_001 wood_american_cherry metal_plate_001; do
        if [ ! -f "$out/$name.sbsar" ]; then
            "$cooker" --inputs "$packages/materials/pbr/$name.sbs" --includes "$packages" \
                --output-path "$out" --quiet
        fi
        SBSAR="${SBSAR:+$SBSAR:}$out/$name.sbsar"
    done
fi
echo "sbsar: $SBSAR"

if [ "$#" -eq 0 ]; then
    set -- 4.2 5.0 5.3
fi

SUBLENDER_SBSRENDER="$SBSRENDER" SUBLENDER_E2E_SBSAR="$SBSAR" bash scripts/run_blender_tests.sh "$@"
