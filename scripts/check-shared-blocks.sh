#!/usr/bin/env bash
# Check that shared guardrail blocks are identical in every skill that carries them.
#
# A shared block is wrapped in markers on their own lines:
#
#   <!-- shared:<id> -->
#   ...canonical text...
#   <!-- /shared:<id> -->
#
# For every <id> found under skills/, this script extracts each copy and diffs it
# against the first copy. It exits 1 with a unified diff when any copy differs,
# or when a marker is unbalanced (unclosed, mismatched, or nested). Exit 0 means
# every copy of every block matches.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

status=0

# Every markdown file under skills/ that opens a shared block.
files=()
while IFS= read -r f; do
  files+=("$f")
done < <(grep -rlE --include='*.md' '^[[:space:]]*<!-- shared:[a-z0-9-]+ -->[[:space:]]*$' skills | sort)

if [ "${#files[@]}" -eq 0 ]; then
  echo "check-shared-blocks: no shared blocks found under skills/"
  exit 0
fi

# Extract each block into $tmp/<id>/<n>.txt and record its origin in
# $tmp/<id>/index (one "<n>.txt<TAB>file:line" row per copy).
for f in "${files[@]}"; do
  if ! awk -v file="$f" -v out="$tmp" '
    function trim(s) { sub(/^[[:space:]]+/, "", s); sub(/[[:space:]]+$/, "", s); return s }
    {
      line = trim($0)
      if (line ~ /^<!-- shared:[a-z0-9-]+ -->$/) {
        if (id != "") {
          printf "%s:%d: shared:%s opened inside unclosed shared:%s\n", file, NR, line, id > "/dev/stderr"
          bad = 1; exit
        }
        id = line; sub(/^<!-- shared:/, "", id); sub(/ -->$/, "", id)
        system("mkdir -p \"" out "/" id "\"")
        idx = out "/" id "/index"
        n = 0
        while ((getline row < idx) > 0) n++
        close(idx)
        n++
        body = out "/" id "/" n ".txt"
        printf "" > body
        printf "%d.txt\t%s:%d\n", n, file, NR >> idx
        close(idx)
        next
      }
      if (line ~ /^<!-- \/shared:[a-z0-9-]+ -->$/) {
        cid = line; sub(/^<!-- \/shared:/, "", cid); sub(/ -->$/, "", cid)
        if (id == "") {
          printf "%s:%d: closing /shared:%s has no opening marker\n", file, NR, cid > "/dev/stderr"
          bad = 1; exit
        }
        if (cid != id) {
          printf "%s:%d: closing /shared:%s does not match open shared:%s\n", file, NR, cid, id > "/dev/stderr"
          bad = 1; exit
        }
        close(body)
        id = ""
        next
      }
      if (id != "") print $0 >> body
    }
    END {
      if (!bad && id != "") {
        printf "%s: shared:%s is never closed\n", file, id > "/dev/stderr"
        bad = 1
      }
      exit bad
    }
  ' "$f"; then
    status=1
  fi
done

for dir in "$tmp"/*/; do
  [ -d "$dir" ] || continue
  id="$(basename "$dir")"
  first_body=""
  first_where=""
  copies=0
  mismatches=0
  while IFS="$(printf '\t')" read -r body where; do
    copies=$((copies + 1))
    if [ -z "$first_body" ]; then
      first_body="$dir$body"
      first_where="$where"
      continue
    fi
    if ! diff -u --label "$first_where" --label "$where" "$first_body" "$dir$body"; then
      mismatches=$((mismatches + 1))
    fi
  done < "$dir/index"

  if [ "$mismatches" -gt 0 ]; then
    echo "FAIL shared:$id — $mismatches of $copies copies differ from $first_where" >&2
    status=1
  else
    echo "ok   shared:$id — $copies copies match"
  fi
done

exit "$status"
