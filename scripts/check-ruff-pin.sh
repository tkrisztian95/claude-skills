#!/usr/bin/env bash
set -euo pipefail

# The ruff version in .pre-commit-config.yaml must match the one the CI
# `ruff` job pins in .github/workflows/validate.yml. Otherwise the local hook
# and CI can format the same file differently, and a commit that passed the
# hook fails CI.
#
# Needs: bash, grep, sed. Prints one line per violation; exits 1 on any.

REPO="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO"

WORKFLOW=".github/workflows/validate.yml"
PRECOMMIT=".pre-commit-config.yaml"

ci_versions="$(grep -o 'ruff==[0-9][0-9.]*' "$WORKFLOW" | sed 's/ruff==//' | sort -u)"
hook_version="$(grep -A1 'astral-sh/ruff-pre-commit' "$PRECOMMIT" | sed -n 's/.*rev: *v\{0,1\}\([0-9][0-9.]*\).*/\1/p')"

errors=0
if [ -z "$ci_versions" ]; then
  echo "FAIL: no ruff==<version> pin found in $WORKFLOW"
  errors=1
elif [ "$(printf '%s\n' "$ci_versions" | wc -l | tr -d ' ')" -ne 1 ]; then
  echo "FAIL: $WORKFLOW pins more than one ruff version: $(echo "$ci_versions" | tr '\n' ' ')"
  errors=1
fi
if [ -z "$hook_version" ]; then
  echo "FAIL: no ruff-pre-commit rev found in $PRECOMMIT"
  errors=1
fi
if [ "$errors" -eq 0 ] && [ "$ci_versions" != "$hook_version" ]; then
  echo "FAIL: $PRECOMMIT uses ruff $hook_version, $WORKFLOW pins $ci_versions"
  errors=1
fi

if [ "$errors" -ne 0 ]; then
  exit 1
fi
echo "check-ruff-pin: OK (ruff $hook_version)"
