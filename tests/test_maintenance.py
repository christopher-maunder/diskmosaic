import importlib.util
import os
import tempfile
import unittest

_spec = importlib.util.spec_from_file_location(
    "maintenance", os.path.join(os.path.dirname(__file__), "..", "packaging", "maintenance.py"))
maintenance = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(maintenance)

SAMPLE = """# Exact versions used for tests and builds.
PySide6==6.12.0
PySide6-Essentials==6.12.0
pyinstaller-hooks-contrib==2026.10   # calendar versioned
pillow==13.0.0
"""


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False)
        self.tmp.write(SAMPLE)
        self.tmp.close()
        self.saved = maintenance.CONSTRAINTS
        maintenance.CONSTRAINTS = self.tmp.name

    def tearDown(self):
        maintenance.CONSTRAINTS = self.saved
        os.unlink(self.tmp.name)

    def test_reads_pins_with_normalised_names(self):
        self.assertEqual(maintenance.read_pins(), {
            "pyside6": "6.12.0", "pyside6-essentials": "6.12.0",
            "pyinstaller-hooks-contrib": "2026.10", "pillow": "13.0.0"})

    def test_rewrites_only_changed_pins_and_keeps_comments(self):
        changed = maintenance.write_pins({"pyside6": "6.12.1", "pyside6-essentials": "6.12.1",
                                          "pyinstaller-hooks-contrib": "2026.11",
                                          "pillow": "13.0.0"})
        self.assertEqual([c[0] for c in changed],
                         ["PySide6", "PySide6-Essentials", "pyinstaller-hooks-contrib"])
        text = open(self.tmp.name).read()
        self.assertIn("# Exact versions used for tests and builds.\n", text)
        self.assertIn("PySide6==6.12.1\n", text)
        self.assertIn("pyinstaller-hooks-contrib==2026.11   # calendar versioned\n", text)
        self.assertIn("pillow==13.0.0\n", text)

    def test_pyside_family_follows_pyside6_major(self):
        pins = {"pyside6": "6.12.0", "pyside6-pdf": "6.12.0.140"}
        self.assertEqual(maintenance.major_of("pyside6-pdf", "6.12.0.140", pins), 6)
        self.assertEqual(maintenance.major_of("pillow", "13.0.0", pins), 13)


if __name__ == "__main__":
    unittest.main()
