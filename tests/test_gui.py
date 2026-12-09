import unittest

try:
    import PySide6  # noqa: F401
    HAVE_QT = True
except ImportError:
    HAVE_QT = False


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class WindowTests(unittest.TestCase):
    def test_window_self_test(self):
        """Scan, tree, file types, tile map, click, zoom and delete in the real window."""
        from diskmosaic import selftest
        results = selftest.run(report=lambda line: None)
        failed = [f"{name} ({detail})" for name, ok, detail in results if not ok]
        self.assertGreaterEqual(len(results), 20)
        self.assertEqual(failed, [])


if __name__ == "__main__":
    unittest.main()
