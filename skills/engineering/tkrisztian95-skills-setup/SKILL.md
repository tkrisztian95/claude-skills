---
name: tkrisztian95-skills-setup
description: >-
  First-run setup for the tkrisztian95 skills. Checks prerequisites (the CLIs
  and env vars the skills need), configures the Jira skill for this repo/org
  (site, auth, optional project/epic routing) and the `sonar-gate` skill (org, server,
  project→path map), and confirms the PR-review skill's attribution rules are in
  place. Run this once after installing the skills, or whenever the `jira`,
  `sonar-gate`, `pre-mortem`, or `pr-review` skill seems to be missing context (wrong
  project, no auth, unknown site/org). Triggers on "set up the skills",
  "configure jira for this repo", "configure sonar for this repo",
  "/tkrisztian95-skills-setup".
disable-model-invocation: true
---

# Setup — tkrisztian95 skills

Configure the installed skills for the current machine and repo. There's nothing
to "install" beyond what `/plugin install` or `link-skills.sh` already did — this
skill wires up the *context and credentials* the skills assume so they don't have
to ask every time.

It covers these skills:

- **jira** — needs a site, auth, and (optionally) per-repo project/epic routing.
- **sonar-gate** — needs a SonarQube CLI login (org + server) and a
  project-key → local-path map.
- **pre-mortem** — no config; just confirm it's present.
- **pr-review** — relies on the `gh` CLI and the global attribution rules in
  `~/.claude/CLAUDE.md`.

This is a prompt-driven skill, not a script. Explore, present what you found,
confirm with the user, then write. Never write secrets into the repo.

## Process

### 1. Detect state

Check what's installed and what's missing. Don't assume — look:

- **Which skills are present**: `ls ~/.claude/skills` (symlinks into this repo) and
  any `.claude/skills/` in the current repo (project-scoped copies take precedence).
- **CLIs**:
  - `acli` (Jira) — `command -v acli`. Install: <https://developer.atlassian.com/cloud/acli/>
  - `sonar` (Sonar skills) — `command -v sonar`, and `sonar auth status`.
    Install: <https://docs.sonarsource.com/sonarqube-developer-tools/sonarqube-cli>
  - `gh` (PR review) — `command -v gh`, and `gh auth status`.
  - `git` — `command -v git`.
- **Jira env vars**: whether `$JIRA_SITE`, `$JIRA_USER_EMAIL`, `$JIRA_API_TOKEN`
  are set (check presence only — never echo the token).
- **Sonar config**: whether `SONARQUBE_CLI_TOKEN` / `SONARQUBE_CLI_ORG` /
  `SONARQUBE_CLI_SERVER` are set (presence only — never echo the token) and
  whether `.claude/sonar.md` already exists.
- **This repo**: `git remote -v` (GitHub owner/name), and whether `.claude/jira.md`
  already exists.

Summarise: which skills are active, which prerequisites are satisfied, what's
missing. Lead with the gaps.

### 2. Walk the config, one skill at a time

Present each section, get the user's answer, then move on. Don't dump everything
at once. Assume the user may not remember the details — open each with a one-line
explainer.

**A — Jira** (skip if the `jira` skill isn't installed and the user doesn't want it)

> The jira skill drives the `acli` CLI. It needs to know your Atlassian site and
> your credentials, and it works best if this repo has a default project + parent
> epic so it doesn't ask every time.

1. **Site & auth.** Confirm `$JIRA_SITE` (e.g. `your-org.atlassian.net`),
   `$JIRA_USER_EMAIL`, `$JIRA_API_TOKEN`. If any are unset, give the user the
   export lines to add to their shell profile (do **not** write these into the
   repo):
   ```sh
   export JIRA_SITE="your-org.atlassian.net"
   export JIRA_USER_EMAIL="you@example.com"
   export JIRA_API_TOKEN="…"   # from id.atlassian.com → Security → API tokens
   ```
   Then verify: `acli jira auth status` (offer to run the one-time
   `acli jira auth login` if it reports no session).
2. **Per-repo routing (optional).** Ask whether this repo's tickets default to a
   known project and parent epic. If yes, write `.claude/jira.md` from the seed in
   [assets/jira-routing.md](./assets/jira-routing.md), filling the project key,
   epic, and any area→epic rows. The jira skill reads this to route without asking.
   If the repo has no fixed routing, skip the file — the skill will ask per ticket.

**B — Sonar** (skip if `sonar-gate` isn't installed and the user doesn't want it)

> The `sonar-gate` skill drives the SonarQube CLI (1.8+, for
> `sonar quality-gate status`). It needs a CLI login (which carries your Sonar
> organization and server), and a map from each Sonar project key to its local
> path so it knows which files a finding points at.

1. **Login (org + server).** Run `sonar auth status --format json`. If it
   reports `connected`, note the `server` and `org` and move on. Otherwise the
   user picks one of:
   - **Keychain login (recommended on a dev machine).** The user runs it in
     their own terminal — it's a browser flow that an agent can't complete:
     ```sh
     sonar auth login -s https://sonarcloud.io -o your-org
     ```
     (SonarQube Server: `-s <server-url>`, no `-o`. Cloud US: `-s https://sonarqube.us`.)
   - **Env vars (CI, or no keychain).** A **user** token — project, global and
     scoped org tokens don't work. Give the user the lines for their shell
     profile; never write the token anywhere yourself:
     ```sh
     export SONARQUBE_CLI_TOKEN="<user token>"
     export SONARQUBE_CLI_ORG="your-org"            # SonarQube Cloud
     # export SONARQUBE_CLI_SERVER="https://..."    # SonarQube Server, or https://sonarqube.us for Cloud US
     ```
     When a valid set is exported, it wins over the keychain login.

   Re-run `sonar auth status` to confirm. Never put a token in the repo.
2. **Project map.** Write `.claude/sonar.md` from the seed in
   [assets/sonar-projects.md](./assets/sonar-projects.md). Fill one
   project-key → local-path row per analysed project (single-project repos use
   `.`; monorepos list each package). Run `sonar list projects --format table`
   to discover the exact keys, and list any generated/excluded paths so the
   skill skips them.

**C — pre-mortem**

> No setup needed. Confirm it's installed. Optionally note where the user wants
> the generated `PRE-MORTEM.md` to land (repo root by default).

**D — pr-review**

> Relies on the `gh` CLI (auth from step 1). The skill is self-contained — its
> attribution and never-merge rules live in the skill itself, so there's nothing
> to configure. Just confirm `gh auth status` is good. (If the user *also* wants
> these as always-on rules outside PR work — e.g. for Slack/commits — offer to
> add them to `~/.claude/CLAUDE.md`, but the skill doesn't depend on that.)

### 3. Confirm, then write

Show a draft of anything you're about to write — the `.claude/jira.md` and
`.claude/sonar.md` contents, any CLAUDE.md additions — and let the user edit
before you write. Only `.claude/` config and CLAUDE.md are written; credentials
go to the shell profile / keychain by the user, never to the repo.

If `.claude/jira.md` or `.claude/sonar.md` already exists, update it in place
rather than clobbering user edits.

### 4. Done

Report what's configured and what's still outstanding (e.g. "acli not installed —
jira skill will error until you install it"). Give the user the one or two
commands they still need to run themselves (CLI installs, shell-profile exports,
`acli jira auth login`) — these can't be done for them.
