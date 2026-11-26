"""Paints a treemap layout with Qt. Used by the window and by --render."""
from __future__ import annotations

from typing import Dict, Iterable, Optional, Tuple

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPen

from .treemap import layout_tree

BACKGROUND = QColor(28, 30, 36)
FOLDER_LINE = QColor(18, 19, 23)


def paint_treemap(image: QImage, root, colors: Dict[str, Tuple[int, int, int]],
                  default_color=(150, 150, 158)):
    """Paint *root* into *image* and return (file_tiles, folder_tiles)."""
    w, h = image.width(), image.height()
    image.fill(BACKGROUND)
    files, folders = layout_tree(root, (0.0, 0.0, float(w), float(h)), min_area=1.0, pad=1.5)
    p = QPainter(image)
    p.setRenderHint(QPainter.Antialiasing, False)

    # Folder frames first, darker the deeper they go, so nesting is visible.
    p.setPen(Qt.NoPen)
    for t in folders:
        shade = max(16, 46 - 5 * t.depth)
        p.fillRect(QRectF(t.x, t.y, t.w, t.h), QColor(shade, shade + 2, shade + 8))

    cache: Dict[Tuple[int, int, int], Tuple[QColor, QColor, QColor]] = {}
    for t in files:
        rgb = colors.get(t.node.ext, default_color)
        cols = cache.get(rgb)
        if cols is None:
            base = QColor(*rgb)
            cols = (base, base.lighter(150), base.darker(165))
            cache[rgb] = cols
        base, light, dark = cols
        r = QRectF(t.x, t.y, t.w, t.h)
        if t.w * t.h >= 30 and t.w >= 3 and t.h >= 3:
            # Soft "tile" shading: bright upper-left, dark lower-right edge.
            g = QLinearGradient(t.x, t.y, t.x + t.w, t.y + t.h)
            g.setColorAt(0.0, light)
            g.setColorAt(0.45, base)
            g.setColorAt(1.0, dark)
            p.fillRect(r, g)
            p.setPen(QPen(dark, 1))
            p.drawRect(r.adjusted(0, 0, -1, -1))
            p.setPen(Qt.NoPen)
        else:
            p.fillRect(r, base)
    p.end()
    return files, folders


def draw_highlights(painter: QPainter, tiles: Iterable, color=QColor(255, 255, 255),
                    width: float = 2.0):
    pen_outer = QPen(QColor(0, 0, 0), width + 2)
    pen_inner = QPen(color, width)
    for t in tiles:
        r = QRectF(t.x, t.y, t.w, t.h).adjusted(1, 1, -1, -1)
        painter.setPen(pen_outer)
        painter.drawRect(r)
        painter.setPen(pen_inner)
        painter.drawRect(r)


def render_png(root, colors, path: str, width: int = 1200, height: int = 800,
               highlight_node: Optional[object] = None) -> None:
    image = QImage(width, height, QImage.Format_RGB32)
    files, folders = paint_treemap(image, root, colors)
    if highlight_node is not None:
        p = QPainter(image)
        draw_highlights(p, [t for t in files + folders if t.node is highlight_node])
        p.end()
    if not image.save(path):
        raise OSError(f"could not write {path}")
