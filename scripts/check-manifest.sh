#!/usr/bin/env bash
set -euo pipefail

# Consistency check for the plugin manifest, the READMEs, and every SKILL.md.
#
#   (a) every skill in a shipped bucket (engineering/, productivity/) is listed
#       in .claude-plugin/plugin.json, the top-level README.md, and its bucket
#       README.md;
#   (b) every path in plugin.json exists and holds a SKILL.md;
#   (c) no skill in an unshipped bucket (personal/, in-progress/) appears in
#       plugin.json or the top-level README.md;
#   (d) every SKILL.md has YAML frontmatter with `name` and `description`,
#       `name` matches the folder name (repo convention; Claude Code itself
#       only defaults `name` to the folder), the description fits the Agent
#       Skills spec's 1024-character limit, description + when_to_use fits
#       the 1536-character skill-listing cap, and the body after the
#       frontmatter stays under 500 lines (move detail to references/);
#   (e) every frontmatter key is one Claude Code documents;
#   (f) every skill, shipped or not, is named in docs/usage.md (as a whole
#       word or a `backticked` name), so the usage guide does not go stale.
#
# Reference for (d) and (e): https://code.claude.com/docs/en/skills and
# https://agentskills.io/specification
#
# Needs: bash, awk, jq, wc. Prints one line per violation; exits 1 on any.

REPO="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO"

SHIPPED_BUCKETS="engineering productivity"
UNSHIPPED_BUCKETS="personal in-progress"
MANIFEST=".claude-plugin/plugin.json"
README="README.md"
USAGE_DOC="docs/usage.md"
LISTING_CAP=1536
DESC_MAX=1024
BODY_LINES_MAX=500
# Skills whose body is still over BODY_LINES_MAX. Shrink the list, never grow it.
BODY_LINES_ALLOW="open-pr pr-findings"
ALLOWED_KEYS="name description when_to_use argument-hint arguments
disable-model-invocation user-invocable allowed-tools disallowed-tools model
effort context agent background hooks paths shell metadata license
compatibility"

# Count characters, not bytes: descriptions contain em dashes and arrows.
utf8_locale="$(locale -a 2>/dev/null | grep -i -m1 -E '^(C|en_US)\.utf-?8$' || true)"
if [ -n "$utf8_locale" ]; then
  export LC_ALL="$utf8_locale"
fi

if ! command -v jq >/dev/null 2>&1; then
  echo "error: jq is required" >&2
  exit 2
fi

errors=0
fail() {
  echo "FAIL: $*"
  errors=$((errors + 1))
}

contains_word() { # contains_word <word> <space-separated list>
  case " $(echo "$2" | tr '\n' ' ') " in
    *" $1 "*) return 0 ;;
    *) return 1 ;;
  esac
}

# Print the top-level keys of a SKILL.md frontmatter block, one per line.
# Exit 3 if the file does not start with a closed `---` block.
fm_keys() {
  awk '
    NR == 1 { if ($0 !~ /^---[[:space:]]*$/) exit 3; next }
    /^---[[:space:]]*$/ { closed = 1; exit }
    /^[A-Za-z_][A-Za-z0-9_-]*:/ { k = $0; sub(/:.*/, "", k); print k }
    END { if (!closed) exit 3 }
  ' "$1"
}

# Print the scalar value of one top-level frontmatter key, unfolded to one
# string: handles plain, "double"/'single'-quoted, and >- / | block scalars.
fm_value() {
  awk -v want="$2" -v q="'" '
    NR == 1 { next }
    /^---[[:space:]]*$/ { exit }
    /^[A-Za-z_][A-Za-z0-9_-]*:/ {
      if (found) exit
      k = $0; sub(/:.*/, "", k)
      if (k != want) next
      found = 1
      v = $0; sub(/^[^:]*:[[:space:]]*/, "", v)
      if (v ~ /^[>|][-+0-9]*[[:space:]]*$/) { mode = substr(v, 1, 1); out = "" }
      else { mode = "plain"; out = v }
      next
    }
    found {
      line = $0; sub(/^[[:space:]]+/, "", line); sub(/[[:space:]]+$/, "", line)
      if (mode == "|") { out = (n++ ? out "\n" : "") line }
      else if (line != "") { out = (out == "" ? line : out " " line) }
    }
    END {
      if (mode == "plain" && out ~ /^".*"$/) {
        out = substr(out, 2, length(out) - 2); gsub(/\\"/, "\"", out); gsub(/\\\\/, "\\", out)
      } else if (mode == "plain" && out ~ ("^" q ".*" q "$")) {
        out = substr(out, 2, length(out) - 2); gsub(q q, q, out)
      }
      printf "%s", out
    }
  ' "$1"
}

char_count() { printf '%s' "$1" | wc -m | tr -d '[:space:]'; }

# --- manifest ---------------------------------------------------------------

if ! manifest_paths="$(jq -r '.skills[]? // empty' "$MANIFEST")"; then
  echo "error: cannot parse $MANIFEST" >&2
  exit 2
fi
# Normalize "./skills/x/y/" -> "skills/x/y".
manifest_paths="$(printf '%s\n' "$manifest_paths" | sed -e 's|^\./||' -e 's|/*$||' | sed '/^$/d')"

