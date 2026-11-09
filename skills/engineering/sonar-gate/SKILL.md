---
name: sonar-gate
description: "Use when the user wants a pull request to pass its SonarCloud / SonarQube quality gate. It asks the gate what is failing (`sonar quality-gate status`), then fixes only the failing dimensions: open issues on new code, duplicated blocks, and missing new-code coverage. Commits each batch after the repo's checks pass. Examples: \"make sonar pass on this PR\", \"clear the quality gate\", \"why is the sonar gate red\", \"fix the sonar issues on the PR\", \"fix sonar duplications\", \"sonar coverage is too low on my PR\", \"/sonar-gate\". Org-agnostic: reads org/server from the SonarQube CLI login or the SONARQUBE_CLI_* env vars, and the project map from .claude/sonar.md."
---

# sonar-gate: make a PR pass its SonarCloud / SonarQube quality gate

Make a pull request's quality gate go green. First ask the gate **what is
failing**, then fix only those dimensions, in this order so each commit is
reviewable: **issues, then duplications, then coverage**.

**Related:** to list issues or fix one issue by key, use Sonar's official
Claude Code plugin (`sonarqube@claude-plugins-official`: `/sonarqube:sonar-list-issues`,
`/sonarqube:sonar-fix-issue`, `/sonarqube:sonar-quality-gate`, and others). This
skill batches a whole PR's gate failures into reviewable commits.

**CLI policy:** prefer native `sonar` subcommands (SonarQube CLI 1.8 or later,
for `sonar quality-gate status`). Use `sonar api get <REST endpoint>` only for
what the CLI lacks: rule details (`/api/rules/show`), duplicated blocks
(`/api/duplications/show`) and per-line coverage (`/api/sources/lines`). Stored
CLI credentials supply auth for those calls.

## Configuration

Org-agnostic. Read config from the CLI login, the environment, and
`.claude/sonar.md`:

