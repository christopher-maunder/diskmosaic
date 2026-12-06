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


if __name__ == "__main__":
    unittest.main()
