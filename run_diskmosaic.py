"""Launcher for packaging tools such as PyInstaller: same as `python -m diskmosaic`."""
import sys

from diskmosaic.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