in_manifest() { printf '%s\n' "$manifest_paths" | grep -qxF "$1"; }

# (b) every manifest path exists and holds a SKILL.md
while IFS= read -r p; do
  [ -n "$p" ] || continue
  if [ ! -d "$p" ]; then
    fail "$MANIFEST lists '$p', which does not exist"
  elif [ ! -f "$p/SKILL.md" ]; then
    fail "$MANIFEST lists '$p', which has no SKILL.md"
  fi
done <<<"$manifest_paths"

# --- per-skill checks -------------------------------------------------------

skill_count=0
while IFS= read -r skill_md; do
  skill_count=$((skill_count + 1))
  dir="$(dirname "$skill_md")"     # skills/<bucket>/<skill>
  folder="$(basename "$dir")"
  bucket="$(echo "$dir" | cut -d/ -f2)"
  depth="$(echo "$dir" | awk -F/ '{print NF}')"

  if [ "$depth" -ne 3 ]; then
    fail "$skill_md: expected skills/<bucket>/<skill>/SKILL.md"
  fi

  # (a) / (c) registration
  if contains_word "$bucket" "$SHIPPED_BUCKETS"; then
    in_manifest "$dir" || fail "$dir: shipped skill missing from $MANIFEST"
    grep -qF "(./$dir/SKILL.md)" "$README" ||
      fail "$dir: shipped skill not linked from $README as (./$dir/SKILL.md)"
    grep -qF "(./$folder/SKILL.md)" "skills/$bucket/README.md" ||
      fail "$dir: shipped skill not linked from skills/$bucket/README.md as (./$folder/SKILL.md)"
  elif contains_word "$bucket" "$UNSHIPPED_BUCKETS"; then
    in_manifest "$dir" && fail "$dir: unshipped ($bucket) skill must not be in $MANIFEST"
    grep -qF "$dir" "$README" && fail "$dir: unshipped ($bucket) skill must not be referenced in $README"
  else
    fail "$dir: unknown bucket '$bucket' (expected one of: $SHIPPED_BUCKETS $UNSHIPPED_BUCKETS)"
  fi

  # (f) usage guide: the name must stand alone. A hyphen counts as part of the
  # word, so "pr-quiz" in "pr-quiz-gate" does not count as a mention.
  if [ ! -f "$USAGE_DOC" ]; then
    fail "$dir: $USAGE_DOC is missing"
  elif ! grep -qE "(^|[^A-Za-z0-9_-])$folder([^A-Za-z0-9_-]|\$)" "$USAGE_DOC"; then
    fail "$dir: skill not mentioned in $USAGE_DOC (add it to a diagram or the cheat sheet)"
  fi

  # (d) / (e) frontmatter
  if ! keys="$(fm_keys "$skill_md")"; then
    fail "$skill_md: no YAML frontmatter (file must start with a closed --- block)"
    continue
  fi

  while IFS= read -r key; do
    [ -n "$key" ] || continue
    contains_word "$key" "$ALLOWED_KEYS" ||
      fail "$skill_md: frontmatter key '$key' is not a documented SKILL.md field"
  done <<<"$keys"

  name="$(fm_value "$skill_md" name)"
  desc="$(fm_value "$skill_md" description)"
  when="$(fm_value "$skill_md" when_to_use)"

  if [ -z "$name" ]; then
    fail "$skill_md: frontmatter is missing 'name'"
  elif [ "$name" != "$folder" ]; then
    fail "$skill_md: name '$name' does not match folder '$folder'"
  fi

  if [ -z "$desc" ]; then
    fail "$skill_md: frontmatter is missing 'description'"
  else
    listing="$desc"
    [ -z "$when" ] || listing="$desc $when"
    desc_len="$(char_count "$desc")"
    if [ "$desc_len" -gt "$DESC_MAX" ]; then
      fail "$skill_md: description is $desc_len chars; the Agent Skills spec allows $DESC_MAX (put the key use case first, detail in the body)"
    fi
    len="$(char_count "$listing")"
    if [ "$len" -gt "$LISTING_CAP" ]; then
      fail "$skill_md: description + when_to_use is $len chars; Claude Code truncates the listing at $LISTING_CAP"
    fi
  fi

  body_lines="$(awk 'NR == 1 { next } !closed && /^---[[:space:]]*$/ { closed = 1; next } closed { n++ } END { print n + 0 }' "$skill_md")"
  if [ "$body_lines" -gt "$BODY_LINES_MAX" ]; then
    contains_word "$folder" "$BODY_LINES_ALLOW" ||
      fail "$skill_md: body is $body_lines lines; keep it under $BODY_LINES_MAX and move detail to references/"
  elif contains_word "$folder" "$BODY_LINES_ALLOW"; then
    fail "$skill_md: body is $body_lines lines now; remove '$folder' from BODY_LINES_ALLOW"
  fi
done < <(find skills -name SKILL.md -not -path '*/node_modules/*' | sort)

if [ "$errors" -gt 0 ]; then
  echo "check-manifest: $errors violation(s) across $skill_count skill(s)"
  exit 1
fi
echo "check-manifest: OK ($skill_count skills)"
