#!/usr/bin/env bash
# Installs TuneSpark for your user (no sudo needed): app menu entry + `tunespark` command.
set -e
SRC="$(dirname "$(readlink -f "$0")")"
DEST="${XDG_DATA_HOME:-$HOME/.local/share}/tunespark"
BIN="$HOME/.local/bin"
APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
ICONS="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps"

command -v python3 >/dev/null || { echo "Python 3 is required (sudo apt install python3 python3-venv)"; exit 1; }
python3 -c "import venv, ensurepip" 2>/dev/null || { echo "Please install venv support first:  sudo apt install python3-venv"; exit 1; }

echo "→ Copying app to $DEST"
mkdir -p "$DEST" "$BIN" "$APPS" "$ICONS"
rm -rf "$DEST/app"; mkdir -p "$DEST/app"
cp -r "$SRC/tunespark" "$SRC/requirements.txt" "$DEST/app/"
find "$DEST/app" -name __pycache__ -prune -exec rm -rf {} +

echo "→ Creating private Python environment (downloads PySide6, ~250 MB, one time)"
python3 -m venv "$DEST/venv"
"$DEST/venv/bin/pip" install --quiet --upgrade pip
"$DEST/venv/bin/pip" install --quiet -r "$DEST/app/requirements.txt"
"$DEST/venv/bin/pip" install --quiet --no-deps rapidocr-onnxruntime || echo "(chord-sheet scanning will be unavailable: rapidocr could not be installed)"

cat > "$BIN/tunespark" <<LAUNCH
#!/usr/bin/env bash
cd "$DEST/app"
exec "$DEST/venv/bin/python" -m tunespark "\$@"
LAUNCH
chmod +x "$BIN/tunespark"

cp "$SRC/tunespark/assets/tunespark.svg" "$ICONS/tunespark.svg"
sed "s|@EXEC@|$BIN/tunespark|" "$SRC/packaging/tunespark.desktop" > "$APPS/tunespark.desktop"
command -v update-desktop-database >/dev/null && update-desktop-database "$APPS" 2>/dev/null || true

echo
echo "✓ Installed. Find TuneSpark in your app menu, or run:  tunespark"
case ":$PATH:" in *":$BIN:"*) ;; *) echo "  (add $BIN to your PATH if 'tunespark' isn't found)";; esac
echo
echo "If the window doesn't open on Ubuntu/Debian, install Qt's system libraries:"
echo "  sudo apt install libxcb-cursor0 libegl1 libpulse0 libxkbcommon-x11-0 libasound2"
