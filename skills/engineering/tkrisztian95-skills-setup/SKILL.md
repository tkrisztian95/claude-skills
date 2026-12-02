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
  Also checks what `self-review`, `address-review` (python3 for its
  review-reply gate), `second-opinion` (the gemini / ollama CLIs),
  `server-audit`, `linear` (the Linear MCP server) and `ci-triage` (gh) need,
  and recommends GitNexus (a call-graph index) for the review skills.
disable-model-invocation: true
---

# Setup — tkrisztian95 skills

Configure the installed skills for the current machine and repo. There's nothing
to "install" beyond what `/plugin install` or `link-skills.sh` already did — this
skill wires up the *context and credentials* the skills assume so they don't have
to ask every time.

It covers these skills:

- **jira** — needs a site, auth, and (optionally) per-repo project/epic routing.
- **linear** — needs the Linear MCP server connected; an optional
  `.claude/linear.md` holds the repo's default team, routing and labels.
- **sonar-gate** — needs a SonarQube CLI login (org + server) and a
  project-key → local-path map.
- **pre-mortem** — no config; just confirm it's present.
- **pr-review** — relies only on the `gh` CLI; its attribution and never-merge
  rules live in the skill itself.
- **self-review** / **pr-findings** — no config; need `gh`. They use a
  GitNexus index for call-graph reach when the repo has one (optional,
  recommended; `address-review` uses it too).
- **address-review** — needs `gh`, plus `python3` for its review-reply gate (a
  hook the skill registers itself when invoked; an always-on variant is optional).
- **second-opinion** — needs the `gemini` and/or `ollama` CLI.
- **ci-triage** — no config; needs `gh`.
- **server-audit** — no config; just confirm it's present.

