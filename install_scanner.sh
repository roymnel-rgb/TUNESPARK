#!/usr/bin/env bash
# Optional: installs the sheet-music reader (homr, AGPL-3.0) into TuneSpark's private folder.
# TuneSpark's "Scan sheet music" window can also do this for you with one click.
set -e
D="${XDG_DATA_HOME:-$HOME/.local/share}/tunespark/scanner"
python3 -m venv "$D"
"$D/bin/pip" install --quiet --upgrade pip
"$D/bin/pip" install "homr[cpu]"
"$D/bin/homr" --init
echo "✓ Sheet-music reader installed."
