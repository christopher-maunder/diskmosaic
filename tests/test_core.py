import os
import tempfile
import unittest
from unittest import mock

from diskmosaic import macaccess, scanner
from diskmosaic.filetypes import extension_stats
from diskmosaic.scanner import ScanOptions, file_extension, remove_node, scan
from diskmosaic.treemap import TileIndex, hit_test, layout_tree, squarify

# Most tests check exact byte counts, so they count file length.
LENGTH = ScanOptions(allocated_size=False)


def write(path, n):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(b"x" * n)


class ScannerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = self.tmp.name
        write(os.path.join(d, "a", "big.mp4"), 50_000)
        write(os.path.join(d, "a", "small.txt"), 1_000)
        write(os.path.join(d, "b", "c", "photo.JPG"), 20_000)
        write(os.path.join(d, "b", "notes"), 500)
        write(os.path.join(d, ".hidden"), 100)
        os.link(os.path.join(d, "a", "big.mp4"), os.path.join(d, "b", "hardlink.mp4"))
        os.symlink(os.path.join(d, "a"), os.path.join(d, "link_to_a"))

    def tearDown(self):
        self.tmp.cleanup()

    def test_totals(self):
        root = scan(self.tmp.name, LENGTH)
        # Hard link counted once; symlinked folder not followed.
        self.assertEqual(root.size, 50_000 + 1_000 + 20_000 + 500 + 100
                         + os.lstat(os.path.join(self.tmp.name, "link_to_a")).st_size)
        sizes = [c.size for c in root.children]
        self.assertEqual(sizes, sorted(sizes, reverse=True))   # biggest first
        a = next(c for c in root.children if c.name == "a")
        b = next(c for c in root.children if c.name == "b")
        self.assertEqual(a.files, 2)
        # The hard-linked file is counted under whichever name was scanned first.
        big = next(c for c in a.children if c.name == "big.mp4")
        hard = next(c for c in b.children if c.name == "hardlink.mp4")
        self.assertEqual(sorted([big.size, hard.size]), [0, 50_000])
        link = next(c for c in root.children if c.name == "link_to_a")
        self.assertFalse(link.is_dir)

    def test_remove_node_updates_parents(self):
        root = scan(self.tmp.name, LENGTH)
        a = next(c for c in root.children if c.name == "a")
        before, removed = root.size, a.size
        remove_node(a)
        self.assertEqual(root.size, before - removed)
        self.assertEqual(root.files, 5)
        self.assertNotIn(a, root.children)

    def test_extensions(self):
        self.assertEqual(file_extension("photo.JPG"), ".jpg")
        self.assertEqual(file_extension(".bashrc"), "")
        self.assertEqual(file_extension("notes"), "")
        stats = {s.ext: s for s in extension_stats(scan(self.tmp.name, LENGTH))}
        self.assertEqual(stats[".mp4"].files, 2)
        self.assertEqual(stats[".mp4"].bytes, 50_000)   # second name of the hard link is 0
        self.assertEqual(stats[".jpg"].bytes, 20_000)

    def test_unreadable_folder(self):
        if os.geteuid() == 0:
            self.skipTest("root can read everything")
        locked = os.path.join(self.tmp.name, "locked")
        os.mkdir(locked)
        os.chmod(locked, 0)
        try:
            root = scan(self.tmp.name)
            node = next(c for c in root.children if c.name == "locked")
            self.assertIsNotNone(node.error)
        finally:
            os.chmod(locked, 0o755)

    def test_error_while_listing_folder_keeps_scanning(self):
        # e.g. a cloud folder whose listing times out part way through.
        real_scandir = scanner.os.scandir
        flaky = os.path.join(self.tmp.name, "b")

        class FailsAfterFirst:
            def __init__(self, it):
                self.it, self.n = it, 0
            def __enter__(self):
                return self
            def __exit__(self, *exc):
                self.it.close()
            def __iter__(self):
                return self
            def __next__(self):
                self.n += 1
                if self.n > 1:
                    raise TimeoutError(60, "Operation timed out", flaky)
                return next(self.it)

        def fake_scandir(path):
            it = real_scandir(path)
            return FailsAfterFirst(it) if path == flaky else it

        with mock.patch.object(scanner.os, "scandir", fake_scandir):
            root = scan(self.tmp.name, LENGTH)
        b = next(c for c in root.children if c.name == "b")
        self.assertIn("timed out", b.error)
        self.assertEqual(len(b.children), 1)            # what was read is kept
        a = next(c for c in root.children if c.name == "a")
        self.assertEqual(a.files, 2)                    # rest of the scan finished

    def test_online_only_items_are_not_opened_or_counted(self):
        real_scandir = scanner.os.scandir
        opened = []

        class Entry:
            def __init__(self, e):
                self.e, self.name, self.path = e, e.name, e.path
            def is_symlink(self):
                return self.e.is_symlink()
            def stat(self, follow_symlinks=True):
                st = self.e.stat(follow_symlinks=follow_symlinks)
                if self.name in ("c", "notes"):        # pretend these are in the cloud
                    return mock.Mock(**{k: getattr(st, k) for k in (
                        "st_mode", "st_size", "st_mtime", "st_dev", "st_ino",
                        "st_nlink", "st_blocks")}, st_flags=scanner.SF_DATALESS)
                return st

        class Wrapped:
            def __init__(self, path):
                opened.append(path)
                self.it = real_scandir(path)
            def __enter__(self):
                return self
            def __exit__(self, *exc):
                self.it.close()
            def __iter__(self):
                return self
            def __next__(self):
                return Entry(next(self.it))

        with mock.patch.object(scanner.os, "scandir", Wrapped):
            root = scan(self.tmp.name, LENGTH)
        b = next(c for c in root.children if c.name == "b")
        c = next(x for x in b.children if x.name == "c")
        notes = next(x for x in b.children if x.name == "notes")
        self.assertEqual(c.error, scanner.ONLINE_ONLY)
        self.assertNotIn(os.path.join(self.tmp.name, "b", "c"), opened)
        self.assertEqual((c.size, notes.size), (0, 0))
        self.assertEqual(notes.error, scanner.ONLINE_ONLY)

    def test_allocated_size_option(self):
        root = scan(self.tmp.name, ScanOptions(allocated_size=True))
        self.assertGreater(root.size, 0)

    def test_default_counts_space_on_disk_not_sparse_length(self):
        # Like a Docker or VM disk image: huge length, little actually stored.
        with open(os.path.join(self.tmp.name, "disk.img"), "wb") as f:
            f.truncate(1 << 30)
        on_disk = next(c for c in scan(self.tmp.name).children if c.name == "disk.img")
        length = next(c for c in scan(self.tmp.name, LENGTH).children if c.name == "disk.img")
        self.assertEqual(length.size, 1 << 30)
        self.assertLess(on_disk.size, 1 << 20)


class FullDiskAccessTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = os.path.join(os.path.realpath(self.tmp.name), "home")
        for rel in ("Documents", "Library/Containers", "Movies"):
            os.makedirs(os.path.join(self.home, rel))
        write(os.path.join(self.home, "Documents", "doc.txt"), 100)
        write(os.path.join(self.home, "Movies", "clip.mov"), 200)

    def tearDown(self):
        self.tmp.cleanup()

    def test_protected_inside(self):
        found = macaccess.protected_inside(self.home, home=self.home)
        self.assertEqual(sorted(found), [os.path.join(self.home, "Documents"),
                                         os.path.join(self.home, "Library/Containers")])
        # Scanning the parent of the home folder (like / or /Users) reaches them too.
        self.assertEqual(len(macaccess.protected_inside(self.tmp.name, home=self.home)), 2)
        # Scanning inside a protected folder: macOS asks just once, so no list.
        docs = os.path.join(self.home, "Documents")
        self.assertEqual(macaccess.protected_inside(docs, home=self.home), [])
        # A folder that holds no protected places.
        self.assertEqual(macaccess.protected_inside(os.path.join(self.home, "Movies"),
                                                    home=self.home), [])

    def test_needs_access_folders_are_left_unopened(self):
        protected = macaccess.protected_inside(self.home, home=self.home)
        opened = []
        real_scandir = scanner.os.scandir
        def spy(path):
            opened.append(path)
            return real_scandir(path)
        with mock.patch.object(scanner.os, "scandir", spy):
            root = scan(self.home, ScanOptions(allocated_size=False, needs_access=protected))
        docs = next(c for c in root.children if c.name == "Documents")
        self.assertEqual(docs.error, scanner.NEEDS_ACCESS)
        self.assertEqual(docs.size, 0)
        self.assertFalse(any(p in opened for p in protected))
        self.assertEqual(root.size, 200)                 # Movies still scanned

    @unittest.skipUnless(macaccess.IS_MAC, "macOS only")
    def test_has_full_disk_access_runs_without_error(self):
        self.assertIn(macaccess.has_full_disk_access(), (True, False))


class TreemapTests(unittest.TestCase):
    def test_squarify_areas(self):
        sizes = [6, 6, 4, 3, 2, 2, 1]
        rects = squarify(sizes, (0, 0, 600, 400))
        total = sum(sizes)
        for s, (x, y, w, h) in zip(sizes, rects):
            self.assertAlmostEqual(w * h, s / total * 600 * 400, delta=1e-6)
            self.assertGreaterEqual(x, -1e-9)
            self.assertGreaterEqual(y, -1e-9)
            self.assertLessEqual(x + w, 600 + 1e-6)
            self.assertLessEqual(y + h, 400 + 1e-6)
        # No overlaps.
        for i, a in enumerate(rects):
            for b in rects[i + 1:]:
                ox = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
                oy = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
                self.assertFalse(ox > 1e-6 and oy > 1e-6)

    def test_layout_and_hit(self):
        with tempfile.TemporaryDirectory() as d:
            write(os.path.join(d, "x", "one.bin"), 3000)
            write(os.path.join(d, "two.bin"), 1000)
            root = scan(d, LENGTH)
            files, folders = layout_tree(root, (0, 0, 400, 300))
            self.assertEqual(len(files), 2)
            big = max(files, key=lambda t: t.w * t.h)
            self.assertEqual(big.node.name, "one.bin")
            hit = hit_test(files, folders, big.x + big.w / 2, big.y + big.h / 2)
            self.assertIs(hit, big.node)
            idx = TileIndex(files, folders, 400, 300)
            for t in files:
                self.assertIs(idx.hit(t.x + t.w / 2, t.y + t.h / 2), t.node)


if __name__ == "__main__":
    unittest.main()
