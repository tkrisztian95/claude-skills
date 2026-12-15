#!/usr/bin/env bash
# Check that every copy of a shared helper is identical to its canonical file.
#
# Canonical helpers live in scripts/lib/. A skill that uses one keeps a copy with
# the same file name in its own scripts/ folder, because a skill must work when it
# is linked on its own (scripts/link-skills.sh). This script finds every file
# under skills/*/*/scripts/ named like a file in scripts/lib/ and diffs it against
# the canonical copy. Exit 1 with a unified diff when a copy differs; exit 0 when
# every copy matches. Fix a failure by editing scripts/lib/<file> and copying it
# over the others.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"

status=0
copies=0
for canonical in scripts/lib/*; do
  [ -f "$canonical" ] || continue
  name="$(basename "$canonical")"
  while IFS= read -r copy; do
    copies=$((copies + 1))
    if ! diff -u "$canonical" "$copy"; then
      echo "check-shared-files: $copy differs from $canonical (copy the canonical file over it)" >&2
      status=1
    fi
  done < <(find skills -path '*/scripts/*' -name "$name" -type f | sort)
done

if [ "$status" -eq 0 ]; then
  echo "check-shared-files: $copies copies match scripts/lib/"
fi
exit "$status"
