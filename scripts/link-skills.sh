#!/usr/bin/env bash
set -euo pipefail

# Links skills from this repository into ~/.claude/skills, so the local Claude
# CLI loads them.
#
# The shipped skills (skills/engineering, skills/productivity) come from the
# plugin. Load the plugin from this working copy instead of linking them:
#
#   export CLAUDE_CODE_PLUGIN_DIRS="$HOME/path/to/claude-skills"   # or: claude --plugin-dir <repo>
#
# Linking them as well would load every shipped skill twice: once as
# /tkrisztian95-skills:<name> from the plugin and once as /<name> from the link.
#
# Modes:
#   (default)         link only the unshipped buckets (personal/, in-progress/)
#   --all             link every bucket (use this if you don't load the plugin)
#   --unlink-shipped  remove links to shipped skills, link nothing
#
# Every mode first prunes dangling links and links into another checkout of
# this repo (another clone or worktree).

usage() {
  sed -n '4,22p' "$0" | sed 's/^# \{0,1\}//'
}

MODE=personal
case "${1:-}" in
  "") ;;
  --all) MODE="all" ;;
  --unlink-shipped) MODE="unlink" ;;
  -h|--help) usage; exit 0 ;;
  *) echo "error: unknown option: $1" >&2; usage >&2; exit 2 ;;
esac

REPO="$(cd "$(dirname "$0")/.." && pwd)"
DEST="$HOME/.claude/skills"
SHIPPED_BUCKETS="engineering productivity"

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

# The plugin name identifies other checkouts of this repo: a dir whose
# .claude-plugin/plugin.json carries the same name, with skills at
# <checkout>/skills/<bucket>/<skill>.
PLUGIN_NAME_RE="$(grep -o '"name": *"[^"]*"' "$REPO/.claude-plugin/plugin.json" | head -n 1)"
REPO_REAL="$(cd "$REPO" && pwd -P)"

is_shipped_bucket() {
  case " $SHIPPED_BUCKETS " in *" $1 "*) return 0 ;; esac
  return 1
}

# Prints "<checkout> <bucket>" when the resolved path is a skill inside a
# checkout of this repo (this one or another), else nothing.
checkout_of() {
  local resolved="$1" bucket_dir skills_dir checkout
  bucket_dir="$(dirname "$resolved")"
  skills_dir="$(dirname "$bucket_dir")"
  [ "$(basename "$skills_dir")" = "skills" ] || return 0
  checkout="$(dirname "$skills_dir")"
  if [ "$checkout" = "$REPO_REAL" ] ||
     { [ -n "$PLUGIN_NAME_RE" ] && [ -f "$checkout/.claude-plugin/plugin.json" ] &&
       grep -qF "$PLUGIN_NAME_RE" "$checkout/.claude-plugin/plugin.json"; }; then
    echo "$checkout $(basename "$bucket_dir")"
  fi
}

UNLINKED=""

for link in "$DEST"/*; do
  [ -L "$link" ] || continue
  name="$(basename "$link")"

  if [ ! -e "$link" ]; then
    target="$(readlink "$link" || true)"
    rm "$link"
    echo "removed dangling $name -> $target"
    UNLINKED="$UNLINKED $name"
    continue
  fi

  resolved="$(readlink -f "$link")"
  info="$(checkout_of "$resolved")"
  [ -n "$info" ] || continue  # not ours: leave it alone
  checkout="${info% *}"
  bucket="${info##* }"

  if [ "$checkout" != "$REPO_REAL" ]; then
    rm "$link"
    echo "removed $name -> $resolved (other checkout: $checkout)"
    UNLINKED="$UNLINKED $name"
  elif [ "$MODE" != all ] && is_shipped_bucket "$bucket"; then
    if [ "$MODE" = unlink ]; then
      rm "$link"
      echo "unlinked $name (shipped; load it from the plugin)"
      UNLINKED="$UNLINKED $name"
    else
      echo "note: $name is a shipped skill and still linked; it loads twice if the plugin is loaded too." \
        "Run with --unlink-shipped to remove it." >&2
    fi
  fi
done

if [ "$MODE" != unlink ]; then
  find "$REPO/skills" -name SKILL.md -not -path '*/node_modules/*' -not -path '*/deprecated/*' -print0 |
  while IFS= read -r -d '' skill_md; do
    src="$(dirname "$skill_md")"
    name="$(basename "$src")"
    bucket="$(basename "$(dirname "$src")")"
    if [ "$MODE" = personal ] && is_shipped_bucket "$bucket"; then
      continue
    fi
    target="$DEST/$name"

    if [ -e "$target" ] && [ ! -L "$target" ]; then
      rm -rf "$target"
    fi

    ln -sfn "$src" "$target"
    echo "linked $name -> $src"
  done
fi

# Murphy's law: a hook in a settings file may still run a script through a link
# that is now gone. A missing script makes `python3 <file>` exit 2, which blocks
# every tool call the hook matches. Warn about each such reference.
if [ -n "$UNLINKED" ]; then
  seen=""
  for settings in "$HOME/.claude/settings.json" "$HOME/.claude/settings.local.json" \
                  "$PWD/.claude/settings.json" "$PWD/.claude/settings.local.json"; do
    [ -f "$settings" ] || continue
    real="$(cd "$(dirname "$settings")" && pwd -P)/$(basename "$settings")"
    case " $seen " in *" $real "*) continue ;; esac
    seen="$seen $real"
    for name in $UNLINKED; do
      if grep -qE "(~|\\\$HOME|$HOME)/\.claude/skills/$name/" "$settings"; then
        echo "warning: $settings still references ~/.claude/skills/$name/, which is no longer linked." \
          "Point that hook at the repo or plugin copy, or it may block tool calls." >&2
      fi
    done
  done
fi

if [ "$MODE" = personal ]; then
  echo "Shipped skills are not linked. Load them from the plugin:" \
    "export CLAUDE_CODE_PLUGIN_DIRS=\"$REPO\" (or claude --plugin-dir \"$REPO\"). Use --all to link them instead."
fi
