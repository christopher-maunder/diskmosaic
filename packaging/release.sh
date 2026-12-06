#!/usr/bin/env bash
# Makes a DiskMosaic release:
#   bash packaging/release.sh 0.1.1
# Sets __version__ in diskmosaic/__init__.py (the only place the version lives),
# runs the tests, commits "Release 0.1.1", tags v0.1.1 and pushes both. Pushing
# the tag makes GitHub Actions build the macOS and Linux apps and attach them to
# a GitHub release. Add --no-push to stop before pushing.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
PY="${PYTHON:-python3}"
die() { echo "release: $*" >&2; exit 1; }

NEW="${1:-}"
PUSH=1
[ "${2:-}" = "--no-push" ] && PUSH=0
[[ "$NEW" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "usage: packaging/release.sh X.Y.Z [--no-push]"

INIT=diskmosaic/__init__.py
CUR="$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' "$INIT")"
[ -n "$CUR" ] || die "couldn't read __version__ from $INIT"
"$PY" - "$CUR" "$NEW" <<'EOF' || die "$NEW must be higher than the current version $CUR"
import sys
cur, new = (tuple(int(p) for p in v.split(".")) for v in sys.argv[1:])
sys.exit(0 if new > cur else 1)
EOF

[ "$(git rev-parse --abbrev-ref HEAD)" = "main" ] || die "switch to main first"
git diff --quiet && git diff --cached --quiet || die "commit or stash your changes first"
git fetch -q origin main --tags
[ "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)" ] || die "main isn't the same as origin/main; pull or push first"
! git rev-parse -q --verify "refs/tags/v$NEW" >/dev/null || die "tag v$NEW already exists"

echo "Running tests..."
QT_QPA_PLATFORM=offscreen "$PY" -m unittest discover -s tests -q || die "tests failed; nothing changed"

sed -i.bak "s/^__version__ = \".*\"$/__version__ = \"$NEW\"/" "$INIT" && rm -f "$INIT.bak"
git add "$INIT"
git commit -q -m "Release $NEW"
git tag -a "v$NEW" -m "DiskMosaic $NEW"
echo "Committed and tagged v$NEW (was $CUR)."

if [ "$PUSH" = 1 ]; then
  git push -q --atomic origin main "v$NEW"
  echo "Pushed. GitHub Actions is building the release:"
  echo "  $(gh browse -n 2>/dev/null || git remote get-url origin)/actions"
else
  echo "Not pushed. When ready: git push --atomic origin main v$NEW"
fi
