"""Version numbers, build numbers and release bumps for DiskMosaic.

How it works:
- Changes go on branches named fix/..., feature/... or major/... and reach
  main through pull requests.
- Every build gets a build number: the UTC time it was built, YYYYMMDD.HHMMSS.
- Between releases a build's version is the last release plus that build
  number and the commit, e.g. 0.1.2+20261206.041530.abc1234.
- A release (the Release button, or packaging/release.sh) looks at the pull
  requests merged into main since the last release and bumps by the biggest
  change: fix -> 0.0.1, feature -> 0.1.0, major -> 1.0.0. The release's
  version comes from its tag (vX.Y.Z); nothing is committed to main.

Commands (run from the repository root):
  python packaging/versioning.py stamp [--release X.Y.Z]
      Writes diskmosaic/_build.py for the app and prints shell variables.
  python packaging/versioning.py next-release [--bump fix|feature|major]
      Prints the next release version (needs `gh` and full git history).
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import re
import shlex
import subprocess
import sys
from typing import Iterable, List, Optional, Tuple

KINDS = ("fix", "feature", "major")          # smallest to biggest
BRANCH_RE = re.compile(r"^(fix|feature|major)/[A-Za-z0-9._-]+$")
TAG_RE = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

Version = Tuple[int, int, int]


# ------------------------------------------------------------ pure helpers
def parse_tag(tag: str) -> Optional[Version]:
    m = TAG_RE.match(tag.strip())
    return tuple(int(x) for x in m.groups()) if m else None  # type: ignore[return-value]


def fmt(v: Version) -> str:
    return "%d.%d.%d" % v


def latest_release(tags: Iterable[str]) -> Optional[Version]:
    versions = [v for v in (parse_tag(t) for t in tags) if v]
    return max(versions) if versions else None


def branch_kind(branch: str) -> Optional[str]:
    """'fix', 'feature' or 'major' for a correctly named branch, else None."""
    m = BRANCH_RE.match(branch)
    return m.group(1) if m else None


def biggest_kind(kinds: Iterable[str]) -> Optional[str]:
    present = [k for k in kinds if k in KINDS]
    return max(present, key=KINDS.index) if present else None


def bump(v: Version, kind: str) -> Version:
    major, minor, patch = v
    if kind == "major":
        return (major + 1, 0, 0)
    if kind == "feature":
        return (major, minor + 1, 0)
    if kind == "fix":
        return (major, minor, patch + 1)
    raise ValueError(f"unknown change type {kind!r}")


def build_number(now: Optional[_dt.datetime] = None) -> str:
    """The build time in UTC, YYYYMMDD.HHMMSS."""
    now = now or _dt.datetime.now(_dt.timezone.utc)
    return now.astimezone(_dt.timezone.utc).strftime("%Y%m%d.%H%M%S")


def dev_version(last: Optional[Version], build: str, commit: str) -> str:
    """Version of a build between releases (valid for Python packaging)."""
    base = fmt(last) if last else "0.0.0"
    return f"{base}+{build}.{commit or 'local'}"


# ------------------------------------------------------------ git / GitHub
def _git(*args: str) -> str:
    try:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True,
                              check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def current_branch() -> str:
    # GitHub Actions: the PR's branch, else the pushed branch or tag.
    for var in ("GITHUB_HEAD_REF", "GITHUB_REF_NAME"):
        if os.environ.get(var):
            return os.environ[var]
    return _git("rev-parse", "--abbrev-ref", "HEAD") or "unknown"


def stamp(release: Optional[str] = None, now: Optional[_dt.datetime] = None) -> dict:
    # CI picks one build number per run (DISKMOSAIC_BUILD) so all platforms share it.
    build = os.environ.get("DISKMOSAIC_BUILD") or build_number(now)
    if not re.match(r"^\d{8}\.\d{6}$", build):
        raise SystemExit(f"build number must be YYYYMMDD.HHMMSS, not {build!r}")
    commit = _git("rev-parse", "--short=7", "HEAD")
    if release:
        if not parse_tag("v" + release):
            raise SystemExit(f"not a version: {release}")
        version, base, file_version = release, release, release
    else:
        last = latest_release(_git("tag", "--list", "v*").split())
        base = fmt(last) if last else "0.0.0"
        version = dev_version(last, build, commit)
        file_version = f"{base}-build{build}"
    info = {
        "VERSION": version,            # shown in the app and --version
        "BASE_VERSION": base,          # X.Y.Z (macOS CFBundleShortVersionString)
        "FILE_VERSION": file_version,  # used in download file names
        "BUILD": build,                # YYYYMMDD.HHMMSS
        "BUNDLE_BUILD": build.replace(".", ""),  # macOS CFBundleVersion (one integer)
        "COMMIT": commit,
        "BRANCH": current_branch(),
        "RELEASE": bool(release),
    }
    with open(os.path.join(ROOT, "diskmosaic", "_build.py"), "w") as f:
        f.write("# Written by packaging/versioning.py at build time. Not in git.\n")
        for k, v in info.items():
            f.write(f"{k} = {v!r}\n")
    return info


def merged_prs_since(last: Optional[Version]) -> List[dict]:
    """Pull requests merged into main since the last release, oldest first."""
    out = subprocess.run(
        ["gh", "pr", "list", "--base", "main", "--state", "merged", "--limit", "1000",
         "--json", "number,title,body,headRefName,mergedAt,url,author,mergeCommit"],
        cwd=ROOT, capture_output=True, text=True, check=True).stdout
    tag = "v" + fmt(last) if last else ""
    result = []
    for pr in json.loads(out or "[]"):
        if tag and _released(pr, tag):
            continue
        result.append(pr)
    return sorted(result, key=lambda pr: pr["number"])


def _released(pr: dict, tag: str) -> bool:
    """True if the pull request's merge commit is already in the release `tag`."""
    oid = (pr.get("mergeCommit") or {}).get("oid")
    if oid:
        r = subprocess.run(["git", "merge-base", "--is-ancestor", oid, tag], cwd=ROOT,
                           capture_output=True)
        if r.returncode in (0, 1):            # 0: in the release, 1: not in it
            return r.returncode == 0
    # Commit not available locally: fall back to comparing times.
    since = _git("log", "-1", "--format=%cI", tag)
    merged = _dt.datetime.fromisoformat(pr["mergedAt"].replace("Z", "+00:00"))
    return bool(since) and merged <= _dt.datetime.fromisoformat(since)


