#!/usr/bin/env bash
# Starts a DiskMosaic release on GitHub and follows it:
#   bash packaging/release.sh            # bump worked out from merged branches
#   bash packaging/release.sh feature    # or choose: fix | feature | major
# Same as Actions > Build > Run workflow on main with "release" ticked. GitHub
# works out the version from the pull requests merged into main since the last
# release (fix/ -> 0.0.1, feature/ -> 0.1.0, major/ -> 1.0.0), builds the apps,
# tags vX.Y.Z and publishes the release. Nothing is committed to main.
set -euo pipefail
cd "$(dirname "$0")/.."
BUMP="${1:-auto}"
case "$BUMP" in auto|fix|feature|major) ;; *) echo "usage: packaging/release.sh [fix|feature|major]" >&2; exit 1 ;; esac

git fetch -q origin main --tags
echo "Last release: $(git describe --tags --abbrev=0 --match 'v[0-9]*' origin/main 2>/dev/null || echo none)"
echo "Next version: $(python3 packaging/versioning.py next-release $([ "$BUMP" != auto ] && echo --bump "$BUMP"))"

gh workflow run build.yml --ref main -f release=true -f bump="$BUMP"
sleep 5
RUN="$(gh run list --workflow build.yml --branch main --event workflow_dispatch --limit 1 --json databaseId --jq '.[0].databaseId')"
echo "Release run: $(gh run view "$RUN" --json url --jq .url)"
gh run watch "$RUN" --exit-status
gh release view --json tagName,url --jq '"Published \(.tagName): \(.url)"'
