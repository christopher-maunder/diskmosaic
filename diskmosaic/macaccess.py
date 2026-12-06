"""macOS privacy permissions (Full Disk Access).

macOS asks separately before an app opens each protected place in a home
folder: Desktop, Documents, Downloads, iCloud Drive, each cloud storage
provider, other apps' data and so on. Scanning a whole home folder or disk
would set off one prompt after another. The one permission that covers all of
them is Full Disk Access, which only the user can turn on, in System Settings.

So before such a scan DiskMosaic checks for Full Disk Access, without setting
off a prompt. Without it, DiskMosaic offers to open the right settings page,
or scans while leaving the protected folders alone so macOS never prompts.

Plain Python (no Qt), so it can be tested.
"""
from __future__ import annotations

import os
import subprocess
import sys
from typing import List, Optional

IS_MAC = sys.platform == "darwin"

SETTINGS_URL = "x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles"

# Places in a home folder that macOS protects (relative to the home folder).
HOME_PROTECTED = [
    "Desktop",
    "Documents",
    "Downloads",
    "Library/Mobile Documents",            # iCloud Drive
    "Library/CloudStorage",                # Google Drive, Dropbox, OneDrive...
    "Library/Containers",                  # other apps' data
    "Library/Group Containers",
    "Library/Mail",
    "Library/Messages",
    "Library/Safari",
    "Library/Calendars",
    "Library/Reminders",
    "Library/Application Support/AddressBook",
    "Library/Application Support/CallHistoryDB",
    "Library/Application Support/com.apple.TCC",
    "Pictures/Photos Library.photoslibrary",
]

# Readable only with Full Disk Access, and reading it never sets off a prompt.
_PROBES = [
    "/Library/Application Support/com.apple.TCC/TCC.db",
    "~/Library/Safari",
]


def has_full_disk_access() -> bool:
    """True if this app has Full Disk Access (or this isn't a Mac).

    Never sets off a permission prompt. If no probe exists, says True rather
    than nag about a permission that can't be checked.
    """
    if not IS_MAC:
        return True
    for probe in _PROBES:
        path = os.path.expanduser(probe)
        try:
            if os.path.isdir(path):
                os.listdir(path)
            else:
                with open(path, "rb"):
                    pass
            return True
        except PermissionError:
            return False
        except OSError:
            continue        # probe missing on this Mac: try the next one
    return True


def protected_inside(folder: str, home: Optional[str] = None) -> List[str]:
    """The protected places that a scan of *folder* would walk into.

    Empty when *folder* is itself inside a protected place (scanning
    ~/Documents only sets off macOS's single prompt for Documents) or holds
    none of them.
    """
    if not IS_MAC and home is None:
        return []
    home = os.path.realpath(home or os.path.expanduser("~"))
    folder = os.path.realpath(folder)
    found = []
    for rel in HOME_PROTECTED:
        place = os.path.join(home, rel)
        if folder == place or folder.startswith(place + os.sep):
            return []
        if place.startswith(folder.rstrip(os.sep) + os.sep) and os.path.lexists(place):
            found.append(place)
    return found


def app_bundle_path() -> Optional[str]:
    """Path of DiskMosaic.app when running as the built app, else None."""
    exe = os.path.realpath(sys.executable)
    marker = ".app/Contents/MacOS/"
    i = exe.find(marker)
    return exe[: i + 4] if i >= 0 else None


def open_full_disk_access_settings() -> None:
    """Open System Settings at Full Disk Access, and show the app in Finder so
    it can be dragged into the list if it isn't there yet."""
    subprocess.Popen(["open", SETTINGS_URL])
    bundle = app_bundle_path()
    if bundle:
        subprocess.Popen(["open", "-R", bundle])
