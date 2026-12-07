#!/usr/bin/env bash
# Create .venv with uv and install the development dependencies (pytest, py7zr, xmltodict, ...).
# Usage: bash scripts/setup_dev.sh            (PYTHON_VERSION=3.13 bash scripts/setup_dev.sh for another Python)
set -euo pipefail
cd "$(dirname "$0")/.."

PYTHON_VERSION="${PYTHON_VERSION:-3.11}"

if ! command -v uv >/dev/null 2>&1; then
    echo "uv is required, see https://docs.astral.sh/uv/getting-started/installation/" >&2
    exit 1
fi

if [ ! -x .venv/bin/python ]; then
    uv venv --python "$PYTHON_VERSION" .venv
fi
uv pip install --python .venv/bin/python -r requirements-dev.txt
echo "Done. Run the unit tests with: .venv/bin/python -m pytest"