- **Org and server**: the CLI resolves these itself. In order:
  1. The `SONARQUBE_CLI_*` env vars, when a valid set is exported:
     `SONARQUBE_CLI_TOKEN` (a **user** token; project, global and scoped org
     tokens don't work) plus `SONARQUBE_CLI_ORG` for SonarQube Cloud, or plus
     `SONARQUBE_CLI_SERVER` for SonarQube Server. `SONARQUBE_CLI_SERVER`
     defaults to `https://sonarcloud.io`; use `https://sonarqube.us` for Cloud US.
  2. Otherwise, the keychain login saved by `sonar auth login`.

  `sonar auth status --format json` reports the resolved `server` and `org`.
  Use those values wherever `<ORG>` appears below. If `.claude/sonar.md` names a
  different org, flag the mismatch to the user.
- **Projects**: the project-key to local-path table in `.claude/sonar.md`. Run
  every fetch below for each project and merge. If the file is missing, the CLI
  auto-detects the key for a single-project repo; otherwise run
  `sonar list projects --format table` to find the keys, ask the user, and offer
  to seed `.claude/sonar.md` (the `setup-tkrisztian95-skills` skill does this).
- **Excluded paths**: the generated/excluded paths in `.claude/sonar.md` and
  `sonar-project.properties`. Never edit those.

Substitute `<ORG>`, `<PROJECT_KEY>`, `<PATH>` (the project's local path) and
`<PR>` (the PR number) below.

## Step 0: Auth and scope

```
sonar auth status --format json
```

- `sonar: command not found`: stop. Tell the user to install the SonarQube CLI
  (<https://docs.sonarsource.com/sonarqube-cli>).
- `status` is not `connected`: stop. Tell the user to run
  `sonar auth login` **in their own terminal** (for example
  `sonar auth login -s https://sonarcloud.io -o <ORG>`), or to export the
  `SONARQUBE_CLI_*` vars above. The login is a browser flow that an agent cannot
  complete, so don't try to run it yourself.

Resolve the PR number: use the one the user gave, else
`gh pr view --json number,headRefName -q .number` for the current branch. If no
PR exists for the branch, stop and tell the user. Confirm the PR back to the
user before you edit anything.

## Step 1: Ask the gate what is failing

Per project:

```
sonar quality-gate status -p <PROJECT_KEY> --pull-request <PR> --format json
```

(`sonar qg status` is the same command. Without `--pull-request`, the CLI
auto-detects the PR for the current git branch.) Exit codes:

- `0`: the gate passes. Report that and stop. There is nothing to fix.
- `51`: the gate fails. Read the failing conditions.
- `1`: no verdict. Usually the PR has no analysis yet. Tell the user to push or
  wait for CI, and stop.
- `2`: bad options. Fix the command.

Each failing condition carries a `breakdown.category`. Drill into each failing
category for the worst offenders:

```
sonar qg status -p <PROJECT_KEY> --pull-request <PR> --category issues --top 50 --format json
sonar qg status -p <PROJECT_KEY> --pull-request <PR> --category security --top 50 --format json
sonar qg status -p <PROJECT_KEY> --pull-request <PR> --category duplications --top 20 --format json
sonar qg status -p <PROJECT_KEY> --pull-request <PR> --category coverage --top 20 --format json
```

Run only the categories that actually fail. `breakdown.entries` gives `file`,
`line`, `key`, `rule` and `message` for issues/security, and `path`, `value`
(plus `blockCount`, `duplicatesWith` for duplications) for coverage and
duplications. If `totalCount` is more than `fetchedCount`, raise `--top`
(maximum 500).

A `dependency-risks` failure needs a dependency upgrade, not a code edit.
Report it to the user and don't touch it unless they ask.

Show the user the failing categories and counts before you start fixing.

## Step 2: Fix issues (only if `issues` or `security` fails)

The breakdown from Step 1 is usually enough. For the full list on the PR's new
code:

```
sonar list issues -p <PROJECT_KEY> --pull-request <PR> --new-code --format json
```

(The default statuses are `OPEN,CONFIRMED`. Add `--file <path>` to narrow to one
file.) Sort by severity and fix worst first.

For **each** issue:

1. Fetch the rule once per distinct rule and cache it:
   `sonar api get "/api/rules/show?key=<RULE_KEY>&organization=<ORG>"`
   (drop `organization` on SonarQube Server).
2. Strip the `<PROJECT_KEY>:` prefix to get the project-relative path, prepend
   the project's `<PATH>`, and read about 30 lines of context.
3. Skip generated/excluded code.
4. Make the smallest possible change. No explanatory comments, no refactor of
   the code around it. Follow the repo's coding conventions.

Verify (Step 5), then commit:

```
chore(sonar): fix PR #<PR> issues

<N> issues across <files>
```

## Step 3: Fix duplications (only if `duplications` fails)

For each file in the Step 1 breakdown, get the duplicated blocks:

```
sonar api get "/api/duplications/show?key=<PROJECT_KEY>:<path>&pullRequest=<PR>" | jq '{ duplications, files }'
```

Each `duplications[].blocks[]` entry points at a `files` entry (by its `_ref`
index) and gives a `from`/`size` line range. Read each block, then remove the
duplication the idiomatic way:

- Extract the repeated logic into a shared helper, hook or util. Respect the
  repo's import conventions.
- Replace each duplicated block with a call to the extraction.
- Collapse the real repeat. Never reshuffle lines just to fool the detector.

Verify (Step 5), then commit:

```
chore(sonar): dedupe PR #<PR> flagged blocks

extract <helper> shared by <files>
```

## Step 4: Fix coverage (only if `coverage` fails)

For each file in the Step 1 breakdown, get per-line coverage to see which new
lines are uncovered:

```
sonar api get "/api/sources/lines?key=<PROJECT_KEY>:<path>&pullRequest=<PR>" | jq '[.sources[] | select(.isNew == true) | { line, lineHits, conditions, coveredConditions }]'
```

Lines with `lineHits == 0`, or with `coveredConditions < conditions`, are the
gaps. Then:

1. Find the co-located test (per the repo's test conventions).
2. Add focused tests that exercise the uncovered lines and branches. Use real
   assertions on behavior, not calls that only pad coverage.
3. Prefer extending existing test blocks over new files.

Verify (Step 5), then commit:

```
test(sonar): cover PR #<PR> new-code gaps

add tests for <files>
```

## Step 5: Verify (after each batch)

Run the repo's checks for each project you touched: lint, type-check, and tests
with coverage. Before you commit the coverage batch, confirm in the local
coverage report that the previously uncovered lines are now hit. If a check
fails, fix it and run again. If you can't pass with a reasonable change, revert
that file and report it.

Stage only the files you edited (never `git add -A`). Make one commit per batch.

## Step 6: Push and report

- Ask before you push, unless the user already said to push. Pushing makes Sonar
  analyse the PR again. After CI finishes, run Step 1 again to confirm the gate.
- Never merge. Merging is always the user's explicit call.

End with a summary:

```
Gate (before):  FAILED: <failing categories>
Issues:         <fixed>/<total>  (skipped: <generated/unsafe>)
Duplications:   <blocks> collapsed across <files>
Coverage:       <lines> new lines now covered across <files>
Verified:       lint ✓ type-check ✓ tests ✓
```

Leave out the rows for categories that were not failing. Note anything left
unresolved (for example, a duplication that can't be collapsed without a risky
refactor, or a dependency risk) so the user can decide.
