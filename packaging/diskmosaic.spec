# PyInstaller spec for DiskMosaic. Build with packaging/build.sh (or: pyinstaller packaging/diskmosaic.spec).
import os
import sys

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
# Written by `packaging/versioning.py stamp` (build.sh runs it first).
BUILD_INFO = {}
exec(open(os.path.join(ROOT, "diskmosaic", "_build.py")).read(), BUILD_INFO)
ICON_PNG = os.path.join(ROOT, "packaging", "build", "icon.png")

# Qt pieces DiskMosaic doesn't use; leaving them out keeps the download small.
EXCLUDES = ["PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtQml",
            "PySide6.QtQuick", "PySide6.QtMultimedia", "PySide6.Qt3DCore", "PySide6.QtCharts",
            "PySide6.QtDataVisualization", "PySide6.QtPdf", "PySide6.QtNetwork", "tkinter"]

# License texts shipped inside the app, in a "licenses" folder: DiskMosaic's
# MIT license, the notices for what's bundled (Qt/PySide6 under the LGPL, Python).
LICENSES = [
    (os.path.join(ROOT, "LICENSE"), "licenses"),
    (os.path.join(ROOT, "packaging", "licenses", "THIRD-PARTY-NOTICES.txt"), "licenses"),
    (os.path.join(ROOT, "packaging", "licenses", "LGPL-3.0.txt"), "licenses"),
    (os.path.join(ROOT, "packaging", "licenses", "GPL-3.0.txt"), "licenses"),
]
_PY_LICENSE = os.path.join(sys.base_prefix, "lib", f"python{sys.version_info[0]}.{sys.version_info[1]}",
                           "LICENSE.txt")
if not os.path.exists(_PY_LICENSE):
    raise SystemExit(f"Python's license file wasn't found at {_PY_LICENSE}")

a = Analysis(
    [os.path.join(ROOT, "run_diskmosaic.py")],
    pathex=[ROOT],
    excludes=EXCLUDES,
    datas=LICENSES,
    noarchive=False,
)
# Python's license, renamed so it doesn't read as DiskMosaic's own.
import shutil, tempfile
_tmp = tempfile.mkdtemp()
shutil.copy(_PY_LICENSE, os.path.join(_tmp, "Python-LICENSE.txt"))
a.datas += [("licenses/Python-LICENSE.txt", os.path.join(_tmp, "Python-LICENSE.txt"), "DATA")]
# Qt Quick/QML, PDF and the virtual keyboard come in through optional plugins only.
_DROP = ("Qt6Quick", "Qt6Qml", "Qt6Pdf", "Qt6VirtualKeyboard", "libqpdf", "qtvirtualkeyboard",
         "QtQuick", "QtQml", "QtPdf", "QtVirtualKeyboard")
a.binaries = [b for b in a.binaries if not any(k in os.path.basename(b[0]) for k in _DROP)]
a.datas = [d for d in a.datas if "/qml/" not in d[0].replace(os.sep, "/")]

pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="DiskMosaic",
    console=False,          # GUI app (command-line options still work from a terminal)
    icon=ICON_PNG if sys.platform == "darwin" and os.path.exists(ICON_PNG) else None,
)
coll = COLLECT(exe, a.binaries, a.datas, name="DiskMosaic")

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="DiskMosaic.app",
        icon=ICON_PNG if os.path.exists(ICON_PNG) else None,
        bundle_identifier="app.diskmosaic.DiskMosaic",
        version=BUILD_INFO["BASE_VERSION"],
        info_plist={
            "CFBundleShortVersionString": BUILD_INFO["BASE_VERSION"],
            "CFBundleVersion": BUILD_INFO["BUNDLE_BUILD"],    # build time, one integer
            "DiskMosaicVersion": BUILD_INFO["VERSION"],
            "NSHighResolutionCapable": True,
            # Qt 6.12 needs macOS 14.4; check_requirements.py checks this in CI.
            "LSMinimumSystemVersion": "14.4",
            "NSHumanReadableCopyright": "DiskMosaic",
        },
    )
