#!/usr/bin/env bash
# Warn when a skill's quoted trigger phrase ranks another skill's description first.
# Warning only: it exits 0 unless the script itself breaks. See scripts/trigger_overlap.py.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
exec python3 "$root/scripts/trigger_overlap.py" "$@"
