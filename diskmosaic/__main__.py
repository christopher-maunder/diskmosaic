"""Command line entry point.

    python -m diskmosaic [FOLDER]                 open the window (and scan FOLDER)
    python -m diskmosaic --summary FOLDER         print the biggest folders and file types
    python -m diskmosaic --render OUT.png FOLDER  save a treemap picture without a window
"""
from __future__ import annotations

import argparse
import os
import sys

from . import version_label


def _summary(root, top: int) -> None:
    from .filetypes import extension_stats
    from .scanner import human_size

    print(f"{root.path()}: {human_size(root.size)} in {root.files:,} files, {root.dirs:,} folders\n")
    print("Biggest items:")
    for c in root.children[:top]:
        share = c.size / root.size * 100 if root.size else 0
        kind = "/" if c.is_dir else ""
        print(f"  {human_size(c.size):>10}  {share:5.1f}%  {c.name}{kind}")
    print("\nBiggest file types:")
    for s in extension_stats(root)[:top]:
        share = s.bytes / root.size * 100 if root.size else 0
        print(f"  {human_size(s.bytes):>10}  {share:5.1f}%  {s.ext or '(none)':<10} {s.files:>8,} files  {s.description}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="diskmosaic", description="See what's using your disk space.")
    ap.add_argument("folder", nargs="?", help="folder to scan")
    ap.add_argument("--summary", action="store_true", help="print a text summary instead of opening the window")
    ap.add_argument("--render", metavar="PNG", help="save a treemap image instead of opening the window")
    ap.add_argument("--size", default="1200x800", help="image size for --render, e.g. 1600x1000")
    ap.add_argument("--top", type=int, default=10, help="rows to show in --summary")
    ap.add_argument("--length", action="store_true", help="count file length instead of space used on disk")
    ap.add_argument("--allocated", action="store_true", help=argparse.SUPPRESS)  # the default now; kept for old scripts
    ap.add_argument("--cross-filesystems", action="store_true", help="also scan other mounted filesystems")
    ap.add_argument("--version", action="version", version=f"%(prog)s {version_label()}")
    ap.add_argument("--self-test", action="store_true",
                    help="check the window works, without a screen (used by CI)")
    args = ap.parse_args(argv)

    if args.self_test:
        from .selftest import main as selftest_main
        return selftest_main()

    if args.summary or args.render:
        if not args.folder:
            ap.error("a folder is needed with --summary or --render")
        from .scanner import DEFAULT_LINUX_SKIP, ScanOptions, scan
        skip = DEFAULT_LINUX_SKIP if sys.platform.startswith("linux") else []
        opts = ScanOptions(one_filesystem=not args.cross_filesystems,
                           allocated_size=not args.length, skip_paths=skip)
        root = scan(args.folder, opts)
        if args.summary:
            _summary(root, args.top)
        if args.render:
            headless_linux = (sys.platform.startswith("linux") and not os.environ.get("DISPLAY")
                              and not os.environ.get("WAYLAND_DISPLAY"))
            if headless_linux:
                os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
            from PySide6.QtGui import QGuiApplication
            from .filetypes import color_map, extension_stats
            from .render import render_png
            app = QGuiApplication.instance() or QGuiApplication([sys.argv[0]])  # noqa: F841
            w, h = (int(v) for v in args.size.lower().split("x"))
            render_png(root, color_map(extension_stats(root)), args.render, w, h)
            print(f"Saved {args.render}")
        return 0

    from .app import main as gui_main
    return gui_main([sys.argv[0]] + ([args.folder] if args.folder else []))


if __name__ == "__main__":
    sys.exit(main())