It also offers two optional global rule blocks for `~/.claude/CLAUDE.md`: a
how-question gets a plan first (including how a failure would be noticed), not a
build; and a set of PR norms (rebase, draft, assignee and reviewers, follow-up
issues for post-merge checks, monitoring and alerts).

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
  - `python3` (address-review's gate) — `command -v python3`.
  - `gemini` / `ollama` (second-opinion) — `command -v gemini`,
    `command -v ollama`; one of them is enough.
  - `gitnexus` (optional, recommended for pr-findings, self-review and
    address-review) — `command -v gitnexus`, and in the repo `gitnexus status`
    (`Repository not indexed.`, `Status: ⚠️ stale`, or an up-to-date index).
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
   The file can also carry an optional `## Read-only projects` table (project,
   status, where it's tracked instead): frozen projects the jira skill still
   views and searches but never creates, edits, comments on, transitions or
   links work items in. Ask whether any project is read-only; omit the table if
   none is.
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

**E — self-review and pr-findings**

> No config. `pr-findings` is the shared finding engine: it reads the PR with
> `gh` (auth from step 1), fans out read-only review agents, and never posts
> anything. `self-review` runs it on your own PR and fixes on your branch;
> `pr-review` runs it on someone else's. Just confirm `gh auth status` is good.

**Code intelligence — GitNexus** (optional, recommended)

> GitNexus indexes a repo into a call graph. With an index, `pr-findings`
> counts a change's callers from the graph instead of `git grep`, and
> `self-review` and `address-review` check a symbol's blast radius before
> they change it. Without it they fall back to `git grep`, and each
> `pr-findings` report says so in one line.

1. **License first.** GitNexus is under the PolyForm Noncommercial 1.0.0
   license. Say so before recommending it: for commercial code the user needs
   a commercial license from its author, or should skip it.
2. **CLI.** `command -v gitnexus`. If missing, give the user the install
   command to run themselves: `npm install -g gitnexus` (Node.js 22.18 or
   24.11 and later).
3. **Agent wiring (optional).** `gitnexus setup --coding-agent claude`
   adds the GitNexus MCP server, skills and hooks to the user's Claude Code
   config. It edits files outside the repo: describe what it changes and run
   it only when the user says yes. The review skills work through the CLI
   without it.
4. **Index this repo.** Run `gitnexus status` here. When it prints
   `Repository not indexed.` or `Status: ⚠️ stale`, offer
   `gitnexus analyze`. Tell the user first what it writes: a `.gitnexus/`
   folder (add it to `.gitignore`), and, unless they pass `--skip-agents-md`
   and `--skip-skills`, a GitNexus section in `AGENTS.md` and `CLAUDE.md` plus
   skill files under `.claude/skills/`. Run it only after an explicit yes,
   with the flags the user picked. Re-run it after big changes, or ask for
   `gitnexus analyze --watch` to keep it current.

**F — address-review**

> Needs `gh` (auth from step 1). It keeps a per-PR evidence ledger under
> `~/.claude/review-ledger/` (override with `$CLAUDE_REVIEW_LEDGER_DIR`) — no
> setup needed for that.

1. **python3.** Confirm `command -v python3`. The review-reply gate is a
   Python script; without python3 the skill still works, the gate just can't run.
2. **The review-reply gate.** Explain it in one or two lines: it's a Claude Code
   `PreToolUse` hook on the Bash tool that blocks replying to or resolving a PR
   review thread until that thread's ledger record holds the evidence (claim,
   probes, verdict, and the fix or follow-up the verdict requires). The skill
   registers it itself whenever address-review is invoked, so there is nothing
   to set up for that.
3. **Always-on gate (optional).** The skill hook exists only after the skill has
   run in a session. If the user wants thread replies gated in every session,
   check whether `~/.claude/settings.json` already runs `review-reply-gate.py`.
   If not, show them the always-on snippet from address-review's SKILL.md
   ("The review-reply gate" → "Always-on") — use that copy, it resolves the
   script path for both symlink and plugin installs.
   **Never edit the user's settings without asking.** Offer it; write it only if
   the user explicitly says yes, merge it into their existing `hooks` rather than
   replacing them, and show the exact change first.

**G — second-opinion**

> Sends a short brief to a separate model for an independent take: Gemini
> (cloud, via the `gemini` CLI) or a local model (via `ollama`). It needs at least
> one of them; nothing else to configure.

- **gemini** — if `command -v gemini` finds it, ask the user to confirm it's
  signed in (run `gemini` once interactively, or set `GEMINI_API_KEY` in their
  shell profile — never echo or write the key). Install:
  <https://github.com/google-gemini/gemini-cli>.
- **ollama** — if `command -v ollama` finds it, run `ollama list` to see the local
  models. The skill only runs a model that's already pulled; the user can set a
  default with `$OLLAMA_MODEL` in their shell profile. If none is pulled, give the
  user `ollama pull <model>` to run themselves — it's a large download. Install:
  <https://ollama.com/download>.
- If neither is installed, tell the user second-opinion won't run until one is.

**H — server-audit**

> No config. It audits a Linux host read-only with a bundled collector script,
> locally or over `ssh`, and asks for the host and report location each run.
> Just confirm it's installed.

**I — Plan-first rule** (optional, global — not tied to a skill)

> An always-on rule for `~/.claude/CLAUDE.md`: when the user asks *how*
> something could, should or would be done, or asks "what now?" / "what's
> next?", Claude answers with a plan or the list of next steps and stops,
> instead of starting to build. The plan also says how a failure would be
> noticed and which alerts to set up.

1. **Detect.** Check whether `~/.claude/CLAUDE.md` already carries it:
   `grep -n -i "how-question" ~/.claude/CLAUDE.md`. Also skim the file for a rule
   that says the same thing in other words. If either is there, check that it
   also asks for monitoring and alerts (`grep -n -i "alert" ~/.claude/CLAUDE.md`
   near the rule) and covers next-step questions (`grep -n -i "what now"
   ~/.claude/CLAUDE.md`). If both are there, say so and skip. Otherwise offer
   only the missing bullets from the block below, to add under the existing rule.
2. **Offer.** Show the block below and ask whether to add it. Write it only if
   the user says yes. Append it to the end of `~/.claude/CLAUDE.md` (create the
   file if it doesn't exist); never rewrite the rest of the file.
   ```markdown
   # a how-question gets a plan first
   When the user asks how something could, should or would be done, answer with
   a plan and stop: what changes, where, and in what order. End with a question
   about what to build.
   - The plan also says how a failure would be noticed (logs, metrics, errors,
     dashboards) and which alerts exist or must be set up. Assume it will fail
     somewhere (Murphy's law). For a change with no runtime surface, say so.
   - Create no branches, files, PRs or other outward actions until the user
     approves the plan.
   - This holds even when the same message also asks to build something. The
     plan comes first.
   - A direct imperative ("do it", "build X") is not a how-question. Act on it.
   - "What now?", "what's next?" and "merged, what now?" ask for options. List
     the next steps and stop; don't pull, clean up, update or install anything
     until the user picks one.
   ```

**J — Consent gate** (optional, plugin-wide)

> An opt-in `PreToolUse` hook that ships with the plugin (`hooks/hooks.json`).
> When on, it blocks high-impact outward actions under the user's name — merging,
> approving, posting comments or reviews, creating PRs and issues, cancelling or
> transitioning tickets, deploying, publishing, API writes, write-type MCP tools —
> unless the user's latest message names the action with an explicit verb, or
> says yes to a question of Claude's that named it, or is a reply Claude quoted
> and defined as naming it ("post all" after `"post all" also resolves`). A bare
> "ok" or "do it" is not
> enough. Local work, `git push` and `gh pr edit` are never gated. It is off
> unless `TKRISZTIAN95_CONSENT_GATE=1`.

1. **Detect the current state.** Look, don't assume:
   - the running session: `printenv TKRISZTIAN95_CONSENT_GATE` (empty means unset);
   - user settings: `jq -r '.env.TKRISZTIAN95_CONSENT_GATE // "unset"' ~/.claude/settings.json`;
   - this repo: the same `jq` on `.claude/settings.json` and `.claude/settings.local.json`
     if they exist;
   - `command -v python3`: the gate is a Python script, and without python3 it
     does nothing;
   - how the skills are installed: the hook loads only with the plugin install
     (`/plugin install`). A `link-skills.sh` symlink install doesn't load plugin
     hooks. In that case point the user at the README "Hooks" section, which
     shows how to add the hook to their own settings.

   Report on or off, and which file sets it. Only the value `1` turns it on.
2. **Offer it.** Explain it in one or two lines, then ask an explicit question,
   for example: "Turn on the consent gate for all projects by adding
   `TKRISZTIAN95_CONSENT_GATE=1` to `env` in `~/.claude/settings.json`?" Offer
   `.claude/settings.local.json` instead if the user wants it for this repo only.
   If it is already on, offer to turn it off (remove the key) the same way.
3. **Confirm before writing.** Show the exact change first. Write only after the
   user explicitly says yes. Merge the key into the existing `env` object and
   keep every other key, for example:
   ```sh
   jq '.env.TKRISZTIAN95_CONSENT_GATE = "1"' ~/.claude/settings.json > ~/.claude/settings.json.tmp \
     && mv ~/.claude/settings.json.tmp ~/.claude/settings.json
   ```
   If the file doesn't exist, create it as `{"env": {"TKRISZTIAN95_CONSENT_GATE": "1"}}`.
   To turn it off, use `del(.env.TKRISZTIAN95_CONSENT_GATE)` instead. Tell the
   user to start a new session so the hook sees the change. Besides the
   address-review hook, this is the only settings change this skill may make,
   and only after that explicit yes.

**K — PR norms** (optional, global — not tied to a skill)

> Always-on PR habits for `~/.claude/CLAUDE.md`. `open-pr`, `address-review`
> and `wrap` already follow them when they run; the global block makes them
> hold for a quick `gh pr create` or a branch update in the middle of other work.

1. **Detect.** Check whether `~/.claude/CLAUDE.md` already carries them:
   `grep -n -i -E "PR norms|force-with-lease|follow-up issue|post-merge|never merge (main|the base)" ~/.claude/CLAUDE.md`.
   Also skim the file for rules that say the same things in other words. If all
   five bullets below are covered, say so and skip. If some are, offer only the
   missing ones.
2. **Offer.** Show the block below and ask whether to add it. Write it only if
   the user says yes. Append it to the end of `~/.claude/CLAUDE.md` (create the
   file if it doesn't exist); never rewrite the rest of the file.
   ```markdown
   # PR norms
   - Update a feature branch by rebasing it onto its base. Never merge the base
     into it. Push a rebased branch with `git push --force-with-lease`, and only
     after the user confirms that push.
   - Open every PR as a draft. The user marks it ready for review.
   - Give every PR an assignee (the author) and reviewers (from the repo's config
     or CODEOWNERS, else ask; never guess). On the user's own personal repo, skip
     both.
   - A test-plan item that can only be verified after merge or deploy is
     tracked in a ticket, linked from the item, so it stays in the backlog even
     if the box is never ticked. If the work started from a ticket (GitHub
     issue, Jira, Linear), add the check there and keep that ticket open until
     it is verified. Open a new issue only when there is no originating ticket,
     or when the check is a bigger task of its own that can start only after
     this work is done; mark it blocked by the original. Write either only
     after the user's OK.
   - Plan for failure (Murphy's law). Every plan and PR says how a failure would
     be noticed (logs, metrics, errors, dashboards), which alerts exist or must
     be created, and the first move if it breaks. A change with no runtime
     surface says `n/a` and why.
   ```

**L — pr-quiz gate** (optional, user-wide; skip if the `pr-quiz` skill isn't installed)

> The `pr-quiz` skill asks "3 truths and 1 lie" about a PR before you mark it
> ready or approve it. Its mode is `off`, `soft` (ask, never block) or `hard`
> (the plugin's pr-quiz hook blocks `gh pr ready` and approvals until the quiz
> is passed for the PR's current head commit). Rules switch a PR to hard by
> size, paths, labels or base branch. With no config file it is soft.

1. **Detect the current state.** Look, don't assume:
   - `~/.claude/pr-quiz.json` and this repo's `.claude/pr-quiz.json`: whether
     each exists, and its `mode`, `rules` and `allow_skip_in_hard`;
   - the running session: `printenv PR_QUIZ_MODE` (it overrides the base mode);
   - the effective config: `python3 <pr-quiz skill dir>/scripts/pr_quiz.py config`;
   - `command -v python3`: the hook and the resolver are Python scripts;
   - how the skills are installed: the hook loads only with the plugin install.
     For a `link-skills.sh` install, point the user at the README "Hooks"
     section ("pr-quiz hard gate") to add it to their own settings.

   Report the base mode, which rules can make a PR hard, and which file sets
   them. If the file exists, offer changes only; never replace it.

<!-- shared:relay-warnings -->
The user sees only what you write, not this script's stderr or text a hook
injects. Repeat every warning and error the script prints, word for word. Do
not summarize one away.
<!-- /shared:relay-warnings -->

2. **Offer it.** Show the example config from the skill's
   `assets/pr-quiz.example.json` and explain it in a few lines: soft by
   default, off for tiny PRs (20 changed lines or fewer), hard for 400+ changed
   lines, migrations or auth paths, or a `risk:high` label. Ask which rules to
   keep and whether to change the thresholds. Then ask how a skip works in
   hard mode, `allow_skip_in_hard`:
   - `false` (default): a skip needs a reason in the user's own words;
   - `true`: a skip needs no reason;
   - `"never"`: no skip at all, only a pass unblocks.

   Every skip is logged and listed by `session-retro`. Then ask an explicit
   question, for example: "Create `~/.claude/pr-quiz.json` from the example,
   soft by default with these hard rules and `allow_skip_in_hard: false`?"
   Offer the repo's `.claude/pr-quiz.json` instead for one repo only. To switch
   everything to hard later, the user sets `"mode": "hard"`, or runs
   `pr_quiz.py config --scope user --set-mode hard`.
3. **Confirm before writing.** Show the exact file content first. Write only
   after the user explicitly says yes. If the file exists, change only the
   keys the user asked for and keep the rest. No restart is needed: the hook
   and the skill read the config on every call.

### 3. Confirm, then write

Show a draft of anything you're about to write — the `.claude/jira.md` and
`.claude/sonar.md` contents, any CLAUDE.md additions — and let the user edit
before you write. Only `.claude/` config and CLAUDE.md are written — plus the
always-on address-review hook in `~/.claude/settings.json`, and only if the user
asked for it. `gitnexus setup` and `gitnexus analyze` run only after the user
says yes to each, as section "Code intelligence — GitNexus" describes. Credentials go to the shell profile / keychain by the user, never to the repo.

If `.claude/jira.md` or `.claude/sonar.md` already exists, update it in place
rather than clobbering user edits.

### 4. Done

Report what's configured and what's still outstanding (e.g. "acli not installed —
jira skill will error until you install it"). Give the user the one or two
commands they still need to run themselves (CLI installs, shell-profile exports,
`acli jira auth login`) — these can't be done for them.
