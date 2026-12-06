#!/usr/bin/env bash
# Builds a standalone DiskMosaic for the machine it runs on:
#   macOS -> dist/DiskMosaic-<version>-macos-<arch>.dmg (contains DiskMosaic.app)
#   Linux -> dist/DiskMosaic-<version>-linux-<arch>.tar.gz
# Run from anywhere, inside a virtualenv that has the requirements installed.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
PY="${PYTHON:-python3}"
# Version and timestamp build number (a release passes DISKMOSAIC_RELEASE_VERSION).
eval "$("$PY" packaging/versioning.py stamp)"
echo "Building DiskMosaic $VERSION (build $BUILD)"
ARCH="$(uname -m)"

"$PY" -m pip install -q -r requirements.txt pyinstaller pillow -c packaging/constraints.txt
mkdir -p packaging/build
"$PY" packaging/make_icon.py packaging/build/icon.png
rm -rf build dist/DiskMosaic dist/DiskMosaic.app
"$PY" -m PyInstaller --noconfirm --clean --workpath build --distpath dist packaging/diskmosaic.spec

case "$(uname -s)" in
  Darwin)
    # The Qt pieces left out by the spec leave broken links behind, which fail
    # Apple's signature checks.
    find dist/DiskMosaic.app -type l ! -exec test -e {} \; -delete
    bash packaging/sign_mac.sh dist/DiskMosaic.app
    OUT="dist/DiskMosaic-$FILE_VERSION-macos-$ARCH.dmg"
    rm -f "$OUT"
    STAGE="$(mktemp -d)"
    cp -R dist/DiskMosaic.app "$STAGE/"
    ln -s /Applications "$STAGE/Applications"
    hdiutil create -volname "DiskMosaic $VERSION" -srcfolder "$STAGE" -ov -format UDZO "$OUT"
    rm -rf "$STAGE"
    ;;
  Linux)
    NAME="DiskMosaic-$FILE_VERSION-linux-$ARCH"
    STAGE="$(mktemp -d)/$NAME"
    mkdir -p "$STAGE"
    cp -R dist/DiskMosaic "$STAGE/DiskMosaic"
    cp packaging/diskmosaic.desktop packaging/install-linux.sh "$STAGE/"
    cp LICENSE packaging/licenses/THIRD-PARTY-NOTICES.txt "$STAGE/"
    chmod +x "$STAGE/install-linux.sh"
    "$PY" -c "
import os; os.environ['QT_QPA_PLATFORM']='offscreen'
from PySide6.QtGui import QGuiApplication, QImage; from PySide6.QtCore import Qt
app=QGuiApplication([]); QImage('packaging/build/icon.png').scaled(256,256,Qt.KeepAspectRatio,Qt.SmoothTransformation).save('$STAGE/diskmosaic.png')"
    OUT="dist/$NAME.tar.gz"
    tar -C "$(dirname "$STAGE")" -czf "$OUT" "$NAME"
    rm -rf "$(dirname "$STAGE")"
    ;;
  *) echo "Unsupported OS: $(uname -s)"; exit 1 ;;
esac
echo "Built $OUT"
