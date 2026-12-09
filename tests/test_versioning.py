import datetime as dt
import importlib.util
import os
import unittest

_spec = importlib.util.spec_from_file_location(
    "versioning", os.path.join(os.path.dirname(__file__), "..", "packaging", "versioning.py"))
versioning = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(versioning)


class VersioningTests(unittest.TestCase):
    def test_bumps(self):
        v = (0, 1, 2)
        self.assertEqual(versioning.bump(v, "fix"), (0, 1, 3))
        self.assertEqual(versioning.bump(v, "feature"), (0, 2, 0))
        self.assertEqual(versioning.bump(v, "major"), (1, 0, 0))

    def test_branch_kinds(self):
        self.assertEqual(versioning.branch_kind("fix/scan-timeout"), "fix")
        self.assertEqual(versioning.branch_kind("feature/dark-mode"), "feature")
        self.assertEqual(versioning.branch_kind("major/new-ui"), "major")
        for bad in ("main", "fix", "fix/", "bugfix/x", "feature/has space", "Fix/x"):
            self.assertIsNone(versioning.branch_kind(bad), bad)

    def test_biggest_change_wins(self):
        self.assertEqual(versioning.biggest_kind(["fix", "feature", "fix"]), "feature")
        self.assertEqual(versioning.biggest_kind(["fix", "major", "feature"]), "major")
        self.assertIsNone(versioning.biggest_kind([]))

    def test_latest_release_ignores_other_tags(self):
        tags = ["v0.1.1", "v0.1.10", "v0.1.2", "nightly", "v1.0", "v0.2.0-rc1"]
        self.assertEqual(versioning.latest_release(tags), (0, 1, 10))
        self.assertIsNone(versioning.latest_release(["junk"]))

    def test_build_number_is_utc_timestamp(self):
        when = dt.datetime(2026, 12, 6, 4, 15, 30, tzinfo=dt.timezone.utc)
        self.assertEqual(versioning.build_number(when), "20261206.041530")
        later = when + dt.timedelta(seconds=1)
        self.assertGreater(versioning.build_number(later), versioning.build_number(when))

    def test_dev_version_is_valid_python_version(self):
        v = versioning.dev_version((0, 1, 2), "20261206.041530", "abc1234")
        self.assertEqual(v, "0.1.2+20261206.041530.abc1234")
        try:
            from packaging.version import Version   # the PyPA "packaging" library
        except ImportError:
            self.skipTest("packaging library not installed")
        self.assertGreater(Version(v), Version("0.1.2"))
        self.assertLess(Version(v), Version("0.1.3"))

    def test_release_section_is_taken_from_pull_request_text(self):
        body = ("Intro.\n\n## Release notes\n\n### Updated build tools\n\n| a | b |\n\n"
                "### Security fixes\n\n- none\n\n## How this was tested\n\n- tests\n")
        section = versioning.release_section(body)
        self.assertTrue(section.startswith("### Updated build tools"))
        self.assertIn("### Security fixes", section)
        self.assertNotIn("How this was tested", section)
        self.assertEqual(versioning.release_section("No notes here."), "")
        self.assertEqual(versioning.release_section(None), "")

    def test_release_notes_group_by_kind_and_include_sections(self):
        prs = [
            {"number": 3, "title": "Weekly maintenance", "headRefName": "fix/maintenance-2026-12-14",
             "url": "u3", "body": "## Release notes\n\n- PySide6 6.12.0 -> 6.12.1\n"},
            {"number": 2, "title": "Add dark mode", "headRefName": "feature/dark-mode", "url": "u2", "body": ""},
        ]
        notes = versioning.release_notes("0.3.0", "20261214.090700", prs, (0, 2, 1))
        self.assertTrue(notes.startswith("DiskMosaic 0.3.0 · build 20261214.090700"))
        self.assertLess(notes.index("## New features and changes"), notes.index("## Fixes"))
        self.assertIn("## Weekly maintenance ([#3](u3))\n\n- PySide6 6.12.0 -> 6.12.1", notes)
        self.assertIn("compare/v0.2.1...v0.3.0", notes)


if __name__ == "__main__":
    unittest.main()
