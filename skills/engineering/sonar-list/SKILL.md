---
name: sonar-list
description: "Use when the user wants to list, browse, or triage open SonarCloud / SonarQube issues for a repo so they can pick one to fix. Examples: \"list sonar issues\", \"what sonar problems are open\", \"show me sonarcloud issues\", \"/sonar-list\". Optional arg = max issues per project (default 10). Org-agnostic — reads org/projects from config. Read-only; pairs with the sonar-fix skill."
---

# sonar-list — list open SonarCloud / SonarQube issues

List open issues for the configured project(s), sorted by severity, so the user
can pick one to feed into the `sonar-fix` skill.

## Configuration

This skill is org-agnostic. Read configuration from the environment and a
project-local file so it works across orgs, hosts, and repos:

- **Organization**: `$SONAR_ORG`. If unset, read the `Organization` line from
  `.claude/sonar.md`. If neither is set, ask the user once.
- **Host**: `$SONAR_HOST` (default `https://sonarcloud.io`; a SonarQube Server
  URL for self-hosted).
- **Projects**: the project-key → local-path table in `.claude/sonar.md`. For a
  single-project repo that's one row (`.` as the path); for a monorepo, one row
  per analysed project. If `.claude/sonar.md` is missing, run
  `sonar list projects -o <ORG>` to discover keys, or ask — and offer to seed the
  file (the `setup-tkrisztian95-skills` skill writes it).
- **Auth**: SonarQube CLI creds in the OS keychain after
  `sonar auth login -s <HOST> -o <ORG>` (browser flow, no token to paste).

Substitute `<ORG>`, `<HOST>`, and each `<PROJECT_KEY>` below from that config.

## Inputs

- Max per project: the number the user provides (default 10 if empty or non-numeric).

## Step 1 — Check CLI auth

Use the Bash tool. Verify the CLI is installed and logged in:

```
sonar auth status
```

If not authenticated, stop and tell the user to run:

```
sonar auth login -s <HOST> -o <ORG>
```

(Browser flow — no token needed.) If the `sonar` command is not found, stop and
tell the user to install the SonarQube CLI
(<https://docs.sonarsource.com/sonarqube-developer-tools/sonarqube-cli>).

## Step 2 — Fetch

Resolve the page size: if the user gave a positive integer, use it; otherwise use
`10`. Substitute it as `<PS>` below.

Default: the **native** `sonar list issues` subcommand with `--format toon`
(LLM-optimised output). `--statuses OPEN,CONFIRMED` mirrors the `resolved=false`
filter. Run it once per project in the config:

```
sonar list issues -p <PROJECT_KEY> --statuses OPEN,CONFIRMED --page-size <PS> --format toon
```

Narrow with `--severities BLOCKER,CRITICAL,MAJOR` when the user only wants the
worst — it filters server-side before the small `--page-size` truncates.

If a response reports an error, surface it.

**Fallback to `sonar api get`** when the native subcommand lacks a needed flag —
e.g. the CLI has no server-side severity *sort*, so when a small `--page-size`
would hide the worst issues behind older MINOR ones, fall back to the REST
endpoint:

```
sonar api get "/api/issues/search?componentKeys=<PROJECT_KEY>&resolved=false&s=SEVERITY&asc=false&ps=<PS>" | jq '{ total: .total, issues: [.issues[] | { key, severity, type, rule, component, line, message }] }'
```

After fetching with the native command, sort the toon output client-side by
severity rank (`BLOCKER > CRITICAL > MAJOR > MINOR > INFO`) before rendering.

## Step 3 — Render

For each project print a table-like block:

```
## <project label> (<total> open)

1. BLOCKER  typescript:S1234  src/components/Foo.tsx:42
   KEY: AY1a2b3c-... — message text
2. CRITICAL ...
```

- Strip the `<PROJECT_KEY>:` prefix from `component` for the path.
- Order by severity (keep the sorted order).
- Show at most `max-per-project` rows per project, even if `total` is higher.

## Step 4 — Hint

End with:

```
Fix one: ask me to run sonar-fix <KEY>
```

No edits, no commits — this skill is read-only.
