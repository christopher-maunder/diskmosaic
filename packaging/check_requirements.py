"""Checks a built app against the system requirements stated in the README.

    python packaging/check_requirements.py dist/DiskMosaic.app     # macOS
    python packaging/check_requirements.py dist/DiskMosaic         # Linux

Linux: finds the newest glibc version any bundled program or library needs.
macOS: finds the newest macOS version Qt's frameworks declare, and checks the
app's Info.plist minimum isn't lower (or the app would open and then crash on
an older macOS instead of macOS saying it's too old).

Fails if a build needs a newer system than the limits below. If an upgrade of
Qt, Python or the build machines raises a requirement, update these limits,
LSMinimumSystemVersion in diskmosaic.spec and "System requirements" in the
README together.
"""
from __future__ import annotations

import os
import plistlib
import re
import subprocess
import sys

# The limits stated in the README ("System requirements").
MAX_GLIBC = {"x86_64": (2, 35), "aarch64": (2, 39)}
MAC_MINIMUM = (14, 4)

_GLIBC = re.compile(rb"GLIBC_(2\.\d+)(?:\.\d+)?\x00")


def glibc_needed(root: str):
    """(newest glibc version needed, a file that needs it)."""
    best, who = (0, 0), ""
    for dirpath, _, files in os.walk(root):
        for name in files:
            path = os.path.join(dirpath, name)
            if os.path.islink(path):
                continue
            try:
                with open(path, "rb") as f:
                    if f.read(4) != b"\x7fELF":
                        continue
                    f.seek(0)
                    data = f.read()
            except OSError:
                continue
            for m in set(_GLIBC.findall(data)):
                v = tuple(int(x) for x in m.decode().split("."))
                if v > best:
                    best, who = v, os.path.relpath(path, root)
    return best, who


def macos_minimums(app: str):
    """{file: declared minimum macOS} for Qt's frameworks inside the app."""
    qt = os.path.join(app, "Contents", "Frameworks", "PySide6", "Qt", "lib")
    found = {}
    for dirpath, _, files in os.walk(qt):
        for name in files:
            path = os.path.join(dirpath, name)
            if os.path.islink(path) or "." in name:   # framework binaries have no extension
                continue
            out = subprocess.run(["otool", "-l", path], capture_output=True, text=True).stdout
            m = re.search(r"LC_BUILD_VERSION.*?minos (\d+)\.(\d+)", out, re.S)
            if m:
                found[os.path.relpath(path, app)] = (int(m.group(1)), int(m.group(2)))
    return found


def fmt(v):
    return ".".join(str(x) for x in v)


def main(path: str) -> int:
    path = path.rstrip("/")
    if path.endswith(".app"):
        mins = macos_minimums(path)
        if not mins:
            print("No Qt frameworks found to check.", file=sys.stderr)
            return 1
        worst_file = max(mins, key=mins.get)
        worst = mins[worst_file]
        with open(os.path.join(path, "Contents", "Info.plist"), "rb") as f:
            declared = tuple(int(x) for x in plistlib.load(f)["LSMinimumSystemVersion"].split("."))
        print(f"Qt needs macOS {fmt(worst)} ({worst_file}); app declares {fmt(declared)}; "
              f"README says {fmt(MAC_MINIMUM)}")
        ok = True
        if worst > MAC_MINIMUM:
            print(f"::error::Qt now needs macOS {fmt(worst)}, newer than the documented "
                  f"{fmt(MAC_MINIMUM)}. Update the requirements.")
            ok = False
        if declared < worst:
            print(f"::error::Info.plist minimum {fmt(declared)} is older than Qt's {fmt(worst)}.")
            ok = False
        return 0 if ok else 1

    # The app's own architecture, from its ELF header (e_machine), not this machine's.
    with open(os.path.join(path, "DiskMosaic"), "rb") as f:
        machine = int.from_bytes(f.read(20)[18:20], "little")
    arch = {0x3E: "x86_64", 0xB7: "aarch64"}.get(machine, f"machine-{machine:#x}")
    need, who = glibc_needed(path)
    limit = MAX_GLIBC.get(arch)
    print(f"{arch} build needs glibc {fmt(need)} ({who}); README says {fmt(limit) if limit else '?'}")
    if limit is None or need > limit:
        print(f"::error::This build needs glibc {fmt(need)}, newer than the documented "
              f"{fmt(limit) if limit else '(none for ' + arch + ')'}. Update the requirements.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
