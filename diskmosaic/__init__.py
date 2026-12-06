"""DiskMosaic: see what's using your disk space, on macOS and Linux."""
from __future__ import annotations

# Builds get diskmosaic/_build.py from packaging/versioning.py: the release
# version from its tag, or the last release plus a timestamp build number.
try:
    from ._build import BRANCH, BUILD, COMMIT, RELEASE, VERSION as __version__
except ImportError:          # running from a source checkout
    import os as _os
    import subprocess as _sp

    def _from_git() -> str:
        here = _os.path.dirname(_os.path.abspath(__file__))
        try:
            tag = _sp.run(["git", "describe", "--tags", "--abbrev=0", "--match", "v[0-9]*"],
                          cwd=here, capture_output=True, text=True, check=True).stdout.strip()
            commit = _sp.run(["git", "rev-parse", "--short=7", "HEAD"], cwd=here,
                             capture_output=True, text=True, check=True).stdout.strip()
            return f"{tag.lstrip('v')}+source.{commit}"
        except (OSError, _sp.CalledProcessError):
            return "0.0.0+source"

    __version__ = _from_git()
    BUILD = COMMIT = BRANCH = ""
    RELEASE = False


def version_label() -> str:
    """Human-readable version, e.g. '0.1.3 (build 20261206.041530)'."""
    if not BUILD:
        return f"{__version__} (from source)"
    if RELEASE:
        return f"{__version__} (build {BUILD})"
    return f"{__version__} (development build {BUILD} from {BRANCH})"
