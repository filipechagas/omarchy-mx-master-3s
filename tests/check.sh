#!/usr/bin/env bash
# Full local check suite: Omarchy manifest validator, Qt 6 QML syntax check,
# Python unit tests, and Model.js unit tests.
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
omarchy_path=${OMARCHY_PATH:-/usr/share/omarchy}
qt_bin=${QT_BIN:-/usr/lib/qt6/bin}
cd "$root"

echo "== omarchy plugin validate"
if [[ -x $omarchy_path/bin/omarchy-plugin-validate ]]; then
  "$omarchy_path/bin/omarchy-plugin-validate" .
  echo "valid"
else
  echo "SKIP (omarchy-plugin-validate not found)"
fi

echo "== Qt 6 QML syntax"
if [[ -x $qt_bin/qmlformat ]]; then
  "$qt_bin/qmlformat" Service.qml >/dev/null
  "$qt_bin/qmlformat" Panel.qml >/dev/null
  "$qt_bin/qmlformat" WindowMenu.qml >/dev/null
  echo "ok"
else
  echo "SKIP (Qt 6 qmlformat not found)"
fi

tests/ci.sh
echo "== all local checks passed"
