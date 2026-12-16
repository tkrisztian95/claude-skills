#!/bin/sh
# Run a Python script with the first interpreter that works:
# python3, then python, then py (the Windows launcher).
#
# Used by the plugin hooks in hooks/hooks.json. A python.org install on
# Windows ships python.exe but no python3.exe, and the Windows Store
# "app execution aliases" put python/python3 stubs on PATH that only print
# "Python was not found" and exit non-zero. So a name on PATH is not enough:
# each candidate must run `-c ''` cleanly before it is used.
#
# Usage: sh py.sh <script.py> [args...]   (stdin is passed through)
py=
for c in python3 python py; do
  command -v "$c" >/dev/null 2>&1 || continue
  "$c" -c '' </dev/null >/dev/null 2>&1 || continue
  py=$c
  break
done
if [ -z "$py" ]; then
  echo "tkrisztian95-skills hook: no working Python found (tried python3, python, py); install Python 3, this hook is OFF" >&2
  exit 1
fi
exec "$py" "$@"
