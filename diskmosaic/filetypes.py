"""File-type statistics and the color palette used by the treemap."""
from __future__ import annotations

import colorsys
from typing import Dict, List, Tuple

from .scanner import iter_files

# DiskMosaic's own palette: evenly spaced hues, alternating lightness so
# neighbours in the ranking stay distinguishable.
_PALETTE_SIZE = 16
OTHER_COLOR = (150, 150, 158)
NO_EXT_COLOR = (110, 110, 118)


def _make_palette(n: int) -> List[Tuple[int, int, int]]:
    out = []
    golden = 0.381966
    hue = 0.58
    for i in range(n):
        light = 0.55 if i % 2 == 0 else 0.42
        sat = 0.70 if i % 3 else 0.85
        r, g, b = colorsys.hls_to_rgb(hue % 1.0, light, sat)
        out.append((int(r * 255), int(g * 255), int(b * 255)))
        hue += golden
    return out


PALETTE = _make_palette(_PALETTE_SIZE)

DESCRIPTIONS = {
    ".jpg": "JPEG image", ".jpeg": "JPEG image", ".png": "PNG image", ".gif": "GIF image",
    ".heic": "HEIC image", ".webp": "WebP image", ".raw": "Raw image", ".dng": "Raw image",
    ".mp4": "MP4 video", ".mov": "QuickTime video", ".mkv": "Matroska video", ".avi": "AVI video",
    ".mp3": "MP3 audio", ".m4a": "AAC audio", ".flac": "FLAC audio", ".wav": "WAV audio",
    ".pdf": "PDF document", ".doc": "Word document", ".docx": "Word document",
    ".xls": "Excel workbook", ".xlsx": "Excel workbook", ".ppt": "PowerPoint deck",
    ".pptx": "PowerPoint deck", ".txt": "Text", ".md": "Markdown", ".csv": "CSV data",
    ".json": "JSON data", ".xml": "XML data", ".html": "Web page", ".log": "Log file",
    ".zip": "Zip archive", ".gz": "Gzip archive", ".tar": "Tar archive", ".xz": "XZ archive",
    ".7z": "7-Zip archive", ".dmg": "Disk image", ".iso": "Disc image", ".img": "Disk image",
    ".pkg": "Installer package", ".deb": "Debian package", ".rpm": "RPM package",
    ".app": "Application", ".so": "Shared library", ".dylib": "Shared library",
    ".a": "Static library", ".o": "Object file", ".py": "Python source", ".pyc": "Python bytecode",
    ".js": "JavaScript", ".ts": "TypeScript", ".c": "C source", ".h": "C header",
    ".cpp": "C++ source", ".rs": "Rust source", ".go": "Go source", ".java": "Java source",
    ".class": "Java class", ".jar": "Java archive", ".db": "Database", ".sqlite": "SQLite database",
    ".vmdk": "Virtual disk", ".qcow2": "Virtual disk", ".vdi": "Virtual disk",
    "": "No extension",
}


class ExtStat:
    __slots__ = ("ext", "bytes", "files", "color")

    def __init__(self, ext: str):
        self.ext = ext
        self.bytes = 0
        self.files = 0
        self.color = OTHER_COLOR

    @property
    def description(self) -> str:
        return DESCRIPTIONS.get(self.ext, (self.ext[1:].upper() + " file") if self.ext else "No extension")


def extension_stats(root) -> List[ExtStat]:
    """Totals per extension, largest first, with colors assigned."""
    stats: Dict[str, ExtStat] = {}
    for f in iter_files(root):
        s = stats.get(f.ext)
        if s is None:
            s = stats[f.ext] = ExtStat(f.ext)
        s.bytes += f.size
        s.files += 1
    ranked = sorted(stats.values(), key=lambda s: s.bytes, reverse=True)
    i = 0
    for s in ranked:
        if s.ext == "":
            s.color = NO_EXT_COLOR
        elif i < len(PALETTE):
            s.color = PALETTE[i]
            i += 1
        else:
            s.color = OTHER_COLOR
    return ranked


def color_map(stats: List[ExtStat]) -> Dict[str, Tuple[int, int, int]]:
    return {s.ext: s.color for s in stats}
