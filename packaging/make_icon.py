"""Draw DiskMosaic's icon as a 1024x1024 PNG (used for the macOS app bundle)."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPainterPath  # noqa: E402

TILES = [((0.10, 0.10, 0.48, 0.48), (64, 140, 230)), ((0.62, 0.10, 0.28, 0.28), (240, 170, 50)),
         ((0.62, 0.42, 0.28, 0.16), (90, 200, 120)), ((0.10, 0.62, 0.28, 0.28), (220, 80, 110)),
         ((0.42, 0.62, 0.48, 0.28), (150, 110, 220))]


def main(out: str, size: int = 1024) -> None:
    app = QGuiApplication.instance() or QGuiApplication([])  # noqa: F841
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    bg = QPainterPath()
    bg.addRoundedRect(QRectF(size * 0.04, size * 0.04, size * 0.92, size * 0.92), size * 0.2, size * 0.2)
    p.fillPath(bg, QColor(30, 32, 40))
    for (x, y, w, h), rgb in TILES:
        path = QPainterPath()
        path.addRoundedRect(QRectF(x * size, y * size, w * size, h * size), size * 0.03, size * 0.03)
        p.fillPath(path, QColor(*rgb))
    p.end()
    if not img.save(out):
        raise SystemExit(f"could not write {out}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "icon.png")
