#!/usr/bin/env bash
# Check that a change to what the plugin ships comes with a version bump.
#
# A marketplace install is a cached copy pinned to the `version` in
# .claude-plugin/plugin.json. Installed users get new content only when that
# version goes up, so a change to shipped files without a bump silently never
# reaches them.
#
# Shipped files: skills/engineering/, skills/productivity/, hooks/,
# .claude-plugin/, and the hook scripts scripts/*.py (tests excluded).
# Not shipped: skills/personal/, skills/in-progress/, docs/, README, CI.
#
# Base: the first argument, else $GITHUB_BASE_REF (set on pull_request runs),
# else origin/main when the current branch is not main. On main itself (or a
# push run) there is nothing to compare, so the check passes.
#
# Exit 1 when shipped files changed and the version did not increase.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"

base="${1:-${GITHUB_BASE_REF:-}}"
if [ -z "$base" ]; then
  branch="$(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo HEAD)"
  case "$branch" in
    main|HEAD) echo "check-version-bump: no base branch to compare (on $branch); skipped"; exit 0 ;;
  esac
  base=main
fi
base_ref="origin/$base"

if ! git rev-parse --verify --quiet "$base_ref^{commit}" >/dev/null; then
  git fetch --quiet origin "$base" || true
fi
if ! git rev-parse --verify --quiet "$base_ref^{commit}" >/dev/null; then
  echo "check-version-bump: cannot resolve $base_ref; fetch it (CI: actions/checkout with fetch-depth: 0)" >&2
  exit 1
fi
if ! merge_base="$(git merge-base "$base_ref" HEAD 2>/dev/null)"; then
  echo "check-version-bump: no merge base with $base_ref (shallow clone? use fetch-depth: 0)" >&2
  exit 1
fi

shipped="$(git diff --name-only "$merge_base" HEAD |
  grep -E '^(skills/(engineering|productivity)/|hooks/|\.claude-plugin/|scripts/[^/]+\.py$)' |
  grep -vE '(^|/)test_[^/]*\.py$' || true)"

if [ -z "$shipped" ]; then
  echo "check-version-bump: OK (no shipped files changed against $base_ref)"
  exit 0
fi

old="$(git show "$merge_base:.claude-plugin/plugin.json" | jq -r '.version // empty')"
new="$(jq -r '.version // empty' .claude-plugin/plugin.json)"

if [ -z "$new" ]; then
  echo "FAIL: .claude-plugin/plugin.json has no version" >&2
  exit 1
fi

if [ "$old" = "$new" ] ||
   [ "$(printf '%s\n%s\n' "$old" "$new" | sort -V | tail -n 1)" != "$new" ]; then
  echo "FAIL: shipped files changed but the plugin version did not increase ($old -> $new)." >&2
  echo "Bump \"version\" in .claude-plugin/plugin.json so marketplace installs pick it up." >&2
  echo "Shipped files changed against $base_ref:" >&2
  printf '%s\n' "$shipped" | sed 's/^/  /' >&2
  exit 1
fi

echo "check-version-bump: OK ($old -> $new, $(printf '%s\n' "$shipped" | wc -l | tr -d ' ') shipped file(s) changed)"
