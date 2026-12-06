"""Filesystem scanner: builds an in-memory tree of folders and files with sizes.

Pure Python (no Qt), so it can be tested and used from the command line.
"""
from __future__ import annotations

import os
import stat
import sys
import threading
import time
from typing import Callable, List, Optional


class Node:
    """One file or folder in the scanned tree."""

    __slots__ = (
        "name", "parent", "children", "size", "files", "dirs",
        "mtime", "is_dir", "ext", "error", "row", "sortver",
    )

    def __init__(self, name: str, parent: Optional["Node"], is_dir: bool,
                 size: int = 0, mtime: float = 0.0):
        self.name = name
        self.parent = parent
        self.is_dir = is_dir
        self.children: Optional[List["Node"]] = [] if is_dir else None
        self.size = size          # bytes (aggregated for folders)
        self.files = 0 if is_dir else 1   # files below (aggregated)
        self.dirs = 0             # sub-folders below (aggregated)
        self.mtime = mtime        # newest modification time below
        self.ext = "" if is_dir else file_extension(name)
        self.error: Optional[str] = None
        self.row = 0              # position in parent's (sorted) children
        self.sortver = -1         # used by the GUI model to sort lazily

    # -- helpers ---------------------------------------------------------
    def path(self) -> str:
        parts = []
        node = self
        while node is not None:
            parts.append(node.name)
            node = node.parent
        parts.reverse()
        return os.path.join(*parts) if parts else ""

    @property
    def items(self) -> int:
        return self.files + self.dirs

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        kind = "dir" if self.is_dir else "file"
        return f"<Node {kind} {self.name!r} {self.size}B>"


def file_extension(name: str) -> str:
    """Lower-case extension including the dot, or '' if there is none.

    Dotfiles such as '.bashrc' have no extension.
    """
    dot = name.rfind(".")
    if dot <= 0 or dot == len(name) - 1:
        return ""
    ext = name[dot:].lower()
    # Very long "extensions" are usually not extensions at all.
    if len(ext) > 12 or " " in ext:
        return ""
    if ext[1:].isdigit():
        # Versioned libraries: libfoo.so.6 / libfoo.6.dylib style names.
        lower = name.lower()
        if ".so." in lower:
            return ".so"
        return ""
    return sys.intern(ext)


class ScanOptions:
    def __init__(self, one_filesystem: bool = True, follow_symlinks: bool = False,
                 allocated_size: bool = True, skip_paths: Optional[List[str]] = None,
                 needs_access: Optional[List[str]] = None):
        # Stay on the filesystem of the starting folder (skips /proc, mounts, ...).
        self.one_filesystem = one_filesystem
        # Symlinks are never followed by default, so nothing is counted twice.
        self.follow_symlinks = follow_symlinks
        # Report space used on disk (blocks) rather than file length, so sparse
        # files (VM and Docker disk images) and compressed files count what
        # they really take up.
        self.allocated_size = allocated_size
        self.skip_paths = set(os.path.abspath(p) for p in (skip_paths or []))
        # Folders to leave unopened because macOS would ask for permission to
        # open them (see macaccess.py). They show as NEEDS_ACCESS.
        self.needs_access = set(os.path.abspath(p) for p in (needs_access or []))


DEFAULT_LINUX_SKIP = ["/proc", "/sys", "/dev", "/run"]
MAC_DATA_VOLUME = "/System/Volumes/Data"
# macOS st_flags bit for cloud placeholders (iCloud Drive, Google Drive, Dropbox,
# OneDrive...) whose contents aren't on this disk. Opening one makes macOS fetch
# it over the network, which is slow and can time out.
SF_DATALESS = 0x40000000
ONLINE_ONLY = "online only, not on this disk (skipped)"
NEEDS_ACCESS = "needs Full Disk Access (skipped)"


class ScanCancelled(Exception):
    pass


ProgressFn = Callable[[int, int, str], None]


