#!/usr/bin/env bash
set -euo pipefail

# Links all skills in the repository to ~/.claude/skills, so that
# they can be used by the local Claude CLI.

REPO="$(cd "$(dirname "$0")/.." && pwd)"
DEST="$HOME/.claude/skills"

# If ~/.claude/skills is a symlink that resolves into this repo, we'd end up
# writing the per-skill symlinks back into the repo's own skills/ tree. Detect
# and bail out instead of polluting the working copy.
if [ -L "$DEST" ]; then
  resolved="$(readlink -f "$DEST")"
  case "$resolved" in
    "$REPO"|"$REPO"/*)
      echo "error: $DEST is a symlink into this repo ($resolved)." >&2
      echo "Remove it (rm \"$DEST\") and re-run; the script will recreate it as a real dir." >&2
      exit 1
      ;;
  esac
fi

mkdir -p "$DEST"

# Prune stale links before linking: dangling symlinks, and symlinks into a
# different checkout of this repo (another clone or worktree), so skills that
# were renamed or removed there don't linger next to the ones linked below.
# A checkout of this repo is a dir whose .claude-plugin/plugin.json carries the
# same plugin name, with skills at <checkout>/skills/<bucket>/<skill>.
PLUGIN_NAME_RE="$(grep -o '"name": *"[^"]*"' "$REPO/.claude-plugin/plugin.json" | head -n 1)"
REPO_REAL="$(cd "$REPO" && pwd -P)"

for link in "$DEST"/*; do
  [ -L "$link" ] || continue

  if [ ! -e "$link" ]; then
    target="$(readlink "$link" || true)"
    rm "$link"
    echo "removed dangling $(basename "$link") -> $target"
    continue
  fi

  resolved="$(readlink -f "$link")"
  case "$resolved" in
    "$REPO_REAL"/*) continue ;;
  esac

  checkout="$(dirname "$(dirname "$(dirname "$resolved")")")"
  [ "$(basename "$(dirname "$(dirname "$resolved")")")" = "skills" ] || continue
  manifest="$checkout/.claude-plugin/plugin.json"
  if [ -n "$PLUGIN_NAME_RE" ] && [ -f "$manifest" ] && grep -qF "$PLUGIN_NAME_RE" "$manifest"; then
    rm "$link"
    echo "removed $(basename "$link") -> $resolved (other checkout: $checkout)"
  fi
done

find "$REPO/skills" -name SKILL.md -not -path '*/node_modules/*' -not -path '*/deprecated/*' -print0 |
while IFS= read -r -d '' skill_md; do
  src="$(dirname "$skill_md")"
  name="$(basename "$src")"
  target="$DEST/$name"

  if [ -e "$target" ] && [ ! -L "$target" ]; then
    rm -rf "$target"
  fi

  ln -sfn "$src" "$target"
  echo "linked $name -> $src"
done
