#!/bin/sh
# Installs the unpacked Linux build for the current user (no sudo):
# the app goes in ~/.local/opt/DiskMosaic, a launcher in ~/.local/bin and a menu entry.
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
DEST="$HOME/.local/opt/DiskMosaic"
mkdir -p "$HOME/.local/opt" "$HOME/.local/bin" "$HOME/.local/share/applications" \
         "$HOME/.local/share/icons/hicolor/256x256/apps"
rm -rf "$DEST"
cp -R "$HERE/DiskMosaic" "$DEST"
ln -sf "$DEST/DiskMosaic" "$HOME/.local/bin/DiskMosaic"
cp "$HERE/diskmosaic.png" "$HOME/.local/share/icons/hicolor/256x256/apps/diskmosaic.png"
sed "s|^Exec=.*|Exec=$DEST/DiskMosaic %f|" "$HERE/diskmosaic.desktop" \
    > "$HOME/.local/share/applications/diskmosaic.desktop"
echo "Installed. Open DiskMosaic from your app menu, or run: DiskMosaic ~"