def merged_branches_since(last: Optional[Version]) -> List[Tuple[int, str]]:
    """(PR number, branch) for pull requests merged into main since the last release."""
    return [(pr["number"], pr["headRefName"]) for pr in merged_prs_since(last)]


def release_section(body: str) -> str:
    """The "## Release notes" section of a pull request description, if it has one."""
    m = re.search(r"^## Release notes[ \t]*\n(.*?)(?=^## |\Z)", body or "", re.S | re.M)
    return m.group(1).strip() if m else ""


KIND_TITLES = {"major": "Major changes", "feature": "New features and changes", "fix": "Fixes"}


def release_notes(version: str, build: str, prs: List[dict], previous: Optional[Version],
                  repo: str = "christopher-maunder/diskmosaic") -> str:
    """Markdown release notes from the pull requests going into a release."""
    out = [f"DiskMosaic {version} · build {build}", ""]
    for kind in ("major", "feature", "fix"):
        items = [pr for pr in prs if branch_kind(pr["headRefName"]) == kind]
        if items:
            out += [f"## {KIND_TITLES[kind]}", ""]
            out += [f"- {pr['title']} ([#{pr['number']}]({pr['url']}))" for pr in items]
            out.append("")
    other = [pr for pr in prs if not branch_kind(pr["headRefName"])]
    if other:
        out += ["## Other changes", ""] + [f"- {pr['title']} ([#{pr['number']}]({pr['url']}))" for pr in other] + [""]
    for pr in prs:
        section = release_section(pr.get("body", ""))
        if section:
            out += [f"## {pr['title']} ([#{pr['number']}]({pr['url']}))", "", section, ""]
    if previous:
        out.append(f"**Full changelog**: https://github.com/{repo}/compare/v{fmt(previous)}...v{version}")
    return "\n".join(out).rstrip() + "\n"


def next_release(forced: Optional[str] = None) -> Tuple[str, str]:
    """(next version, explanation)."""
    last = latest_release(_git("tag", "--list", "v*").split()) or (0, 0, 0)
    if forced:
        return fmt(bump(last, forced)), f"{forced} bump chosen by hand"
    prs = merged_branches_since(last)
    kinds = [branch_kind(b) for _, b in prs]
    kind = biggest_kind(k for k in kinds if k)
    if not kind:
        raise SystemExit(f"Nothing to release: no fix/, feature/ or major/ pull requests "
                         f"merged since v{fmt(last)}.")
    listed = ", ".join(f"#{n} {b}" for n, b in prs)
    return fmt(bump(last, kind)), f"{kind} bump from v{fmt(last)}: {listed}"


# ------------------------------------------------------------ command line
def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("stamp")
    s.add_argument("--release", default=os.environ.get("DISKMOSAIC_RELEASE_VERSION") or None)
    n = sub.add_parser("next-release")
    n.add_argument("--bump", choices=KINDS)
    sub.add_parser("build-number")
    rn = sub.add_parser("release-notes")
    rn.add_argument("--version", required=True)
    rn.add_argument("--build", required=True)
    c = sub.add_parser("check-branch")
    c.add_argument("branch")
    args = ap.parse_args(argv)

    if args.cmd == "stamp":
        for k, v in stamp(args.release).items():
            print(f"{k}={shlex.quote(str(v))}")
    elif args.cmd == "next-release":
        version, why = next_release(args.bump)
        print(why, file=sys.stderr)
        print(version)
    elif args.cmd == "release-notes":
        last = latest_release(t for t in _git("tag", "--list", "v*").split() if t != "v" + args.version)
        print(release_notes(args.version, args.build, merged_prs_since(last), last), end="")
    elif args.cmd == "build-number":
        print(build_number())
    elif args.cmd == "check-branch":
        if not branch_kind(args.branch):
            print(f"Branch {args.branch!r} must be named fix/..., feature/... or major/... "
                  "(bug fix, new feature, major overhaul).", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
