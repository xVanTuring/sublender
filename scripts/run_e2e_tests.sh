#!/usr/bin/env bash
# End-to-end tests with the real renderers: render textures, load them into materials, render
# library previews. Runs with sbsrender (Substance 3D Designer or the Automation Toolkit) and/or the
# Substance 3D Integration Tools, whichever are found; with both, also checks they render the same.
#
# Usage: bash scripts/run_e2e_tests.sh [blender versions...]     (default: 4.2 5.0 5.3)
#
# Environment:
#   SUBLENDER_SBSRENDER  sbsrender executable (default: searched in the usual install locations,
#                        "none" to skip it)
#   SUBLENDER_SRE_PATH   folder of the Substance 3D Integration Tools (default: the install folder
#                        of Adobe's installer, "none" to skip them)
#   SUBLENDER_E2E_SBSAR  .sbsar files to test, separated by ":"; by default a few materials shipped
#                        with Designer, compiled with its sbscooker into .cache/e2e/sbsar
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

default_sre_path() {
    case "$(uname -s)" in
        Darwin) printf '%s\n' "$HOME/Library/Application Support/Adobe/Substance3DIntegrationTools" ;;
        *) printf '%s\n' "$HOME/Adobe/Substance3DIntegrationTools" ;;
    esac
}

SBSRENDER="${SUBLENDER_SBSRENDER:-}"
if [ "$SBSRENDER" = "none" ]; then
    SBSRENDER=""
elif [ -z "$SBSRENDER" ]; then
    SBSRENDER="$(find_sbsrender)" || SBSRENDER=""
fi
if [ -n "$SBSRENDER" ]; then
    echo "sbsrender: $SBSRENDER ($("$SBSRENDER" --version 2>&1 | head -1))"
else
    echo "sbsrender: not found, skipped"
fi

SRE_PATH="${SUBLENDER_SRE_PATH:-}"
if [ "$SRE_PATH" = "none" ]; then
    SRE_PATH=""
elif [ -z "$SRE_PATH" ]; then
    SRE_PATH="$(default_sre_path)"
fi
if [ -n "$SRE_PATH" ] && [ -f "$SRE_PATH/substance_remote_engine" ]; then
    echo "Integration Tools: $SRE_PATH"
else
    echo "Integration Tools: not found, skipped"
    SRE_PATH=""
fi

if [ -z "$SBSRENDER" ] && [ -z "$SRE_PATH" ]; then
    echo "neither sbsrender nor the Integration Tools found, set SUBLENDER_SBSRENDER or SUBLENDER_SRE_PATH" >&2
    exit 1
fi

SBSAR="${SUBLENDER_E2E_SBSAR:-}"
if [ -z "$SBSAR" ]; then
    out="$ROOT/.cache/e2e/sbsar"
    mkdir -p "$out"
    for name in bricks_001 wood_american_cherry metal_plate_001; do
        if [ ! -f "$out/$name.sbsar" ]; then
            if [ -z "$SBSRENDER" ]; then
                echo "$out/$name.sbsar is missing and compiling it needs Designer, set SUBLENDER_E2E_SBSAR" >&2
                exit 1
            fi
            bin_dir="$(dirname "$SBSRENDER")"
            cooker="$bin_dir/sbscooker"
            # macOS app bundle: Contents/MacOS/sbsrender, Contents/Resources/packages
            packages="$(cd "$bin_dir/.." && pwd)/Resources/packages"
            [ -d "$packages" ] || packages="$bin_dir/resources/packages"
            if [ ! -x "$cooker" ] || [ ! -d "$packages/materials/pbr" ]; then
                echo "sbscooker or the bundled materials not found, set SUBLENDER_E2E_SBSAR" >&2
                exit 1
            fi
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

SUBLENDER_SBSRENDER="$SBSRENDER" SUBLENDER_SRE_PATH="$SRE_PATH" SUBLENDER_E2E_SBSAR="$SBSAR" \
    bash scripts/run_blender_tests.sh "$@"
