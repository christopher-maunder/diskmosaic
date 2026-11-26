"""Open, reveal, trash and delete files in a way that works on macOS and Linux."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QFile, QUrl
from PySide6.QtGui import QDesktopServices

IS_MAC = sys.platform == "darwin"


def file_manager_name() -> str:
    return "Finder" if IS_MAC else "File Manager"


def open_path(path: str) -> bool:
    """Open with the default app (folders open in Finder / the file manager)."""
    return QDesktopServices.openUrl(QUrl.fromLocalFile(path))


def reveal_path(path: str) -> bool:
    """Show the item selected in Finder or the Linux file manager."""
    if IS_MAC:
        return subprocess.call(["open", "-R", path]) == 0
    # Freedesktop FileManager1 interface (Nautilus, Dolphin, Nemo, Caja, Thunar...).
    uri = Path(path).absolute().as_uri()
    for cmd in (
        ["gdbus", "call", "--session", "--dest", "org.freedesktop.FileManager1",
         "--object-path", "/org/freedesktop/FileManager1",
         "--method", "org.freedesktop.FileManager1.ShowItems", f"['{uri}']", ""],
        ["dbus-send", "--session", "--print-reply", "--dest=org.freedesktop.FileManager1",
         "/org/freedesktop/FileManager1", "org.freedesktop.FileManager1.ShowItems",
         f"array:string:{uri}", "string:"],
    ):
        if shutil.which(cmd[0]):
            try:
                if subprocess.call(cmd, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, timeout=5) == 0:
                    return True
            except (OSError, subprocess.TimeoutExpired):
                pass
    # Fallback: open the containing folder.
    parent = path if os.path.isdir(path) and not os.path.islink(path) else os.path.dirname(path)
    return open_path(parent)


def move_to_trash(path: str) -> bool:
    """Move to the Trash (macOS) or the freedesktop trash (Linux). Recoverable."""
    result = QFile.moveToTrash(path)
    if isinstance(result, tuple):   # some PySide6 versions return (ok, trashed_path)
        result = result[0]
    return bool(result)


def delete_permanently(path: str) -> None:
    """Remove for good. Symlinks are removed themselves, never their targets."""
    if os.path.islink(path) or not os.path.isdir(path):
        os.unlink(path)
    else:
        shutil.rmtree(path)


PROTECTED = {"/", os.path.expanduser("~"), "/Users", "/home", "/System", "/usr",
             "/bin", "/sbin", "/etc", "/var", "/Library", "/Applications", "/boot"}


def is_protected(path: str) -> bool:
    """Folders DiskMosaic refuses to delete, whatever the user clicks."""
    target = os.path.normpath(os.path.abspath(path))
    return target in {os.path.normpath(p) for p in PROTECTED}
