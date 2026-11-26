import os
import tempfile
import unittest

from diskmosaic.filetypes import extension_stats
from diskmosaic.scanner import ScanOptions, file_extension, remove_node, scan
from diskmosaic.treemap import TileIndex, hit_test, layout_tree, squarify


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
        root = scan(self.tmp.name)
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
        root = scan(self.tmp.name)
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
        stats = {s.ext: s for s in extension_stats(scan(self.tmp.name))}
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

    def test_allocated_size_option(self):
        root = scan(self.tmp.name, ScanOptions(allocated_size=True))
        self.assertGreater(root.size, 0)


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
            root = scan(d)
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
