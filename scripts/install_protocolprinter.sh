#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON_BIN="${PYTHON:-python3}"
VENV_DIR="$ROOT_DIR/.venv"
LOCAL_BIN="$HOME/.local/bin"

cd "$ROOT_DIR"

"$PYTHON_BIN" - <<'PY'
import sys

if sys.version_info < (3, 10):
    raise SystemExit("ProtocolPrinter requires Python 3.10 or newer.")
PY

echo "Creating virtual environment: $VENV_DIR"
"$PYTHON_BIN" -m venv "$VENV_DIR"

echo "Installing ProtocolPrinter and dependencies..."
"$VENV_DIR/bin/python" -m pip install --upgrade pip
"$VENV_DIR/bin/python" -m pip install -e .

echo "Refreshing macOS app bundle..."
"$VENV_DIR/bin/python" scripts/build_macos_app.py

mkdir -p "$LOCAL_BIN"
ln -sf "$VENV_DIR/bin/protocolprinter" "$LOCAL_BIN/protocolprinter"
ln -sf "$VENV_DIR/bin/DICOMprotoPrint" "$LOCAL_BIN/DICOMprotoPrint"

cat <<MSG

ProtocolPrinter installation complete.

To run the GUI by double-click:
  $ROOT_DIR/ProtocolPrinter.app

To run from Terminal:
  protocolprinter

If Terminal says "command not found", add this to your shell profile:
  export PATH="\$HOME/.local/bin:\$PATH"

Then open a new Terminal window and run:
  protocolprinter

MSG
