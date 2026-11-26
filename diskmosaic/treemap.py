"""Squarified treemap layout (Bruls, Huizing & van Wijk, 2000).

Pure Python. layout_tree() turns a scanned Node tree into a flat list of
rectangles that the GUI paints and hit-tests.
"""
from __future__ import annotations

from typing import List, Sequence, Tuple

Rect = Tuple[float, float, float, float]  # x, y, w, h


def squarify(sizes: Sequence[float], rect: Rect) -> List[Rect]:
    """Lay out *sizes* (sorted largest first) in *rect*; returns one rect per size."""
    x, y, w, h = rect
    total = float(sum(sizes))
    out: List[Rect] = []
    if total <= 0 or w <= 0 or h <= 0 or not sizes:
        return [(x, y, 0.0, 0.0) for _ in sizes]
    scale = (w * h) / total
    areas = [s * scale for s in sizes]

    i = 0
    n = len(areas)
    while i < n:
        short = min(w, h)
        if short <= 0:
            out.extend((x, y, 0.0, 0.0) for _ in range(n - i))
            break
        # Grow the current row while the worst aspect ratio improves.
        row_sum = areas[i]
        row_min = row_max = areas[i]
        worst = _worst(row_sum, row_min, row_max, short)
        j = i + 1
        while j < n:
            a = areas[j]
            s2 = row_sum + a
            mn = min(row_min, a)
            mx = max(row_max, a)
            new_worst = _worst(s2, mn, mx, short)
            if new_worst > worst:
                break
            row_sum, row_min, row_max, worst = s2, mn, mx, new_worst
            j += 1

        # Place items i..j-1 as a strip along the short side.
        thickness = row_sum / short if short else 0.0
        if w >= h:   # vertical strip on the left
            cy = y
            for a in areas[i:j]:
                ih = a / thickness if thickness else 0.0
                out.append((x, cy, thickness, ih))
                cy += ih
            x += thickness
            w -= thickness
        else:        # horizontal strip on top
            cx = x
            for a in areas[i:j]:
                iw = a / thickness if thickness else 0.0
                out.append((cx, y, iw, thickness))
                cx += iw
            y += thickness
            h -= thickness
        i = j
    return out


def _worst(row_sum: float, row_min: float, row_max: float, short: float) -> float:
    if row_min <= 0:
        return float("inf")
    s2 = row_sum * row_sum
    l2 = short * short
    return max(l2 * row_max / s2, s2 / (l2 * row_min))


class Tile:
    __slots__ = ("node", "x", "y", "w", "h", "depth")

    def __init__(self, node, x, y, w, h, depth):
        self.node, self.x, self.y, self.w, self.h, self.depth = node, x, y, w, h, depth

    def contains(self, px: float, py: float) -> bool:
        return self.x <= px < self.x + self.w and self.y <= py < self.y + self.h


def layout_tree(root, rect: Rect, min_area: float = 1.0, pad: float = 1.0,
                header: float = 0.0) -> Tuple[List[Tile], List[Tile]]:
    """Return (file_tiles, folder_tiles) for *root* laid out in *rect*.

    Folders larger than a few pixels get a *pad* inset so the nesting shows.
    Items smaller than *min_area* square pixels are merged into their parent.
    """
    files: List[Tile] = []
    folders: List[Tile] = []
    stack = [(root, rect, 0)]
    while stack:
        node, (x, y, w, h), depth = stack.pop()
        if w * h < min_area:
            continue
        if not node.is_dir:
            files.append(Tile(node, x, y, w, h, depth))
            continue
        folders.append(Tile(node, x, y, w, h, depth))
        kids = [c for c in node.children if c.size > 0]
        if not kids:
            continue
        inset = pad if (w > 6 * pad and h > 6 * pad) else 0.0
        top = header if (h > 4 * header and w > 40) else 0.0
        inner = (x + inset, y + inset + top, w - 2 * inset, h - 2 * inset - top)
        if inner[2] <= 0 or inner[3] <= 0:
            continue
        rects = squarify([c.size for c in kids], inner)
        for child, r in zip(kids, rects):
            stack.append((child, r, depth + 1))
    return files, folders


class TileIndex:
    """Grid buckets so hit-testing stays fast with hundreds of thousands of tiles."""

    def __init__(self, file_tiles: List[Tile], folder_tiles: List[Tile],
                 width: float, height: float, cells: int = 48):
        self.cw = max(1.0, width / cells)
        self.ch = max(1.0, height / cells)
        self.files = self._bucket(file_tiles)
        self.folders = self._bucket(folder_tiles)

    def _bucket(self, tiles):
        grid = {}
        for t in tiles:
            x0, x1 = int(t.x // self.cw), int((t.x + t.w) // self.cw)
            y0, y1 = int(t.y // self.ch), int((t.y + t.h) // self.ch)
            for gx in range(x0, x1 + 1):
                for gy in range(y0, y1 + 1):
                    grid.setdefault((gx, gy), []).append(t)
        return grid

    def hit(self, px: float, py: float):
        key = (int(px // self.cw), int(py // self.ch))
        return hit_test(self.files.get(key, ()), self.folders.get(key, ()), px, py)


def hit_test(file_tiles: List[Tile], folder_tiles: List[Tile], px: float, py: float):
    """Return the deepest node under the point (a file if possible)."""
    for t in file_tiles:
        if t.contains(px, py):
            return t.node
    best = None
    for t in folder_tiles:
        if t.contains(px, py) and (best is None or t.depth > best.depth):
            best = t
    return best.node if best else None
