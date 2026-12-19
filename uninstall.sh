#!/usr/bin/env bash
D="${XDG_DATA_HOME:-$HOME/.local/share}"
rm -rf "$D/tunespark" "$HOME/.local/bin/tunespark" "$D/applications/tunespark.desktop" "$D/icons/hicolor/scalable/apps/tunespark.svg"
echo "TuneSpark removed. (Your songs in ~/Music and ~/.local/share/TuneSpark autosaves are untouched.)"
