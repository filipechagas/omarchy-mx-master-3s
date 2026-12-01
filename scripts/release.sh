#!/usr/bin/env bash
# Cut a release: bump manifest.json, run every check, tag v<version> on main,
# and push atomically. The Release workflow creates the GitHub release from
# the matching CHANGELOG.md section and prints the marketplace update link.
# Usage: scripts/release.sh <MAJOR.MINOR.PATCH>
set -euo pipefail

version=${1:-}
[[ $version =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || {
  echo "usage: scripts/release.sh MAJOR.MINOR.PATCH" >&2
  exit 2
}
tag="v$version"
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$root"

fail() { echo "release: $*" >&2; exit 1; }

[[ $(git branch --show-current) == main ]] || fail "run from main"
[[ -z $(git status --porcelain) ]] || fail "working tree is not clean"

remote_main=$(git ls-remote origin refs/heads/main | cut -f1)
[[ -n $remote_main ]] || fail "origin/main not found; push main first"
[[ $(git rev-parse HEAD) == "$remote_main" ]] || fail "main is not in sync with origin/main"

git rev-parse --quiet --verify "refs/tags/$tag" >/dev/null && fail "tag $tag already exists locally"
[[ -z $(git ls-remote --tags origin "refs/tags/$tag") ]] || fail "tag $tag already exists on origin"
grep -qx "## $version" CHANGELOG.md || fail "add a '## $version' section to CHANGELOG.md first"

current=$(python3 -c 'import json; print(json.load(open("manifest.json"))["version"])')
if [[ $current != "$version" ]]; then
  python3 - "$version" <<'PY'
import json, sys
manifest = json.load(open("manifest.json", encoding="utf-8"))
manifest["version"] = sys.argv[1]
with open("manifest.json", "w", encoding="utf-8") as fh:
    json.dump(manifest, fh, indent=2)
    fh.write("\n")
PY
fi

tests/check.sh
PYTHON=python3 tests/ci.sh "$version"

if [[ -n $(git status --porcelain) ]]; then
  git commit --quiet -am "chore(release): $tag"
fi

git tag -a "$tag" -m "$tag"
git push --atomic origin main "refs/tags/$tag"

sha=$(git rev-parse HEAD)
id=$(python3 -c 'import json; print(json.load(open("manifest.json"))["id"])')
repo=$(python3 -c 'import json; print(json.load(open("manifest.json"))["repository"])')

cat <<EOF

Released $tag at $sha.
Check the Release workflow: gh run list --workflow release.yml

Update the Omarchy plugin marketplace listing (see AGENTS.md):
https://github.com/omacom/omarchy-plugin-marketplace/issues/new?template=verify-plugin.yml&plugin-id=$id&repository=$repo&target-commit=$sha
EOF
