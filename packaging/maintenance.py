"""Weekly maintenance checks for DiskMosaic: outdated packages and known CVEs.

    python packaging/maintenance.py check [--json REPORT.json]
    python packaging/maintenance.py apply

check   Looks at everything the builds install, without changing anything:
        - the pinned build tools in packaging/constraints.txt, and whether a
          newer version exists within the same major version (safe to take
          automatically) or only in a new major version (needs a person);
        - known vulnerabilities (CVE/GHSA/PYSEC) in every package the build
          installs, from the OSV database (the same data pip-audit uses), and
          whether the update fixes them;
        - GitHub Actions used by the workflows that have a newer major version;
        - deprecation warnings GitHub reported on the latest build of main.
apply   Rewrites packaging/constraints.txt to the newest versions within each
        package's current major version (what `check` lists as updates).
notes   Writes the commit message and pull request text for an update from a
        `check --json` report: every package updated (with changelog links),
        every vulnerability fixed (OSV and CVE ids), the upstream bug fixes
        summarised from the changelogs, and how it was tested. The pull request
        text has a "## Release notes" section that the release copies into the
        published GitHub release notes.

`check --json` also saves the upstream changelog text for every version an
update skips over (in a "changelogs" folder next to the report), so the bug
fixes can be summarised from the real changelogs.

Run it with a Python whose pip is 23 or newer, e.g. the project's .venv.
Uses only the standard library, pip, and the `gh` command for GitHub data.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request

try:
    from packaging.version import Version
except ImportError:                                  # pip always vendors it
    from pip._vendor.packaging.version import Version

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
CONSTRAINTS = os.path.join(ROOT, "packaging", "constraints.txt")
WORKFLOWS = os.path.join(ROOT, ".github", "workflows")
REPO = "christopher-maunder/diskmosaic"
# What the builds install (see packaging/build.sh).
BUILD_INSTALL = ["-r", os.path.join(ROOT, "requirements.txt"),
                 "pyinstaller", "pillow", "pyinstaller-hooks-contrib"]
# Version schemes where the first number isn't a compatibility promise.
CALENDAR_VERSIONED = {"pyinstaller-hooks-contrib"}
# Packages released in lockstep with PySide6; their major follows PySide6's.
PYSIDE_FAMILY = {"pyside6", "pyside6-essentials", "pyside6-addons", "shiboken6",
                 "pyside6-pdf", "pyside6-webengine"}
# Where each package publishes its changelog: (display name, raw text URL, page
# for people, whether to cut out just that version's section).
CHANGELOGS = {
    "pyside6": ("PySide6 (Qt for Python)",
                "https://code.qt.io/cgit/pyside/pyside-setup.git/plain/doc/changelogs/changes-{v}",
                "https://code.qt.io/cgit/pyside/pyside-setup.git/tree/doc/changelogs/changes-{v}", False),
    "pyinstaller": ("PyInstaller",
                    "https://raw.githubusercontent.com/pyinstaller/pyinstaller/v{v}/doc/CHANGES.rst",
                    "https://pyinstaller.org/en/v{v}/CHANGES.html", True),
    "pyinstaller-hooks-contrib": ("pyinstaller-hooks-contrib",
                                  "https://raw.githubusercontent.com/pyinstaller/pyinstaller-hooks-contrib/v{v}/CHANGELOG.rst",
                                  "https://github.com/pyinstaller/pyinstaller-hooks-contrib/blob/v{v}/CHANGELOG.rst", True),
    "pillow": ("Pillow",
               "https://raw.githubusercontent.com/python-pillow/Pillow/{v}/docs/releasenotes/{v}.rst",
               "https://pillow.readthedocs.io/en/stable/releasenotes/{v}.html", False),
}


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


# ------------------------------------------------------------ pins
def read_pins() -> dict:
    pins = {}
    for line in open(CONSTRAINTS):
        m = re.match(r"^\s*([A-Za-z0-9_.-]+)\s*==\s*([^\s#]+)", line)
        if m:
            pins[norm(m.group(1))] = m.group(2)
    return pins


def write_pins(new: dict) -> list:
    """Rewrite pinned versions in place, keeping comments and order."""
    changed, out = [], []
    for line in open(CONSTRAINTS):
        m = re.match(r"^(\s*)([A-Za-z0-9_.-]+)(\s*==\s*)([^\s#]+)(.*)$", line.rstrip("\n"))
        if m and norm(m.group(2)) in new and new[norm(m.group(2))] != m.group(4):
            changed.append((m.group(2), m.group(4), new[norm(m.group(2))]))
            line = f"{m.group(1)}{m.group(2)}{m.group(3)}{new[norm(m.group(2))]}{m.group(5)}\n"
        out.append(line)
    with open(CONSTRAINTS, "w") as f:
        f.writelines(out)
    return changed


# ------------------------------------------------------------ resolving
def resolve(requirements: list, constraints: str | None = None) -> dict:
    """What pip would install for these requirements: {name: version}. Installs nothing."""
    with tempfile.TemporaryDirectory() as tmp:
        report = os.path.join(tmp, "report.json")
        cmd = [sys.executable, "-m", "pip", "install", "--dry-run", "--ignore-installed",
               "--quiet", "--disable-pip-version-check", "--report", report, *requirements]
        if constraints:
            cmd += ["-c", constraints]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0:
            raise SystemExit("pip couldn't resolve the build tools:\n" + r.stderr[-2000:])
        data = json.load(open(report))
    return {norm(i["metadata"]["name"]): i["metadata"]["version"] for i in data["install"]}


def major_of(name: str, version: str, pins: dict) -> int:
    if name in PYSIDE_FAMILY:
        return Version(pins.get("pyside6", version)).major
    return Version(version).major


def pypi_latest(name: str) -> str | None:
    try:
        with urllib.request.urlopen(f"https://pypi.org/pypi/{name}/json", timeout=30) as r:
            return json.load(r)["info"]["version"]
    except Exception:
        return None


def pypi_versions_between(name: str, old: str, new: str) -> list:
    """Released (non-pre, non-yanked) versions in (old, new], oldest first."""
    try:
        with urllib.request.urlopen(f"https://pypi.org/pypi/{name}/json", timeout=30) as r:
            releases = json.load(r)["releases"]
    except Exception:
        return [new]
    out = []
    for v, files in releases.items():
        try:
            pv = Version(v)
        except Exception:
            continue
        if pv.is_prerelease or not files or all(f.get("yanked") for f in files):
            continue
        if Version(old) < pv <= Version(new):
            out.append(v)
    return sorted(out, key=Version) or [new]


def _section(text: str, version: str) -> str:
    """The part of a changelog for one version (headings like '6.22.3 (2026-11-02)')."""
    lines = text.splitlines()
    start = next((i for i, l in enumerate(lines) if re.match(rf"^{re.escape(version)}\b", l.strip())), None)
    if start is None:
        return ""
    end = next((j for j in range(start + 1, len(lines))
                if re.match(r"^v?\d+(\.\d+)+\s*(\(|$)", lines[j].strip())
                and j + 1 < len(lines) and set(lines[j + 1].strip()) <= set("-=~^")), len(lines))
    return "\n".join(lines[start:end]).strip()


def fetch_changelogs(updates: list, folder: str) -> list:
    """Save the changelog text for every version each update skips over."""
    os.makedirs(folder, exist_ok=True)
    found, seen = [], set()
    for u in updates:
        key = "pyside6" if u["package"] in PYSIDE_FAMILY else u["package"]
        if key in seen or key not in CHANGELOGS:
            continue
        seen.add(key)
        title, raw, page, cut = CHANGELOGS[key]
        old, new = (u["from"], u["to"])
        if key == "pyside6":                      # family pins like 6.12.1.140 -> 6.12.1
            old, new = ".".join(old.split(".")[:3]), ".".join(new.split(".")[:3])
        for v in pypi_versions_between(key, old, new):
            entry = {"package": key, "title": title, "version": v, "url": page.format(v=v), "file": None}
            try:
                with urllib.request.urlopen(raw.format(v=v), timeout=30) as r:
                    text = r.read().decode("utf-8", "replace")
                text = _section(text, v) if cut else text
                if text:
                    path = os.path.join(folder, f"{key}-{v}.txt")
                    with open(path, "w") as f:
                        f.write(text)
                    entry["file"] = path
            except Exception:
                pass
            found.append(entry)
    return found


# ------------------------------------------------------------ vulnerabilities
def osv_vulns(packages: dict) -> list:
    """Known vulnerabilities for exact {name: version} pairs, from OSV."""
    items = sorted(packages.items())
    query = {"queries": [{"package": {"name": n, "ecosystem": "PyPI"}, "version": v}
                         for n, v in items]}
    req = urllib.request.Request("https://api.osv.dev/v1/querybatch",
                                 data=json.dumps(query).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        results = json.load(r)["results"]
    found = []
    for (name, version), res in zip(items, results):
        for v in res.get("vulns", []):
            with urllib.request.urlopen(f"https://api.osv.dev/v1/vulns/{v['id']}", timeout=30) as r:
                d = json.load(r)
            fixed = sorted({ev["fixed"] for a in d.get("affected", [])
                            if norm(a.get("package", {}).get("name", "")) == name
                            for rg in a.get("ranges", []) if rg.get("type") == "ECOSYSTEM"
                            for ev in rg.get("events", []) if "fixed" in ev}, key=Version)
            found.append({"package": name, "version": version, "id": d["id"],
                          "aliases": d.get("aliases", []),
                          "summary": d.get("summary") or d.get("details", "")[:160],
                          "fixed_in": fixed})
    return found


# ------------------------------------------------------------ GitHub
def gh(*args: str) -> str:
    r = subprocess.run(["gh", *args], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else ""


def action_updates() -> list:
    used = {}
    for wf in sorted(os.listdir(WORKFLOWS)):
        for m in re.finditer(r"uses:\s*([\w.-]+/[\w.-]+)@v(\d+)\b", open(os.path.join(WORKFLOWS, wf)).read()):
            used[m.group(1)] = int(m.group(2))
    out = []
    for action, major in sorted(used.items()):
        tag = gh("api", f"repos/{action}/releases/latest", "--jq", ".tag_name").strip()
        m = re.match(r"v(\d+)", tag)
        if m and int(m.group(1)) > major:
            out.append({"action": action, "used": f"v{major}", "latest": tag})
    return out


def ci_warnings() -> list:
    """Deprecation warnings on the latest finished build of main."""
    sha = gh("run", "list", "--repo", REPO, "--branch", "main", "--event", "push",
             "--status", "completed", "--limit", "1", "--json", "headSha",
             "--jq", ".[0].headSha").strip()
    if not sha:
        return []
    ids = gh("api", f"repos/{REPO}/commits/{sha}/check-runs", "--jq", ".check_runs[].id").split()
    msgs = set()
    for cid in ids:
        for line in gh("api", f"repos/{REPO}/check-runs/{cid}/annotations",
                       "--jq", '.[] | select(.annotation_level=="warning") | .message').splitlines():
            if re.search(r"deprecat|will be removed|end of life|retire", line, re.I):
                msgs.add(line.strip())
    return sorted(msgs)


# ------------------------------------------------------------ check / apply
def targets(pins: dict, full: bool = False) -> dict:
    """Newest versions of the pinned tools within each one's current major version
    (with full=True, everything the build would then install)."""
    caps = []
    for name, version in pins.items():
        if name in CALENDAR_VERSIONED or (name in PYSIDE_FAMILY and name != "pyside6"):
            continue
        caps.append(f"{name}<{major_of(name, version, pins) + 1}")
    resolved = resolve(BUILD_INSTALL + caps)
    return resolved if full else {n: resolved[n] for n in pins if n in resolved}


def check(changelog_dir: str | None = None) -> dict:
    pins = read_pins()
    current = resolve(BUILD_INSTALL, CONSTRAINTS)
    target_all = targets(pins, full=True)
    target = {n: target_all[n] for n in pins if n in target_all}
    updates = [{"package": n, "from": pins[n], "to": target[n]}
               for n in pins if n in target and Version(target[n]) > Version(pins[n])]
    majors = []
    for n in pins:
        latest = pypi_latest(n)
        if latest and n not in CALENDAR_VERSIONED and \
                Version(latest).major > major_of(n, pins[n], pins):
            majors.append({"package": n, "current": pins[n], "latest": latest})
    vulns = osv_vulns(current)
    # Fixed by the update only if OSV no longer lists it for the updated versions.
    still = {(v["package"], v["id"]) for v in osv_vulns(target_all)} if vulns else set()
    for v in vulns:
        v["fixed_by_update"] = (v["package"], v["id"]) not in still
    remaining = [v for v in vulns if not v["fixed_by_update"]]
    report = {
        "pins": pins, "updates": updates, "majors_available": majors,
        "vulnerabilities": vulns, "actions": action_updates(), "ci_warnings": ci_warnings(),
    }
    report["changelogs"] = fetch_changelogs(updates, changelog_dir) if (updates and changelog_dir) else []
    report["has_updates"] = bool(updates)
    report["needs_review"] = bool(remaining or majors or report["actions"] or report["ci_warnings"])
    return report


def print_summary(r: dict) -> None:
    print("Updates within the current major version (applied automatically):")
    for u in r["updates"] or [None]:
        print(f"  {u['package']} {u['from']} -> {u['to']}" if u else "  none")
    print("Known vulnerabilities in what the build installs:")
    for v in r["vulnerabilities"] or [None]:
        if not v:
            print("  none")
            continue
        ids = ", ".join([v["id"]] + [a for a in v["aliases"] if a.startswith("CVE-")])
        state = "fixed by the update" if v["fixed_by_update"] else \
            f"NOT fixed by the update (fixed in {', '.join(v['fixed_in']) or 'no release yet'})"
        print(f"  {v['package']} {v['version']}: {ids}: {v['summary']} [{state}]")
    print("Needs a person:")
    lines = [f"  new major version: {m['package']} {m['current']} -> {m['latest']}" for m in r["majors_available"]]
    lines += [f"  GitHub Action {a['action']} {a['used']} -> {a['latest']}" for a in r["actions"]]
    lines += [f"  CI warning: {w}" for w in r["ci_warnings"]]
    lines += [f"  unfixed vulnerability: {v['package']} {v['id']}" for v in r["vulnerabilities"] if not v["fixed_by_update"]]
    print("\n".join(lines) if lines else "  nothing")


def _vuln_line(v: dict, markdown: bool) -> str:
    cves = [a for a in v["aliases"] if a.startswith("CVE-")]
    ids = v["id"] + (f" ({', '.join(cves)})" if cves else "")
    if markdown:
        ids = f"[{v['id']}](https://osv.dev/vulnerability/{v['id']})" + (f" ({', '.join(cves)})" if cves else "")
    return f"{ids} in {v['package']} {v['version']}: {v['summary']}"


def notes(report: dict, date: str, upstream: str = "", testing: str = "") -> tuple:
    """(commit message, pull request body) for a maintenance update."""
    ups = report["updates"]
    fixed = [v for v in report["vulnerabilities"] if v["fixed_by_update"]]
    still = [v for v in report["vulnerabilities"] if not v["fixed_by_update"]]
    links = {}
    for c in report.get("changelogs", []):
        links.setdefault(c["package"], []).append((c["version"], c["url"]))

    def changelog_md(pkg):
        key = "pyside6" if pkg in PYSIDE_FAMILY else pkg
        return ", ".join(f"[{v}]({u})" for v, u in links.get(key, [])) or "—"

    subject = f"Weekly maintenance {date}: update build tools"
    # ---- commit message (plain text, wrapped by hand where long)
    c = [subject, "", "Updated within their current major versions:"]
    c += [f"- {u['package']} {u['from']} -> {u['to']}" for u in ups]
    c += ["", "Security fixes:"]
    c += [f"- {_vuln_line(v, False)}" for v in fixed] or ["- None needed: no known vulnerabilities (OSV) in the previous versions."]
    if still:
        c += ["", "Still open (need a major upgrade or have no fix yet):"]
        c += [f"- {_vuln_line(v, False)}" for v in still]
    c += ["", "Bug fixes from upstream:"]
    c += [upstream.strip()] if upstream.strip() else ["- See the changelogs linked in the pull request."]
    if testing.strip():
        c += ["", "Tested:", testing.strip()]
    c += ["", "Co-Authored-By: Claude <noreply@anthropic.com>"]
    commit = "\n".join(c).replace("**", "") + "\n"

    # ---- pull request body (markdown)
    b = [f"Automated weekly maintenance, {date}.", "", "## Release notes", "",
         "### Updated build tools", "",
         "| Package | From | To | Changelog |", "| --- | --- | --- | --- |"]
    b += [f"| {u['package']} | {u['from']} | {u['to']} | {changelog_md(u['package'])} |" for u in ups]
    b += ["", "### Security fixes", ""]
    b += [f"- {_vuln_line(v, True)}" for v in fixed] or \
         ["- None needed: no known vulnerabilities (checked against OSV) in the previous versions."]
    b += ["", "### Bug fixes from upstream", ""]
    b += [upstream.strip()] if upstream.strip() else ["- See the changelogs linked above."]
    b += ["", "## How this was tested", ""]
    b += [testing.strip()] if testing.strip() else ["- (not recorded)"]
    needs = [f"- New major version: {m['package']} {m['current']} -> {m['latest']}" for m in report["majors_available"]]
    needs += [f"- GitHub Action {a['action']} {a['used']} -> {a['latest']}" for a in report["actions"]]
    needs += [f"- CI warning: {w}" for w in report["ci_warnings"]]
    needs += [f"- Unfixed vulnerability: {_vuln_line(v, True)}" for v in still]
    b += ["", "## Needs a person", ""] + (needs or ["Nothing."])
    b += ["", "🤖 Generated with [Claude Code](https://claude.com/claude-code)"]
    return commit, "\n".join(b) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--json", help="also write the full report to this file")
    sub.add_parser("apply")
    n = sub.add_parser("notes")
    n.add_argument("--report", required=True, help="report from `check --json`")
    n.add_argument("--date", required=True, help="date for the title, YYYY-MM-DD")
    n.add_argument("--upstream", help="markdown bullets: bug fixes from the changelogs")
    n.add_argument("--testing", help="markdown bullets: how the update was tested")
    n.add_argument("--commit-out", required=True)
    n.add_argument("--pr-out", required=True)
    args = ap.parse_args(argv)
    if args.cmd == "check":
        folder = os.path.join(os.path.dirname(os.path.abspath(args.json)), "changelogs") if args.json else None
        report = check(folder)
        print_summary(report)
        for cl in report["changelogs"]:
            print(f"  changelog {cl['package']} {cl['version']}: {cl['file'] or 'not found'} ({cl['url']})")
        if args.json:
            with open(args.json, "w") as f:
                json.dump(report, f, indent=2)
    elif args.cmd == "notes":
        report = json.load(open(args.report))
        read = lambda p: open(p).read() if p else ""
        commit, body = notes(report, args.date, read(args.upstream), read(args.testing))
        open(args.commit_out, "w").write(commit)
        open(args.pr_out, "w").write(body)
        print(f"Wrote {args.commit_out} and {args.pr_out}")
    else:
        changed = write_pins(targets(read_pins()))
        for name, old, new in changed:
            print(f"{name} {old} -> {new}")
        if not changed:
            print("constraints.txt is already up to date")
    return 0


if __name__ == "__main__":
    sys.exit(main())
