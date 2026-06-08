---
name: sonar-fix-pr
description: "Use when the user wants to clear the whole SonarCloud / SonarQube quality gate for a pull request — fix every open issue on the PR's new code, remove flagged duplications, and add tests for missing coverage. Examples: \"fix all sonar issues on this PR\", \"make sonar pass for the PR\", \"clear the quality gate\", \"fix sonar duplications and coverage\", \"/sonar-fix-pr\". Org-agnostic — reads org/projects from config. Variant of sonar-fix that batches across a whole PR."
---

# sonar-fix-pr — clear a PR's SonarCloud / SonarQube quality gate

Fix everything Sonar reports against a pull request's **new code**: open issues,
duplicated blocks, and uncovered new lines. Same edit discipline as the
`sonar-fix` skill, batched across the whole PR and across every configured
project.

Run the three dimensions in this order so each commit is reviewable:
**issues → duplications → coverage**.

**CLI policy:** prefer native `sonar` subcommands. Issues come from
`sonar list issues` (supports `--pull-request`, `--branch`, `--statuses`,
`--severities`). The CLI has **no** native subcommand for rule details, measures,
duplications, or per-line sources, so those steps use `sonar api get <REST endpoint>`
(stored CLI creds supply auth) — that's expected, not a workaround to remove.

## Configuration

Org-agnostic; read config from the environment + `.claude/sonar.md` (see the
`sonar-list` skill's Configuration section for the full description):

- **Organization**: `$SONAR_ORG`, else the `Organization` line in `.claude/sonar.md`, else ask.
- **Host**: `$SONAR_HOST` (default `https://sonarcloud.io`).
- **Projects**: the project-key → local-path table in `.claude/sonar.md`. Run
  every fetch below for each project and merge.
- **Auth**: keychain creds from `sonar auth login -s <HOST> -o <ORG>`.

Substitute `<ORG>`, `<PROJECT_KEY>`, `<PATH>` (the project's local path) and
`<PR>` (the PR number) below.

## Inputs

- PR number: the number the user provides. If none, resolve from the current
  branch with `gh pr view --json number,headRefName,headRefOid -q .`. If no PR
  exists for the branch, stop and tell the user.

## Step 0 — Auth + scope

Verify the CLI as in `sonar-list` (`sonar auth status`; if not authed, stop and
give `sonar auth login -s <HOST> -o <ORG>`). Resolve the PR number and confirm it
back to the user before editing anything.

## Step 1 — Fix all issues on the PR

Fetch open issues scoped to the PR with the **native** subcommand (run per
project — `list issues` supports `--pull-request` directly, no REST needed):

```
sonar list issues -p <PROJECT_KEY> --pull-request <PR> --statuses OPEN,CONFIRMED --page-size 500 --format json
```

Sort client-side by severity rank (`BLOCKER > CRITICAL > MAJOR > MINOR > INFO`)
and fix worst-first. Pass `--severities BLOCKER,CRITICAL,MAJOR` to triage only the
high ones.

For **each** issue, apply the single-issue flow from the `sonar-fix` skill:

1. Fetch the rule (`/api/rules/show?key=<RULE_KEY>&organization=<ORG>`) once per
   distinct rule and cache it.
2. Strip the `<PROJECT_KEY>:` prefix to get the project-relative path; prepend the
   project's `<PATH>`; read 30 lines of context.
3. Skip generated/excluded code (per `.claude/sonar.md` / `sonar-project.properties`).
4. Make the smallest possible change. No explanatory comments, no surrounding
   refactor. Follow the repo's coding conventions.

Group fixes by file. After all issue edits, verify (Step 4) then commit:

```
chore(sonar): fix PR #<PR> SonarCloud issues

<N> issues across <files>
```

## Step 2 — Fix duplications

Find files with new duplicated lines on the PR (per project):

```
sonar api get "/api/measures/component_tree?component=<PROJECT_KEY>&pullRequest=<PR>&metricKeys=new_duplicated_lines,new_duplicated_lines_density&qualifiers=FIL&s=metric&metricSort=new_duplicated_lines&asc=false&ps=100" | jq '[.components[] | select((.measures[]?.period.value // "0" | tonumber) > 0) | { path, measures }]'
```

For each flagged file, get the duplicated blocks:

```
sonar api get "/api/duplications/show?key=<PROJECT_KEY>:<path>&pullRequest=<PR>" | jq '{ duplications, files }'
```

The `duplications[].blocks[]` reference `files` entries (the `_ref` index) and
give `from`/`size` line ranges. Read each block, then remove the duplication the
idiomatic way:

- Extract the repeated logic into a shared helper / hook / util (respect the
  repo's import conventions).
- Replace each duplicated block with a call to the extraction.
- Do not just reshuffle lines to fool the detector — collapse the actual repeat.

Verify (Step 4), then commit:

```
chore(sonar): dedupe PR #<PR> flagged blocks

extract <helper> shared by <files>
```

## Step 3 — Fix missing coverage

Find files below the new-code coverage bar (per project):

```
sonar api get "/api/measures/component_tree?component=<PROJECT_KEY>&pullRequest=<PR>&metricKeys=new_uncovered_lines,new_uncovered_conditions,new_coverage&qualifiers=FIL&s=metric&metricSort=new_uncovered_lines&asc=false&ps=100" | jq '[.components[] | select((.measures[]? | select(.metric=="new_uncovered_lines") | .period.value // "0" | tonumber) > 0) | { path, measures }]'
```

For each file, pull per-line coverage to see exactly which new lines are uncovered:

```
sonar api get "/api/sources/lines?key=<PROJECT_KEY>:<path>&pullRequest=<PR>" | jq '[.sources[] | select(.isNew == true) | { line, lineHits, conditions, coveredConditions }]'
```

Lines with `lineHits == 0`, or `coveredConditions < conditions`, are the gaps. Then:

1. Find the co-located test (per the repo's test conventions).
2. Add focused tests that exercise the uncovered lines and branches — real
   assertions on behavior, not coverage-padding calls.
3. Prefer extending existing test blocks over new files.

Verify (Step 4), then commit:

```
test(sonar): cover PR #<PR> new-code gaps

add tests for <files>
```

## Step 4 — Verify (after each batch)

Run the repo's checks for each project you touched (lint, type-check, tests with
coverage). Confirm previously-uncovered lines are now hit in the local coverage
report before committing the coverage batch. If a check fails, fix and re-run; if
you can't pass with a reasonable change, revert that file and report it.

## Step 5 — Push and report

Stage only files you edited (never `git add -A`). After the three batches:

- Push the branch so Sonar re-analyses the PR (ask first if the user hasn't okayed
  pushing).
- Do **not** merge — always the user's explicit call.

End with a summary table:

```
Issues:       <fixed>/<total>  (skipped: <generated/unsafe>)
Duplications: <blocks> collapsed across <files>
Coverage:     <lines> new lines now covered across <files>
Verified:     lint ✓ type-check ✓ coverage ✓
```

Note anything left unresolved (e.g. a duplication that can't be collapsed without
a risky refactor) so the user can decide.
