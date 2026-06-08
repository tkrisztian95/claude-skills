---
name: sonar-fix
description: "Use when the user wants to fix a single SonarCloud / SonarQube issue by its key. Fetches the issue + rule, edits the affected file, runs the repo's lint/type-check/tests, then commits. Examples: \"fix sonar issue AY1a2b3c\", \"sonar-fix <key>\", \"resolve this sonarcloud finding\". Org-agnostic — reads org/projects from config. Pairs with sonar-list (pick a key) and sonar-fix-pr (fix a whole PR)."
---

# sonar-fix — fix one SonarCloud / SonarQube issue

You are fixing a single SonarCloud / SonarQube issue.

## Configuration

Org-agnostic; read config from the environment + `.claude/sonar.md` (see the
`sonar-list` skill's Configuration section for the full description):

- **Organization**: `$SONAR_ORG`, else the `Organization` line in `.claude/sonar.md`, else ask.
- **Host**: `$SONAR_HOST` (default `https://sonarcloud.io`).
- **Projects**: the project-key → local-path table in `.claude/sonar.md`.
- **Auth**: keychain creds from `sonar auth login -s <HOST> -o <ORG>`.

Substitute `<ORG>`, `<HOST>`, `<PROJECT_KEY>` from that config.

## Inputs

- Issue key: the key the user provides.

## Step 1 — Check CLI auth and fetch issue/rule context

Use the Bash tool. Verify the CLI:

```
sonar auth status
```

If not authenticated, stop and give the user `sonar auth login -s <HOST> -o <ORG>`
(browser flow). If `sonar` is not found, stop and tell them to install the CLI.

The native `sonar list issues` subcommand can't target one issue by key, and the
CLI has no rule-show command, so this step uses `sonar api get` against the REST
endpoints (stored CLI creds supply auth). That's the intended fallback — there's
no native equivalent to switch to.

Fetch the issue (substitute the actual key for `<KEY>`):

```
sonar api get "/api/issues/search?issues=<KEY>&organization=<ORG>&additionalFields=_all" | jq '{ issue: .issues[0], component: .components[0] }'
```

Then fetch rule details using the `rule` field from the issue payload:

```
sonar api get "/api/rules/show?key=<RULE_KEY>&organization=<ORG>" | jq '{ name: .rule.name, severity: .rule.severity, htmlDesc: .rule.htmlDesc }'
```

If the issue payload is empty (`.issues[0] == null`): the key may be wrong, the
issue closed, or the token lacks access. Stop and report.

## Step 2 — Locate the file

From the issue payload extract:

- `issue.component` → strip the `<PROJECT_KEY>:` prefix to get the
  project-relative path, then prepend that project's **local path** from
  `.claude/sonar.md` (for a single-project repo the local path is `.`).
- `issue.line`, `issue.textRange`, `issue.rule`, `issue.message`.

Read the file. Read 30 lines of context around the issue line.

Generated code is off-limits — if the file matches an exclusion listed in
`.claude/sonar.md` or `sonar-project.properties`, abort and tell the user.

## Step 3 — Plan the fix

Briefly state (1–3 sentences):

- What the rule wants.
- The minimal change you will make.
- Why this fix is safe (no behavior change, or what behavior change is intended).

## Step 4 — Apply

Use `Edit` to make the smallest possible change. Do not add comments explaining
the Sonar fix. Do not refactor surrounding code. Follow the repo's coding
conventions (e.g. a `.cursor/rules/*` or `.editorconfig`, if present).

## Step 5 — Verify

Run the repo's checks for the affected project (discover them from
`package.json` / `Makefile` / repo docs — typically lint, type-check, tests). In
a monorepo, scope to the affected package/workspace. If any step fails, fix and
re-run. If you cannot make it pass with a small change, revert and report.

## Step 6 — Commit

Stage only the files you edited (no `git add -A`). Then:

```
git commit -m "chore(sonar): fix <RULE_KEY> in <short-path>

SonarCloud issue: <KEY>
Rule: <rule name>
"
```

Do not push. Do not amend. Do not open a PR — the user will batch and review.

## Reporting

End with a 2-line summary:

- Fixed: `<rule>` at `<file>:<line>`
- Verified: lint ✓ type-check ✓ tests ✓
