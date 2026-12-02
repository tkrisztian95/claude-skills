#!/usr/bin/env python3
"""Render nested AGENTS.md files from the rules in .claude/rules/.

The map .claude/rules/rules-map.json lists, for each target AGENTS.md path,
the rule files to render into it, in order. Paths are relative to the
repository root. Each rule's YAML frontmatter is removed and the bodies are
joined under a generated-file header.

  python3 scripts/render-agent-rules.py          check: exit 1 if a target is
                                                 missing or out of date
  python3 scripts/render-agent-rules.py --write  write every target

Exit codes: 0 ok, 1 a target is missing or differs, 2 error (bad map, a path
outside the root, an empty rule list, an unreadable file, or a rule file named
in the map that does not exist).
"""
import argparse
import errno
import json
import pathlib
import sys

MAP_PATH = ".claude/rules/rules-map.json"
COMMAND = "python3 scripts/render-agent-rules.py --write"


def strip_frontmatter(text):
    """Remove a leading block delimited by '---' lines. Otherwise keep all."""
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].rstrip("\r\n") != "---":
        return text
    for i in range(1, len(lines)):
        if lines[i].rstrip("\r\n") == "---":
            return "".join(lines[i + 1:])
    return text


def _read(path):
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise ValueError(f"{path.name} is not valid UTF-8") from None


def inside(root, rel):
    """Return the resolved path of rel, or None when it is not inside root."""
    path = (root / rel).resolve()
    try:
        path.relative_to(root)
    except ValueError:
        return None
    return path


def render(root, rules):
    bodies = []
    for rel in rules:
        path = root / rel
        if not path.is_file():
            raise FileNotFoundError(rel)
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            raise ValueError(f"{rel} is not valid UTF-8") from None
        bodies.append(strip_frontmatter(text).strip("\n"))
    header = (
        "<!-- Generated file. Do not edit by hand. -->\n"
        "<!-- Source rules: " + ", ".join(rules) + " -->\n"
        "<!-- Update the rules, then run: " + COMMAND + " -->\n"
    )
    return header + "\n" + "\n\n".join(bodies) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--write", action="store_true",
                        help="write the targets instead of checking them")
    parser.add_argument("--root", default=".",
                        help="repository root (default: current directory)")
    args = parser.parse_args(argv)

    root = pathlib.Path(args.root).resolve()
    map_file = root / MAP_PATH
    if not map_file.is_file():
        print(f"No {MAP_PATH}: nothing to render.")
        return 0
    try:
        mapping = json.loads(map_file.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError, OSError) as err:
        print(f"{MAP_PATH} cannot be read as JSON: {err}", file=sys.stderr)
        return 2
    if not isinstance(mapping, dict) or not all(
            isinstance(v, list) and all(isinstance(r, str) for r in v)
            for v in mapping.values()):
        print(f"{MAP_PATH} must map each target path to a list of rule files.",
              file=sys.stderr)
        return 2
    if not mapping:
        print(f"{MAP_PATH} is empty: nothing to render.")
        return 0

    for target, rules in mapping.items():
        if not rules:
            print(f"{MAP_PATH}: {target} has no rule files.", file=sys.stderr)
            return 2
        for entry in [target, *rules]:
            if inside(root, entry) is None:
                print(f"{MAP_PATH}: {entry} is outside the repository root "
                      f"(entry for {target}).", file=sys.stderr)
                return 2

    current = None
    try:
        rendered = {}
        for target, rules in mapping.items():
            current = target
            rendered[target] = render(root, rules)
        current = None
        if args.write:
            for target, text in rendered.items():
                current = target
                out = root / target
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_text(text, encoding="utf-8")
                print(f"Wrote {target}")
            return 0
        stale = []
        for target, text in rendered.items():
            current = target
            out = root / target
            if out.exists() and not out.is_file():
                raise IsADirectoryError(errno.EISDIR, "not a file", str(out))
            if not out.is_file() or _read(out) != text:
                stale.append(target)
    except FileNotFoundError as err:
        if err.filename is None:
            print(f"Rule file not found: {err.args[0]} (named for {current})",
                  file=sys.stderr)
        else:
            print(f"Cannot read or write {err.filename}: {err.strerror}",
                  file=sys.stderr)
        return 2
    except ValueError as err:
        print(f"{err} (named for {current})", file=sys.stderr)
        return 2
    except OSError as err:
        print(f"Cannot read or write {err.filename or current}: {err.strerror}",
              file=sys.stderr)
        return 2

    if stale:
        for target in stale:
            print(f"Out of date or missing: {target}")
        print(f"Run: {COMMAND}")
        return 1
    print("All rendered files are up to date.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
