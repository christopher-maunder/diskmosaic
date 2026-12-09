"""Self-test of the DiskMosaic window, without a screen.

    DiskMosaic --self-test        (or: python -m diskmosaic --self-test)

Builds a folder of known files in a temporary directory, opens the real main
window on Qt's offscreen platform, and drives it the way a person would: scan,
check the folder tree, file types and tile map, click a tile, zoom in and out,
and delete a file through the real confirmation dialog. Used by the tests and
by CI on every built app, so an update to Qt or the packaging that breaks the
window is caught before release. Never touches the user's settings or files:
its settings live in the temporary directory and it only deletes files it made.
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
from typing import Callable, List, Tuple

# name -> size in bytes; laid out so each check has a known answer.
FILES = {
    "photos/a.jpg": 40_000,
    "photos/b.jpg": 20_000,
    "photos/raw/c.png": 30_000,
    "music/song.mp3": 60_000,
    "docs/notes.txt": 5_000,
    "docs/delete-me.log": 15_000,
}
TOTAL = sum(FILES.values())


def _make_tree(root: str) -> None:
    for rel, size in FILES.items():
        path = os.path.join(root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(b"\x00" * size)


def run(report: Callable[[str], None] = print) -> List[Tuple[str, bool, str]]:
    """Run every check; returns [(check, passed, detail)]."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QSettings, QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox

    results: List[Tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        results.append((name, bool(ok), detail))
        report(f"{'PASS' if ok else 'FAIL'}  {name}{('  (' + detail + ')') if detail else ''}")

    tmp = tempfile.TemporaryDirectory(prefix="diskmosaic-selftest-")
    try:
        # Keep settings (last folder, options) away from the user's real ones.
        QSettings.setDefaultFormat(QSettings.IniFormat)
        QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, os.path.join(tmp.name, "settings"))
        data = os.path.join(tmp.name, "data")
        _make_tree(data)
        data = os.path.realpath(data)

        app = QApplication.instance() or QApplication([sys.argv[0]])
        from . import app as appmod
        from .scanner import NEEDS_ACCESS  # noqa: F401  (import check)

        win = appmod.MainWindow(data)
        win.a_alloc.setChecked(False)          # count file length: exact, known totals
        win.resize(1100, 800)
        win.show()

        def wait(cond, seconds: float = 60.0) -> bool:
            end = time.monotonic() + seconds
            while time.monotonic() < end:
                app.processEvents()
                if cond():
                    return True
                time.sleep(0.01)
            return False

        scanned = wait(lambda: win.worker is None and win.scan_root is not None)
        check("window opens and scans a folder", scanned, data if not scanned else "")
        if not scanned:
            return results
        root = win.scan_root
        check("total size is right", root.size == TOTAL, f"{root.size} vs {TOTAL}")
        check("file and folder counts are right", root.files == len(FILES) and root.dirs == 4,
              f"{root.files} files, {root.dirs} folders")
        check("window title shows the folder", data in win.windowTitle(), win.windowTitle())
        check("status bar shows the totals", "6 files" in win.status.text(), win.status.text())

        top = win.tree_model.index(0, 0)
        check("folder tree shows the scanned folder",
              top.isValid() and top.data(appmod.NODE_ROLE) is root)
        check("folder tree lists its 3 sub-folders", win.tree_model.rowCount(top) == 3,
              str(win.tree_model.rowCount(top)))
        biggest = win.tree_model.index(0, 0, top).data(appmod.NODE_ROLE)
        check("biggest folder comes first", biggest is not None and biggest.name == "photos",
              getattr(biggest, "name", ""))

        exts = [s.ext for s in win.ext_stats]
        check("file types are counted", set(exts) == {".jpg", ".png", ".mp3", ".txt", ".log"},
              ", ".join(exts))
        check("file type list fills in", win.ext_model.rowCount() == 5, str(win.ext_model.rowCount()))

        wait(lambda: not win.treemap._dirty, 5)
        tiles = win.treemap.files
        check("tile map draws a tile for every file", len(tiles) == len(FILES), str(len(tiles)))
        song = next((t for t in tiles if t.node.name == "song.mp3"), None)
        hit = win.treemap.index.hit(song.x + song.w / 2, song.y + song.h / 2) if song else None
        check("tile map finds the file under the pointer", hit is not None and hit.name == "song.mp3",
              getattr(hit, "name", ""))

        # Click a tile: the tree must select the same file.
        if hit is not None:
            win._treemap_clicked(hit)
            app.processEvents()
        check("clicking a tile selects it in the tree", win.selected_node() is hit,
              getattr(win.selected_node(), "name", ""))

        photos = next(c for c in root.children if c.name == "photos")
        win.zoom_to(photos)
        app.processEvents()
        check("zooming into a folder", win.zoom_root is photos and win.treemap.root is photos)
        win.zoom_out()
        app.processEvents()
        check("zooming back out", win.zoom_root is root)

        # Delete a file through the real confirmation dialog.
        docs = next(c for c in root.children if c.name == "docs")
        victim = next(c for c in docs.children if c.name == "delete-me.log")
        win.tree.setCurrentIndex(win.tree_model.index_for(victim))
        app.processEvents()
        seen = {}

        def confirm():
            for w in app.topLevelWidgets():
                if isinstance(w, QMessageBox) and w.isVisible():
                    seen["text"] = w.text()
                    btn = next((b for b in w.buttons() if b.text() == "Delete Permanently"), None)
                    if btn is not None:
                        btn.click()
                        return
            QTimer.singleShot(50, confirm)

        QTimer.singleShot(50, confirm)
        win.delete_selected(permanent=True)
        app.processEvents()
        path = os.path.join(data, "docs", "delete-me.log")
        check("delete asks for confirmation", "delete-me.log" in seen.get("text", ""),
              seen.get("text", "no dialog"))
        check("delete removes the file", not os.path.exists(path))
        check("totals update after delete", root.size == TOTAL - FILES["docs/delete-me.log"],
              str(root.size))
        check("file type list updates after delete", ".log" not in [s.ext for s in win.ext_stats])

        # Refuses to delete the scanned folder itself.
        win.tree.setCurrentIndex(win.tree_model.index_for(root))
        win.delete_selected(permanent=True)
        check("won't delete the scanned folder", os.path.isdir(data))

        shot = win.grab()
        check("window draws", not shot.isNull() and shot.width() > 0)
        win.close()
        app.processEvents()
        return results
    finally:
        tmp.cleanup()


def main() -> int:
    results = run()
    failed = [r for r in results if not r[1]]
    print(f"\n{len(results) - len(failed)} of {len(results)} checks passed")
    return 1 if failed else 0