def scan(root_path: str, options: Optional[ScanOptions] = None,
         progress: Optional[ProgressFn] = None,
         cancel: Optional[threading.Event] = None,
         progress_interval: float = 0.15) -> Node:
    """Scan *root_path* and return the root Node with aggregated totals.

    progress(files_seen, bytes_seen, current_folder) is called every
    *progress_interval* seconds. Setting *cancel* aborts with ScanCancelled.
    """
    options = options or ScanOptions()
    root_path = os.path.abspath(os.path.expanduser(root_path))
    st = os.stat(root_path)
    if not stat.S_ISDIR(st.st_mode):
        raise NotADirectoryError(root_path)

    root = Node(root_path, None, True, 0, st.st_mtime)
    allowed_devs = {st.st_dev}
    skip_paths = set(options.skip_paths)
    if sys.platform == "darwin":
        # macOS splits the disk into a read-only system volume and a data volume
        # joined by "firmlinks" (/Users, /Applications, ...). Treat both as one
        # filesystem, and skip the data volume's own mount point so nothing is
        # counted twice.
        try:
            allowed_devs.add(os.stat(MAC_DATA_VOLUME).st_dev)
            skip_paths.add(MAC_DATA_VOLUME)
        except OSError:
            pass
    seen_inodes = set()          # (dev, ino) of hard-linked files already counted
    files_seen = 0
    bytes_seen = 0
    last_report = 0.0

    stack = [(root, root_path)]
    while stack:
        if cancel is not None and cancel.is_set():
            raise ScanCancelled()
        folder, folder_path = stack.pop()
        try:
            it = os.scandir(folder_path)
        except OSError as exc:
            folder.error = exc.strerror or str(exc)
            continue
        with it:
            for entry in _entries(it, folder):
                try:
                    is_link = entry.is_symlink()
                    if is_link and not options.follow_symlinks:
                        est = entry.stat(follow_symlinks=False)
                        node = Node(entry.name, folder, False,
                                    _size(est, options), est.st_mtime)
                        folder.children.append(node)
                        files_seen += 1
                        bytes_seen += node.size
                        continue
                    est = entry.stat(follow_symlinks=options.follow_symlinks)
                except OSError as exc:
                    node = Node(entry.name, folder, False)
                    node.error = exc.strerror or str(exc)
                    folder.children.append(node)
                    continue

                if stat.S_ISDIR(est.st_mode):
                    sub_path = entry.path
                    child = Node(entry.name, folder, True, 0, est.st_mtime)
                    folder.children.append(child)
                    if options.one_filesystem and est.st_dev not in allowed_devs:
                        child.error = "other filesystem (skipped)"
                        continue
                    if sub_path in skip_paths:
                        child.error = "skipped"
                        continue
                    if sub_path in options.needs_access:
                        child.error = NEEDS_ACCESS
                        continue
                    if _online_only(est):
                        child.error = ONLINE_ONLY
                        continue
                    stack.append((child, sub_path))
                else:
                    online_only = _online_only(est)
                    # An online-only file takes no space on this disk.
                    size = 0 if online_only else _size(est, options)
                    if est.st_nlink > 1 and stat.S_ISREG(est.st_mode):
                        key = (est.st_dev, est.st_ino)
                        if key in seen_inodes:
                            size = 0     # already counted under another name
                        else:
                            seen_inodes.add(key)
                    node = Node(entry.name, folder, False, size, est.st_mtime)
                    if online_only:
                        node.error = ONLINE_ONLY
                    folder.children.append(node)
                    files_seen += 1
                    bytes_seen += size

        if progress is not None:
            now = time.monotonic()
            if now - last_report >= progress_interval:
                last_report = now
                progress(files_seen, bytes_seen, folder_path)

    aggregate(root)
    if progress is not None:
        progress(files_seen, bytes_seen, root_path)
    return root


def _entries(it, folder: Node):
    """Yield entries from a scandir iterator. If reading the folder fails part
    way (a network timeout, a disk error), note it on the folder and keep what
    was read, instead of abandoning the whole scan."""
    while True:
        try:
            entry = next(it)
        except StopIteration:
            return
        except OSError as exc:
            folder.error = f"couldn't read all of this folder: {exc.strerror or exc}"
            return
        yield entry


def _online_only(st: os.stat_result) -> bool:
    return bool(getattr(st, "st_flags", 0) & SF_DATALESS)


def _size(st: os.stat_result, options: ScanOptions) -> int:
    if options.allocated_size:
        blocks = getattr(st, "st_blocks", None)
        if blocks is not None:
            return blocks * 512
    return st.st_size


def aggregate(root: Node) -> None:
    """Recompute size/files/dirs/mtime for every folder (post-order, iterative)."""
    order = []
    stack = [root]
    while stack:
        n = stack.pop()
        if n.is_dir:
            order.append(n)
            stack.extend(c for c in n.children if c.is_dir)
    for n in reversed(order):
        size = files = dirs = 0
        mtime = n.mtime
        for c in n.children:
            size += c.size
            files += c.files
            if c.is_dir:
                dirs += 1 + c.dirs
            if c.mtime > mtime:
                mtime = c.mtime
        n.size, n.files, n.dirs, n.mtime = size, files, dirs, mtime
        n.children.sort(key=lambda c: c.size, reverse=True)
        for i, c in enumerate(n.children):
            c.row = i


def remove_node(node: Node) -> None:
    """Detach *node* from the tree and subtract its totals from its ancestors."""
    parent = node.parent
    if parent is None:
        return
    parent.children.remove(node)
    for i, c in enumerate(parent.children):
        c.row = i
    p = parent
    while p is not None:
        p.size -= node.size
        p.files -= node.files
        p.dirs -= node.dirs + (1 if node.is_dir else 0)
        p = p.parent
    node.parent = None


def iter_files(root: Node):
    """Yield every file node below *root*."""
    stack = [root]
    while stack:
        n = stack.pop()
        if n.is_dir:
            stack.extend(n.children)
        else:
            yield n


def human_size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unit == "TB":
            if unit == "B":
                return f"{int(n)} B"
            return f"{n:.1f} {unit}"
        n /= 1024.0
    return f"{n:.1f} PB"  # pragma: no cover
