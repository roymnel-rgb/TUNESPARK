#!/usr/bin/env bash
# Run TuneSpark straight from this folder (creates a private virtualenv on first run).
set -e
cd "$(dirname "$(readlink -f "$0")")"
if [ ! -x .venv/bin/python ]; then
  echo "First run: setting things up (about a minute)…"
  python3 -m venv .venv
  .venv/bin/pip install --quiet --upgrade pip
  .venv/bin/pip install --quiet -r requirements.txt
.venv/bin/pip install --quiet --no-deps rapidocr-onnxruntime || echo "(chord-sheet scanning will be unavailable: rapidocr could not be installed)"
fi
exec .venv/bin/python -m tunespark "$@"
