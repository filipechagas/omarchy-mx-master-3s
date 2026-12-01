#!/usr/bin/env bash
# CI-portable checks that run without Omarchy or Qt:
# marketplace manifest contract, required files, changelog check, Python tests,
# and Node Model.js tests.
# Usage: tests/ci.sh [expected-version]
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$root"
python=${PYTHON:-python3}

echo "== manifest & package contract"
"$python" - "${1:-}" <<'PY'
import json, os, re, sys

expected = sys.argv[1]
manifest = json.load(open("manifest.json", encoding="utf-8"))
required = ["schemaVersion", "id", "name", "version", "author", "description", "kinds", "entryPoints"]
errors = ["missing field: " + key for key in required if key not in manifest]

if manifest.get("schemaVersion") != 1:
    errors.append("schemaVersion must be 1")

plugin_id = manifest.get("id", "")
if not plugin_id or plugin_id.startswith("omarchy."):
    errors.append(f"invalid or reserved plugin id: {plugin_id!r}")

version = str(manifest.get("version", ""))
if not re.fullmatch(r"\d+\.\d+\.\d+", version):
    errors.append(f"version must be MAJOR.MINOR.PATCH: {version!r}")
if expected and version != expected:
    errors.append(f"manifest version {version} does not match expected {expected}")

for kind, path in manifest.get("entryPoints", {}).items():
    if not os.path.isfile(path):
        errors.append(f"entry point for {kind} missing: {path}")

for path in ("README.md", "LICENSE", "preview.png", "CHANGELOG.md", "AGENTS.md"):
    if not os.path.isfile(path):
        errors.append(f"missing required file: {path}")

readme = open("README.md", encoding="utf-8").read()
for section in ("## Install", "## Update", "## Remove"):
    if section not in readme:
        errors.append(f"README.md missing section: {section}")
if "preview.png" not in readme:
    errors.append("README.md should reference preview.png")

changelog = open("CHANGELOG.md", encoding="utf-8").read()
if version and f"\n## {version}\n" not in changelog:
    errors.append(f"CHANGELOG.md has no '## {version}' section")

for dirpath, dirnames, filenames in os.walk("."):
    if ".git" in dirnames:
        dirnames.remove(".git")
    for name in list(dirnames) + list(filenames):
        full = os.path.join(dirpath, name)
        if os.path.islink(full):
            errors.append(f"symlink not allowed in plugin repo: {full}")

if errors:
    print("\n".join(errors), file=sys.stderr)
    sys.exit(1)

print(f"ok: {plugin_id} {version}")
PY

echo "== python unit tests"
"$python" -B -m unittest discover -s tests/python -v

echo "== Model.js unit tests"
node --test tests/qml/test_model.mjs
