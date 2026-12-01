#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RULE_SRC="$SCRIPT_DIR/60-omarchy-mxmaster.rules"
RULE_DST="/etc/udev/rules.d/60-omarchy-mxmaster.rules"

if [[ ! -f "$RULE_SRC" ]]; then
  echo "Missing udev rule template: $RULE_SRC" >&2
  exit 1
fi

install -m 0644 "$RULE_SRC" "$RULE_DST"
udevadm control --reload-rules
udevadm trigger --subsystem-match=hidraw
echo "Installed $RULE_DST and triggered hidraw udev rules."
