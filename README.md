# Krisztian's Claude Skills

My collection of [agent skills](https://docs.claude.com/en/docs/claude-code/skills)
for Claude Code — small, composable slash commands and behaviors I use day to day.

**How to use these skills:** [docs/usage.md](./docs/usage.md) shows, in diagrams,
which skill to start with, how a PR moves from idea to retro, what runs without
you asking (skill-to-skill calls and hooks), and a one-row-per-skill cheat sheet.

## Install

This repo is a Claude Code plugin and its own one-plugin marketplace
(`tkrisztian95`). Add the marketplace, then install the plugin:

```bash
# In Claude Code
/plugin marketplace add tkrisztian95/claude-skills
/plugin install tkrisztian95-skills@tkrisztian95
```

On Claude Code 2.1.275 or later, one command adds the marketplace and installs
the plugin:

```bash
/plugin install tkrisztian95-skills --marketplace tkrisztian95/claude-skills
```

The install is a cached copy pinned to the plugin's `version`. To get a newer
release, run `/plugin marketplace update tkrisztian95` (or turn on auto-update for
the marketplace in `/plugin`).

Then run `/tkrisztian95-skills-setup` once — it checks prerequisites (the CLIs
and env vars the skills need), wires up per-repo config (Jira site/routing,
PR-review attribution), and offers optional plan-first and PR-norms rules for
`~/.claude/CLAUDE.md`.

Or, for local development, clone the repo and load the plugin straight from the
working copy:

```bash
git clone https://github.com/tkrisztian95/claude-skills.git
cd claude-skills
export CLAUDE_CODE_PLUGIN_DIRS="$PWD"   # add to ~/.zshrc; or start with: claude --plugin-dir "$PWD"
./scripts/link-skills.sh               # links only the unshipped skills (personal/, in-progress/)
```

The plugin loads every shipped skill (as `/tkrisztian95-skills:<name>`) and the
hooks from your working copy. After an edit, run `/reload-plugins` in the session.
To test a worktree branch, start a session with `claude --plugin-dir <worktree>`;
a `--plugin-dir` copy replaces any other copy of the same plugin.

`link-skills.sh` symlinks skills into `~/.claude/skills`. By default it links only
the unshipped buckets, because a shipped skill that is both linked and loaded from
the plugin shows up twice. Options:

- `--all` links every skill, for when you don't load the plugin.
- `--unlink-shipped` removes the links to shipped skills.

It warns when a settings file still runs a hook script through a link it removed,
because a missing hook script can block tool calls. Run `./scripts/list-skills.sh`
to see every skill.

### Install modes and updates

| Mode | Loads in | Picks up changes | Use it when |
| --- | --- | --- | --- |
| Marketplace install | every session: any terminal, the desktop app, IDEs | after a version bump, on `/plugin marketplace update tkrisztian95` | you use the skills |
| Working copy (`CLAUDE_CODE_PLUGIN_DIRS` or `--plugin-dir`) | only sessions started from a shell that sets it | on `/reload-plugins` | you develop the skills |

**Both at once** (for maintainers): install from the marketplace, and also set
the working copy in your shell profile:

```bash
echo 'export CLAUDE_CODE_PLUGIN_DIRS="$HOME/path/to/claude-skills"' >> ~/.zshrc
```

Terminal sessions then run your working copy, which replaces the installed
plugin of the same name, while the desktop app and IDEs run the installed release.

**Which copy is loaded:** `/plugin` (Installed tab) or `claude plugin list`
shows the installed version. Start with `claude --debug` to see
`Plugin "tkrisztian95-skills" from --plugin-dir overrides installed version` in
the debug log when the working copy wins.

**Private repository or fork:** adding the marketplace clones it with the git
credentials already on your machine and never prompts. Over HTTPS your credential
helper applies (`gh auth login`, macOS Keychain); over SSH the key must work
without a passphrase prompt and the host must be in `known_hosts`. The
`owner/repo` shorthand tries SSH first; set `CLAUDE_CODE_PLUGIN_PREFER_HTTPS=1` to
always use HTTPS. Background auto-update authenticates differently (see
[Add a private marketplace](https://code.claude.com/docs/en/plugins/install.md#add-a-private-marketplace)
and the linked page on auto-update credentials); if it fails, run
`/plugin marketplace update tkrisztian95` by hand.

**Releasing (maintainers):** a marketplace install is pinned to `version` in
`.claude-plugin/plugin.json`. Bump it in every PR that changes what the plugin
ships (`skills/engineering/`, `skills/productivity/`, `hooks/`,
`.claude-plugin/`, the hook scripts `scripts/*.py`); `scripts/check-version-bump.sh`
fails CI when a PR forgets. After the merge, installed users run
`/plugin marketplace update tkrisztian95`.

## Skills

### Engineering

| Skill | What it does |
|-------|--------------|
| [ci-triage](./skills/engineering/ci-triage/SKILL.md) | Triage a red CI, nightly or end-to-end run: check whether code changed since the last green run, read the structured results (JUnit XML, JSON reporter file, `gh run view --log-failed`), group failures by root cause, re-run only the failing tests to separate flakes from real bugs, and write a classified report. For a confirmed bug it opens a draft PR with the smallest fix and a regression test. An all-flake run opens no PR. |
| [game-plan](./skills/engineering/game-plan/SKILL.md) | Break an end goal or a big task into small steps that each ship to main on their own and keep it releasable. Finds the tickets that already cover parts of the goal and checks them against the code, splits the problem on what gates each part (a sign-off, another team, a host fix, nothing), sweeps the neighbours that could break, and orders the steps so the ungated ones ship first, each behind the switch pattern the repo already uses. Guides you through lenses (history, gatekeeping, rollout, technical and product constraints, dependencies, data, size) and asks only the questions that change the work items. Adds a side track for gaps outside the goal, a failure plan per step and numbered decisions, then drafts tickets with their relations (created only on your yes), and a lane map of the path. Its plan file feeds `focus import-plan`, so a topic board tracks the path and shows only the next unblocked step. It asks whether to watch the ticket, PR and gate statuses so the map keeps itself current (a recurring watch pass in the session or a scheduled task, or `/game-plan watch <slug>` by hand). Then it asks how to start the work (background agents in worktrees, separate sessions, a mix, or one step at a time) and writes one shared handoff or one per step, with the gates where each must stop. |
| [init-agents](./skills/engineering/init-agents/SKILL.md) | Write a repo's agent guidance: one `AGENTS.md` with a plan-first base workflow (every change gets an approved plan, small commits, draft PRs, never-merge) and a thin `CLAUDE.md` that imports it. Opt-in modules: ADR workflow (creates the `docs/adrs` and `docs/diagrams` templates), OpenSpec workflow, issue-first, review skills, stack modules, AI usage record, path rules (`.claude/rules/` files, with nested `AGENTS.md` files rendered from them). Plans are approved in a dialog; with OpenSpec it offers to start OpenSpecUI so you review proposals in the browser. A refresh regenerates the template parts and keeps hand-written sections. |
| [kickoff](./skills/engineering/kickoff/SKILL.md) | Start a new project in a fixed order, one approved step at a time: a one-page project charter and CODEOWNERS, agent guidance through `init-agents`, the foundation architecture decisions as ADRs (each accepted by you), scaffold and CI, the first vertical slice, and optionally OpenSpec for features. No code before an accepted ADR; a rerun resumes where the repo left off. The reasons are in its [playbook](./skills/engineering/kickoff/references/playbook.md). |
| [open-pr](./skills/engineering/open-pr/SKILL.md) | Open a PR with `gh` as a draft by default (you mark it ready): rebase onto the base if behind (never merge it in), push, write title/body (summary, changes, a mermaid diagram for database / data-flow / state-machine changes, screenshot uploaded through the browser comment box when browser automation is available, monitoring and alerts, test plan) + attribution footer, lay out before/after screenshots and diagrams side by side in tables so the body stays short, and avoid bare `#N`/`@name` auto-link traps. Assigns the author and requests reviewers from config or CODEOWNERS (skipped on your own repo), and tracks each test-plan item that can only be checked after merge in its originating ticket (a new issue only when there is none, or the check is a bigger task blocked by this one). Preserves screenshots/checkboxes when editing an existing body. After opening, offers `self-review` and suggests a `/rename` when the session has no name or its name no longer fits the PR. |
| [pre-mortem](./skills/engineering/pre-mortem/SKILL.md) | Pre-release risk review: imagine the release already failed, brainstorm failure scenarios, score each (cause / fix / worth-it), output a go/no-go report. Works for any software release. |
| [second-opinion](./skills/engineering/second-opinion/SKILL.md) | Send a brief (summary + open decision points) to a separate model — Gemini (cloud, via the Gemini CLI) or Ollama (local) — for an independent second opinion, then relay its take. Gemini runs headless in plan mode from an empty temp dir; Ollama uses an installed local model and never pulls one. Never sends secrets or customer data, and asks before sending a work/private repo's brief to the cloud. Invoke with `/second-opinion [gemini\|ollama] [model]` or say "ask gemini" / "ask ollama". |
| [server-audit](./skills/engineering/server-audit/SKILL.md) | Read-only security audit of a Linux host (Raspberry Pi, homelab, VPS): a bundled collector gathers ports, firewall, effective SSH config, sudo/docker privilege, update coverage, services, containers and redacted compose secrets; findings are graded by real exposure into a timestamped report that diffs against the previous run. Applies fixes only on request, one at a time, with lockout safeguards. |
| [tkrisztian95-skills-setup](./skills/engineering/tkrisztian95-skills-setup/SKILL.md) | First-run setup: check prerequisites (CLIs, env vars) and wire up per-repo config (Jira site/routing, Sonar org/project map, PR-review attribution) for the installed skills, and offer optional plan-first (with monitoring and alerts) and PR-norms rules for `~/.claude/CLAUDE.md`. Run once after install. |
| [sonar-gate](./skills/engineering/sonar-gate/SKILL.md) | Make a PR pass its SonarCloud/SonarQube quality gate: ask `sonar quality-gate status` what fails, then fix only those dimensions (issues, then duplications, then coverage), one verified commit per batch. For listing issues or fixing one by key, use Sonar's official `sonarqube` plugin. |

### Productivity

| Skill | What it does |
|-------|--------------|
| [address-review](./skills/productivity/address-review/SKILL.md) | Address review feedback on your PR with evidence: probe each claim (reproduce it and try to disprove it), fix with red→green plus an inverse check, move pre-existing issues to a follow-up unless the PR needs the fix. Reacts 👀 on each comment when it starts work on it, and requests review again from a reviewer whose threads are all settled, after your OK. Keeps a per-PR ledger; an optional PreToolUse hook blocks thread replies/resolves until the ledger holds the evidence. Shows every reply as one batch and posts only after you name the action. |
| [focus](./skills/productivity/focus/SKILL.md) | Keep track of what you are working on: one private Claude artifact board per topic (a project or problem domain) with its goal, in/out of scope, every linked PR across repos (checks, review decision, open threads, address-review ledger progress), "Needs you, in suggested order" and "Waiting on others" cards, a topic tree of what branched off and what needs follow-up, the sessions on it and a drift log. Topics are grouped into buckets by folder, so work and personal never mix. Sessions on a topic's branch join it and update its board; opt-in hooks (`TKRISZTIAN95_FOCUS=1`) give hints in untracked sessions and warn on every off-topic prompt. |
| [github-image-upload](./skills/productivity/github-image-upload/SKILL.md) | Attach an image, screenshot, GIF or short video to a GitHub PR, issue or comment, which `gh` cannot do: upload it through the web comment box with browser automation, copy the `user-attachments` URL, clear the box without posting, then put the URL in the description (editing only the image section) or in a comment or review reply posted through `gh` after your OK. Checks the image for secrets first, never invents a URL, and checks that the image renders. Crops with a bundled script (ImageMagick, or CoreGraphics on macOS) instead of an improvised one. |
| [handoff](./skills/productivity/handoff/SKILL.md) | Hand unfinished work to an independent agent or a fresh session that cannot see this conversation. Writes one self-contained file per ticket or task to `~/.claude/handoffs/<repo>/<ticket>.md` (outside the repo; `CLAUDE_HANDOFF_DIR` moves it): worktree and branch, identity check, state, exact steps, decisions already made, what not to do now, finish checks and where to stop. Then either replies with only one kickoff line per handoff to paste into the agents view (manual), or starts one named background session per handoff with `claude --bg`, confirms it in `claude agents` and gives the attach command (automatic; checks first that the skills the agent needs can load in a background session). Searches the tracker for an existing ticket when the work has none. Suggests an `CLOSE ME - ... (now in <repo>)` name for this session when all of its work moves. Flags files that two parallel handoffs both touch, and uncommitted work a new worktree cannot see. Pushes, posts and moves nothing; starts sessions only in automatic mode, which you pick. |
| [jira](./skills/productivity/jira/SKILL.md) | Create/edit/comment/transition/search Jira work items via the `acli` CLI, with an ADF rich-text reference. Org-agnostic — reads site/project from config. |
| [linear](./skills/productivity/linear/SKILL.md) | Create/update/comment/move/search Linear issues through the Linear MCP server. Searches for a duplicate first, supplies a What / Why / Acceptance Criteria body (Linear's own templates are not applied to API-made issues), uses only labels and statuses that exist, and writes only after you approve the draft. Org-agnostic — reads team routing from `.claude/linear.md`. |
| [pickup](./skills/productivity/pickup/SKILL.md) | Start work on an existing ticket (Jira, Linear, GitHub issue). Reads it with its comments, relations and linked PRs, checks that it is still open work (not done, blocked, taken or already on a branch), reproduces the bug or confirms the gap in the code, sizes it, then shows one plan and stops. After your yes: worktree and branch, ticket to its started state, session name, build, draft PR. No code before the yes; never merges. For a new project use `kickoff`, for a goal bigger than one PR `game-plan`. |
| [post-merge](./skills/productivity/post-merge/SKILL.md) | Close out one PR after it merged: a read-only scanner confirms GitHub reports it merged and detects what is left. Then it fast-forwards the base, removes the PR's worktree only when it holds no uncommitted work, deletes the local branch only when every commit is in the PR, and asks before each outward step: deleting the remote head branch, moving the linked ticket to Done (through the Jira or Linear skill, or `gh issue close`), and tracking each unticked post-merge test-plan item that links no ticket (added to the originating ticket, or a new issue). Suggests `/plugin marketplace update <name>` when the repo is a plugin marketplace you installed. "merged, what now?" only gets the list. Never merges or force-pushes. |
| [pr-ask-review](./skills/productivity/pr-ask-review/SKILL.md) | Write the Slack message that asks for review of a batch of PRs: a stack, a stack plus standalone PRs, or one PR around one topic. A read-only scanner collects the PRs this session linked, proposes PRs from related sessions (same branch, ticket, shared PR or focus topic), completes every stack by base/head chain and reads each PR with `gh`. The message leads with what the batch is for and why it is in this order, lists the stack bottom-up and the standalone PRs apart, one line each (link, ticket, what changes), and keeps your opener word for word. Flags drafts, merged PRs and overlapping files; prints the text to paste and posts to Slack only when you name the channel and say "post". |
| [pr-findings](./skills/productivity/pr-findings/SKILL.md) | The finding engine behind `self-review` and `pr-review`; also runs on its own for any PR, yours or someone else's. A fan-out of parallel read-only review agents (each lens loading the relevant skills, including diagram, UI input-validation, history, CLAUDE.md-compliance, performance, architecture, refactoring-value and doc-drift lenses, and an always-on proof lens that checks the PR shows the change works: tests passing on head, a test plan that was run, before/after screenshots for any UI code change), re-checks each serious finding with a separate checker agent, scores it 0–100 for confidence, and reports the merged findings in chat (80 and up by default, `all` for 50–79), plus what is already on the PR: merge conflicts with the base (and the files they are in), bot comments, check-run annotations (a SonarCloud gate that passed but still lists new issues) and unresolved threads. Cross-checks the other open PRs: the ones it is stacked on or under, shares a ticket with, conflicts with (a trial merge of the two heads) or clashes with (one changes code the other uses), and the merge order they imply. Checks that the ticket's status fits the PR (a ticket still in Backlog behind an open PR, or a canceled one). Rates the PR's impact, low to critical: technical (callers reached, stored data, money and auth paths, rollback, flags, what to watch) and business (who is affected, what they notice, follow-up work). Then offers to verify the lower-confidence findings with agents that run a probe (a failing test or script) in a throwaway worktree. Report only: posts nothing. |
| [pr-quiz](./skills/productivity/pr-quiz/SKILL.md) | Check that you understand a PR before you mark it ready or approve it: a "3 truths and 1 lie" quiz built from the diff, the PR body, the linked ticket, the review threads and the session's decisions. Each round focuses on one change and asks about its behaviour, scope and risk, decisions, and verification; lies start as clear mistakes and get closer only after right picks. Each statement points to the file and function to read, the lie's position is sealed by a script so it never shows before you pick, and a read-only subagent verifies every statement before you see it. The reveal teaches: why each statement is true or false, the evidence, and a takeaway; a wrong pick is named as yours and brings a follow-up on the same change at the same level. A per-repo gate (off / soft / hard, with rules on size, paths and labels) offers or requires it; results go to a local log that `session-retro` reads. Never posted. |
| [pr-review](./skills/productivity/pr-review/SKILL.md) | Review someone else's PR and follow through: shows findings and draft comments for approval before posting anything (drafts only from findings `pr-findings` re-checked at confidence 80 or more), attribution, tracking threads until merge, watching for replies/commits, handling unticked description tasks. Surfaces what bots and reviewers already flagged (a SonarCloud gate that passed with new issues, CodeRabbit/Copilot threads) without re-posting it. Shows related open PRs (stack, conflicts, clashing changes) and the merge order, and re-checks them on later visits. Shows when the PR's ticket is done, canceled or behind, and never moves it. Shows the PR's technical and business impact. For findings under 80, lets you verify them with agents that run a probe in a throwaway worktree (a test, the repo's test harness or a local dev server, depending on the finding), or approve without digging deeper. On an approval after fixes, adds a 👍 to the author's thank-you or fix-summary comment as a read marker. Asks for a schema diagram on DB changes and a mermaid chart on data-flow changes; checks UI input validation. |
| [recap](./skills/productivity/recap/SKILL.md) | Recap one Claude Code session, this one or a past one found by id, title words or "yesterday": what it was about, what got done (commits, PRs, pushes), what is still open (an unanswered question, a needs-input marker, deferred "later" items), the next step, and the command to resume it. Reads the local transcripts with a standard-library scanner, says whether the session is still running, and changes nothing. |
| [rename-suggest](./skills/productivity/rename-suggest/SKILL.md) | Name the session in a fixed format per kind so parallel sessions stay apart: your own work `[bucket] <Project> - <TICKET> <task> (<phase>, <status>)`, with an optional `[work]` / `[personal]` tag (`TKRISZTIAN95_RENAME_BUCKET=1`, or `short` for `[w]` / `[p]`) when the repo's folder matches a bucket in `~/.claude/focus/config.json`, e.g. `shop-api - ABC-123 fix login redirect (self-review, draft PR #42)` or `shop-api - ABC-690 agent access gate (planning, no PR)`, where the phase says what the session does now (planning, implementing, testing, debugging, self-review, fixing review, fixing CI, rebasing), and a session that goes on after its PR keeps it (`draft PR #45, after #42`); someone else's PR `shop-api - review ABC-77 cart totals (approved alice's PR #88)`; no PR planned `shop-api - slow checkout (investigating)`; a planning session that only plans and publishes a map stands out as `shop-api - game plan ABC-300 checkout redesign (plan published)`; a session in the wrong place, or whose work was handed off, as `CLOSE ME - ABC-123 fix login redirect (now in web-app)`. Reads the project, ticket key, PR status (no PR, draft, in review, merged, closed) and your own review state from git and `gh`; you only give the task words. Suggests the `/rename` line, or applies the name when you ask. A hook (on by default) suggests it when a branch starts, a PR is opened, marked ready, merged or closed, you check out someone else's PR or submit a review, `game-plan` starts, a planning session publishes its map, or the work changes phase (plan mode on or off, `self-review`, `address-review`, `ci-triage`, a brainstorming or debugging skill). |
| [self-review](./skills/productivity/self-review/SKILL.md) | Harden your own PR, usually a fresh draft, before a human reviews it: runs `pr-findings` on it, then offers to verify the lower-confidence findings, to fix the shown ones on your branch (red before, green after, ask before pushing), to rebase onto the base and resolve merge conflicts when the PR has them, or to move a ticket whose status is out of date, and to run again on the new commits; after 2–3 rounds it recommends a `second-opinion` from another model. `open-pr` offers it after opening a draft, and `address-review` offers a re-run after each round of fixes. Posts nothing. |
| [session-retro](./skills/productivity/session-retro/SKILL.md) | Run a retrospective on your last N days of Claude Code sessions from the local transcripts: scores your interactions 1–5 on an 8-dimension rubric with evidence (consent on outward actions, steering, verification, loop closure, and more), finds what slipped, lists learnings, proposes fixes (memory, rules, hooks, skills), and tracks the trend across retros. Also scores every skill you use (typed vs loaded on its own, friction after it loads, prompts that should have loaded it, installed skills you never use) with a keep / fix description / fix steps / unused verdict; `/session-retro skills` runs only that. Report stays local. |
| [wrap](./skills/productivity/wrap/SKILL.md) | End-of-day finish-line sweep: a read-only scanner reports your open PRs (stale drafts, conflicts, failing checks, unresolved threads, approved but unmerged), unpushed/behind branches, worktrees whose PR merged or closed, uncommitted work and stashes, and merged PRs whose test plan has unticked post-merge items not tracked in any ticket; Claude adds the session's untracked "later"/handoff items, today's other sessions that are still running or wait on your answer (through `recap`), and, if a Linear/Jira tool is present, merged-PR tickets not done. Proposes one action each and applies only the ones you pick. |

## Attribution footer

Skills that write a PR body or post a comment under your account (`open-pr`,
`ci-triage`, `pr-review`, `address-review`, `post-merge`, `wrap`,
`github-image-upload`) end it with an attribution footer. By default it is:

```
🤖 Generated with [Claude Code](https://claude.com/claude-code)
```

The footer text comes from Claude Code's own `attribution.pr` setting, so the
skills and Claude Code's built-in PR descriptions always agree. Set it in
`~/.claude/settings.json` (all repos), `.claude/settings.json` (one repo,
shared) or `.claude/settings.local.json` (one repo, just you):

```json
{ "attribution": { "pr": "Drafted with Claude Code" } }
```

An empty string (`"pr": ""`) turns the footer off everywhere. A short reply
that only confirms a review fix ("Fixed in commit `<sha>`") never has a footer.

## Hooks

### Consent gate (opt-in)

A `PreToolUse` hook that stops Claude from taking a high-impact outward action
under your name on implicit consent. A bare "ok", "do it", "retry" or "do as
suggested" is not enough to merge, approve, post, cancel or deploy.

It blocks the tool call unless one of these is true:

- your latest typed message names the action with an explicit verb ("merge it",
  "post the review", "open a PR", "move PROJ-1 to Done");
- your latest message says yes to a question in Claude's previous message that
  named the action (Claude: "Post this review?", you: "yes");
- your latest message is a reply that Claude's previous message quoted and
  defined as naming the action (Claude: `"post" posts the replies only, "post
  all" also resolves`, you: "post all" covers the resolve, "post" does not).

An answer you pick or type in Claude's question dialog counts like a typed
message, with the question as Claude's message: "Approve the stg deploy now?"
answered "Yes" or "Yes, approve it" passes. A "Not yet" there, or a dismissed
dialog, blocks, even after an earlier typed "approve it". With several
questions in one dialog, a "No" to any question that asks about the action
blocks it, whatever the other answers say. A no-option that repeats the verb
("Not yet, merge after CI") blocks too. A message you send while Claude is working
counts as your latest typed message too.

A question is not consent. A typed sentence that ends with `?`, or starts
with can, could, should, would, shall, is, are, do, does, did, how, what, why,
when, where or which, names nothing: "can we close the issue?" does not let
`gh issue close` through, and neither does "could you merge PR 3?" (Claude asks
back, and your "yes" passes). Other sentences in the same message still count:
"can we close it? yes close it" passes, and so does a tag question like "close
the issue, ok?" or a condition like "when CI is green, merge it". An either/or
question ("close it, or leave it open?") blocks. Answers in the question dialog
are never treated as questions.

A bulk status change needs a scope. When your message asks to move, close or
set the status of tickets in bulk ("move tickets to done if they are merged")
and names no ticket id (`ABC-123`), `#N`, tracker URL or single project ("the
Payments project"), an MCP call that sets an issue's state is blocked, and
Claude is told to list the tickets it would move (id, project, current and new
status) and ask you first.

On a block, Claude is told to show you the exact draft and ask with an explicit
verb.

**Gated:** `gh pr merge|review|comment|create|ready|close`,
`gh issue create|comment|close`, `gh release create`, `gh api` writes
(`-X POST|PATCH|PUT|DELETE`, `-f`/`-F` fields, which make `gh api` send a POST,
and GraphQL mutations), `acli … create|edit|transition|comment`, `vercel`
deploys, `npm publish`, `npm run deploy*`, `curl` writes to a non-local host,
and MCP tools whose names contain save, create, update, delete, send, post,
merge, submit, resolve, publish, share or mark. **Never gated:** `git push`,
`gh pr edit`, reads, local files, and Claude in Chrome's `tabs_*` tools, which
only open, close or switch a tab on your machine.

It is off by default. It needs Python 3 (`python3`, `python` or `py`).

**Enable** it by setting the env var in `~/.claude/settings.json` (or in a
project's `.claude/settings.local.json` for one repo only), then start a new
session:

```json
{
  "env": {
    "TKRISZTIAN95_CONSENT_GATE": "1"
  }
}
```

`/tkrisztian95-skills-setup` offers to do this for you and asks before it
writes. `export TKRISZTIAN95_CONSENT_GATE=1` before `claude` turns it on for
that shell only.

**Disable** it by removing the key, or setting it to any value other than `1`,
and start a new session.

The hook ships in [`hooks/hooks.json`](./hooks/hooks.json) and runs
[`scripts/consent-gate.py`](./scripts/consent-gate.py). Claude Code loads it
only for a plugin install. With a `link-skills.sh` symlink install, copy the
two `PreToolUse` entries from `hooks/hooks.json` into the `hooks` of your own
`settings.json`, with `${CLAUDE_PLUGIN_ROOT}` replaced by the path of your clone.

A `gh api` call that only adds a 👀 reaction passes without consent:
`address-review` reacts 👀 on each review comment as it starts work on it, and a
reaction carries no text and can be removed. Any other reaction, or a 👀 sent
with another write, is still gated.

It is a guard against implicit consent, not a sandbox. It reads only the
commands and tools listed above, and a call that reaches an API another way is
not gated. If the gate cannot read its input or the transcript, it allows the
call, so a broken gate never blocks your session.

**Words it missed.** When you approve an action in words the gate's verb lists
do not hold ("file the ticket" for a ticket save), it blocks and Claude has to
ask again. `python3 scripts/gate_misses.py` reads your local transcripts, finds
the blocks that the same tool or command got past within your next 3 messages
(so you did approve them), and lists the action verbs of your blocked message
that the action's list misses, with counts and examples. It changes nothing:
read the examples before adding a word to `SYNONYMS` or the verb lists in
`consent-gate.py`, because a word that also appears in requests that are not
approvals would let those through. The output quotes your own messages, so keep
it on your machine.

### pr-quiz hard gate

The enforcement side of the `pr-quiz` skill. When a PR's effective quiz mode is
`hard`, this `PreToolUse` hook blocks marking the PR ready for review and
approving it until the quiz is passed for the PR's current head commit. A new
push needs a new pass. In `soft` and `off` mode it never blocks.

**Gated:** `gh pr ready` (not `--undo`), `gh pr review --approve` / `-a`,
`gh api graphql` with `markPullRequestReadyForReview` or an `APPROVE`
`addPullRequestReview` / `submitPullRequestReview`, `gh api
repos/O/R/pulls/N/reviews` with `event=APPROVE`, and these GitHub MCP server
tools under any server name: `pull_request_review_write` (create or
submit_pending with `APPROVE`), `create_pull_request_review`,
`create_and_submit_pull_request_review`, `submit_pending_pull_request_review`
(`APPROVE`), and `update_pull_request` with `draft: false`. Other MCP servers
and the GitHub web UI are not gated.

On a block, Claude is told to run `/pr-quiz` for that PR first, with the mode
and the rules that made it hard, for example
`hard: 612 changed lines ≥ 400`.

**When it runs.** The mode comes from the pr-quiz config: `~/.claude/pr-quiz.json`,
then `<repo>/.claude/pr-quiz.json`, then `PR_QUIZ_MODE=off|soft|hard`, with
size, path, label and base-branch rules on top. The skill's resolver,
`skills/productivity/pr-quiz/scripts/pr_quiz.py`, owns those rules; the hook
only asks it for `status`. Until some config can make the mode hard
(`PR_QUIZ_MODE=hard`, or a config file that mentions `hard`), the hook does
nothing and makes no `gh` call. Start from the shipped example in
`skills/productivity/pr-quiz/assets/pr-quiz.example.json`: soft by default,
hard for large or risky PRs. `/tkrisztian95-skills-setup` offers to create it.

**Skipping in hard mode** is set by `allow_skip_in_hard` in the same config:
`false` (default) allows a skip only with a reason in your own words, `true`
allows it without one, and `"never"` turns skipping off, so only a pass
unblocks. A skip is never silent: `/pr-quiz` writes it to the quiz log
(`~/.claude/retros/quiz.jsonl`) with the reason, and `session-retro` lists every
hard-mode skip.

**Failure.** If the resolver is missing, `gh` fails, there is no network or an
answer cannot be parsed, the hook allows the call. Claude Code then shows a
hook-error notice whose first line is
`pr-quiz gate: <reason>, gate is OFF for this call`. The hook never blocks on
its own error. It needs Python 3 (`python3`, `python` or `py`).

The hook ships in [`hooks/hooks.json`](./hooks/hooks.json) and runs
[`scripts/pr-quiz-gate.py`](./scripts/pr-quiz-gate.py). As with the consent
gate, a `link-skills.sh` symlink install must copy the two pr-quiz entries
from `hooks/hooks.json` into its own `settings.json`. To check that it is
live, look for it in `/hooks`. Then, in a repo with `PR_QUIZ_MODE=hard`, ask
Claude to run `gh pr ready` on an unquizzed draft PR: it must be blocked.

### Readiness gate (on by default)

A `PreToolUse` hook that stops Claude from marking a PR ready for review, or
approving it, over open items you have not seen. Before the call it reads the
PR and lists:

- unticked checkboxes (`- [ ]`) in the PR body that are neither a post-merge
  item ("after deploy", "post-merge", "once merged", "in prod", or any box
  under a heading that says so) nor linked to a ticket (an issue or tracker
  URL, `#N`, `owner/repo#N`, or an id like `ABC-123`). Boxes in code fences
  and HTML comments don't count;
- CI checks that `gh pr checks` reports as failing, cancelled or pending.

If either list is non-empty, the call is blocked, and Claude is told to show
you the list and ask. It passes when your latest message names the action with
an override word ("mark ready anyway", "approve it regardless", "ignore the
lint failure and approve"), or says yes to Claude's question that did ("CI is
pending. Mark PR 12 ready anyway?", you: "yes"). A plain "mark it ready" or a
question is not an override.

**Gated:** the same calls as the pr-quiz gate: `gh pr ready` (not `--undo`),
`gh pr review --approve`, the GraphQL and REST forms, and the GitHub MCP
server's approving review tools and `update_pull_request` with `draft: false`.

It is on by default. **Disable** it with `TKRISZTIAN95_READY_GATE=0` in `env`
of `~/.claude/settings.json`. It needs Python 3 (`python3`, `python` or `py`) and `gh`.

**Failure.** The gate never blocks on its own error. If `gh` is missing or
fails, there is no network or an answer cannot be parsed, it allows the call,
and Claude Code shows a hook-error notice whose first line is
`ready gate: <reason>, gate is OFF for this call`. If only one of the two
checks fails, the other still runs, and a block names what was not checked. A
missing script shows `ready gate: script not found at <path>, gate is OFF for
this call`.

The hook ships in [`hooks/hooks.json`](./hooks/hooks.json) and runs
[`scripts/ready-gate.py`](./scripts/ready-gate.py), which reuses the parsers
of the pr-quiz and consent gates. A `link-skills.sh` symlink install must copy
its two `PreToolUse` entries into its own `settings.json`, as for the gates
above.

### Ticket start (on by default)

A `PostToolUse` hook for one failure: a ticket is created in a session, work
on it starts in that same session, and the ticket stays in Backlog until
someone notices. Trackers that move a ticket on PR open only do so for repos
connected to them, and only once the PR exists.

- It remembers every ticket the session creates, and its state: an MCP tool
  whose name says issue, ticket or work item (create, or save without an id),
  or `acli jira workitem create`, `jira issue create`, `gh issue create`,
  `glab issue create`, `linear issue create`. The key comes from the tool's
  response (`ABC-123`, or `owner/repo#N` for GitHub).
- It notes when one is moved: an update or transition with a state, or
  `acli jira workitem transition`, `jira issue move`, `linear issue update`.
- When work starts while a ticket is still not started (`git checkout -b`,
  `git switch -c`, `git worktree add`, `git commit`, `gh pr create`,
  `glab mr create`, the `EnterWorktree` tool, or an MCP `create_pull_request`),
  and the branch, commit message, PR title or worktree name names the key, it
  tells Claude to read the ticket's live state, move it to In Progress without
  asking, assign it if nobody owns it, and say so in one line. With exactly one
  pending ticket and no key named, it asks Claude to judge. Each ticket gets
  one hint.
- With the consent gate on, that one move (state and assignee only, on the
  ticket the hook named, never to Done or Canceled) passes without you naming
  it. Any other ticket write still needs your words.

State is one file per session in `~/.claude/ticket-start/` (or
`$TICKET_START_DIR`), deleted after 14 days. It needs Python 3 (`python3`, `python` or `py`).

It is on by default because it only adds context. **Disable** it with
`TKRISZTIAN95_TICKET_START=0` in `env` of `~/.claude/settings.json`.

**Failure.** The hook never blocks. An error shows
`ticket-start hook: <reason>, hint is OFF for this call`; a missing script
shows `ticket-start hook: script not found at <path>, hint is OFF`. A ticket
it missed (a tracker it does not recognize, work in another session) still
shows up in `/wrap` under ticket drift.

The hook ships in [`hooks/hooks.json`](./hooks/hooks.json) and runs
[`scripts/ticket-start.py`](./scripts/ticket-start.py). A `link-skills.sh`
symlink install must copy its three `PostToolUse` entries into its own
`settings.json`, as for the gates above.

### Rename suggest (on by default)

A `PostToolUse` hook for one failure: several sessions run in parallel, and
their names (an automatic title, or one set hours ago) no longer say which
holds which ticket or how far it got.

When a branch or worktree starts, or a PR is opened, marked ready, merged or
closed (`gh pr`, `glab mr`, or an MCP `create_pull_request`,
`update_pull_request`, `merge_pull_request`), it asks Claude to end its reply
with one line you can copy:

```
/rename [bucket] <Project> - <TICKET> <task> (<phase>, <status>)
```

`[bucket]` is optional and off by default. With
`TKRISZTIAN95_RENAME_BUCKET=1` in `env` of `~/.claude/settings.json` it is
`[work]`, `[personal]` or another bucket name (`short` gives `[w]`, `[p]`,
the shortest prefix no other bucket shares), from the path rules in
`~/.claude/focus/config.json` (the `focus` skill's file); no file or no
matching folder means no tag.

Phase is what the session does now, usually `planning`, `implementing`,
`testing`, `debugging`, `self-review`, `fixing review`, `fixing CI` or
`rebasing`; Claude picks it from the conversation, and leaves it out once the
PR is merged or closed. Status is `no PR`, `draft PR #N`, `PR #N in review`,
`PR #N merged` or `PR #N closed`. A session that goes on after its PR keeps it:
a new branch after the merge gives `(<phase>, no PR, after #42)`, the next PR
`(<phase>, draft PR #45, after #42)`. A phase change also gets a line: plan mode
on (`planning`) or off (`implementing`), or the Skill tool loading
`self-review`, `address-review` (`fixing review`), `ci-triage` (`fixing CI`),
`brainstorming` or `writing-plans` (`planning`), `systematic-debugging` or
`diagnosing-bugs` (`debugging`). When you submit a review of someone else's PR
(`gh pr review N --approve`, `--request-changes` or `--comment`, or an MCP
review tool), the line is `/rename <Project> - review <TICKET> <task>
(<review status>)`, with `approved alice's PR #N`, `changes requested on
alice's PR #N` or `commented on alice's PR #N`. Asking for a review of a linked PR
(`/pr-review <link>`, or "review <link>") gives `(alice's PR #N)` right away, or
`(reviewing PR #N)` when GitHub does not answer. Checking out someone else's PR
(a branch from it, or the `git worktree add --detach` the review skills run)
gives the same line with `(alice's PR #N)`, never `(no PR)`. A planning session gets
`/rename <Project> - game plan <TICKET> <goal> (<plan status>)` so it stands
out from the work sessions: `(planning)` when the Skill tool loads
`game-plan`, `(plan published)` when a session with a plan name publishes an
artifact (MCP `publish_version` or `publish_files`). Say "wrong session", "wrong
repo" or "I'm in the wrong place" and it gets
`/rename CLOSE ME - <TICKET> <task> (now in <repo>)`, with the word in front so
you see in the session list which one to leave. Work you start in another repo
(`cd <other repo> && git worktree add ...`) is named after that repo. Say yes and Claude runs the `rename-suggest` skill's `apply`,
which writes the name the way `/rename` does. It stays quiet when the name
already ends with that status or names that phase. On a new branch it stays quiet when the name
already follows the format and its PR is still open. It needs Python 3 (`python3`, `python` or `py`) and `git`.

It is on by default because it only adds context. **Disable** it with
`TKRISZTIAN95_RENAME_SUGGEST=0` in `env` of `~/.claude/settings.json`.

**Failure.** The hook never blocks. An error shows
`rename-suggest hook: <reason>, hint is OFF for this call`; a missing script
shows `rename-suggest hook: script not found at <path>, hint is OFF`. Run
`/rename-suggest` to get the name at any time.

The hook ships in [`hooks/hooks.json`](./hooks/hooks.json) and runs
[`rename_suggest.py`](./skills/productivity/rename-suggest/scripts/rename_suggest.py).
A `link-skills.sh` symlink install must copy its three `PostToolUse` entries
into its own `settings.json`, as for the gates above.

### Wrong-folder check (on by default)

Two hooks for one failure: a session started in one repo is used to work on a
ticket, PR or branch of another. Claude Code files the transcript and
the per-project memory by the working folder, so that work is filed under the
wrong project, and `/recap`, `session-retro` and memory miss it.

**On your prompt** (`UserPromptSubmit`, only warns). When it names a GitHub PR, issue or repo URL
(`https://github.com/OWNER/REPO/...`) or a cross-ref (`OWNER/REPO#N`) that
matches none of the current folder's GitHub remotes, it asks Claude to warn you
once, in one line, and to suggest starting the session in a checkout of that
repo or a worktree of it. Claude then goes on with the request unless you want
to switch. Each foreign repo is warned about once per session. There is no
warning when the folder is not a git repo, has no GitHub remote, or when the
named repo is one of its remotes (`origin`, or `upstream` in a fork).

A ticket key alone (`ABC-123`) says nothing about the repo, so that part is
opt-in: list each bucket's ticket prefixes in `~/.claude/focus/config.json` (the
`focus` skill's file), and a prompt that names a ticket of another bucket is
warned about too, once per session:

```json
{"buckets": [
  {"name": "work", "paths": ["~/code/work"], "tickets": ["ABC"]},
  {"name": "personal", "paths": ["~/code/personal"]}
]}
```

**On a command** (`PreToolUse` on Bash, stops once). Claude is stopped before it
starts work in another repo: `git checkout -b`, `git switch -c`,
`git worktree add` or `git commit`, after a `cd` or with `git -C`. It must tell
you and ask: hand the work to a session in that repo, or go on here. The same
command passes once you have typed a message or answered a question after the
stop, and that repo is not stopped again in this session. Reading another repo
(`git status`, `git worktree add --detach`) is never stopped. Neither is another
worktree or clone of the same repo, a repo inside the session's folder, or a repo
without a remote. It reads the folder from the command text, so it misses one
that only the shell knows (`cd "$(some-command)"`).

State is one file per session in `~/.claude/cwd-check/` (or `$CWD_CHECK_DIR`),
deleted after 14 days. It needs Python 3 (`python3`, `python` or `py`) and `git`.

It is on by default: the warning only adds context, and the stop needs one answer
from you. **Disable** both with `TKRISZTIAN95_CWD_CHECK=0` in `env` of
`~/.claude/settings.json`.

**Failure.** An error never blocks. It shows
`cwd check: <reason>, check is OFF for this call`; a missing script shows
`cwd check: script not found at <path>, check is OFF for this call`.

The hook ships in [`hooks/hooks.json`](./hooks/hooks.json) and runs
[`scripts/cwd-check.py`](./scripts/cwd-check.py). A `link-skills.sh` symlink
install must copy its `UserPromptSubmit` and `PreToolUse` entries into its own `settings.json`,
as for the gates above.

### Focus hints (opt-in)

The hook side of the `focus` skill: four hooks that keep each session tied to
its topic board.

- **`SessionStart`** names the session's topic and board, or says the session
  is untracked and lists the bucket's topics. It also warns when another
  session was active in the same checkout within the last `live_minutes`
  (default 30), and suggests a worktree.
- **`UserPromptSubmit`** restates the topic's goal and scope on every prompt,
  so Claude can warn when a request drifts off-topic, and suggests a fresh
  session after many prompts or drifts. In an untracked session it asks Claude
  to suggest `/focus join` or `/focus new`.
- **`PostToolUse`** (Bash) reacts to `gh pr create|merge|ready|review|comment`,
  `git push`, thread replies and new branches: it asks to link a new PR or
  branch to the topic, or to refresh the board. It counts a command only when
  `git` or `gh` starts a command segment, so the same words in a heredoc, a
  quoted string or another program's arguments don't count. It ignores
  `--help`, `-h`, `--dry-run`, `-n`, branch-deleting pushes and interrupted
  commands. A second `PostToolUse` entry
  does the same for the GitHub MCP server's PR tools (`create_pull_request`,
  `merge_pull_request`, `update_pull_request`, `update_pull_request_branch`,
  `pull_request_review_write`, the `*_pull_request_review` tools and
  `add_reply_to_pull_request_comment`, under any server name). Other MCP
  servers name their tools differently and get no hint.
- **`Stop`** reads Claude's replies in the turn. A `⚠ Drift: this looks like …`
  line adds one to the session's drift count and logs the subject. Marker
  lines (`↳ Follow-up:`, `⑂ Branch:`, `⏸ Parked:`, `⏳ Waiting:`, `✓ Done:`) add or close
  items on the topic tree. No command and no permission prompt.

How much shows depends on `hints` in `~/.claude/focus/config.json`: `all`
(default) shows a status line on every prompt, `start` only at session start,
and `off` shows nothing and only adds context.

It is off by default. **Enable** it with `TKRISZTIAN95_FOCUS=1` in `env` of
`~/.claude/settings.json` (or a project's `.claude/settings.local.json`), then
start a new session. It needs Python 3 (`python3`, `python` or `py`) and `git`.

**Failure.** The hooks never block. A broken config or registry shows
`focus hook: <reason>, hints are OFF for this call`. A missing script shows
`focus hook: script not found at <path>, hints are OFF`.

The hooks ship in [`hooks/hooks.json`](./hooks/hooks.json) and run
[`skills/productivity/focus/scripts/focus.py`](./skills/productivity/focus/scripts/focus.py).
A `link-skills.sh` symlink install must copy the four focus entries into its
own `settings.json`, as for the gates above.

## Recommended companions

These pair well with this plugin, but are not bundled with it.

- **[mattpocock/skills](https://github.com/mattpocock/skills)**: Matt Pocock's
  `mattpocock-skills` plugin. Use its `grilling` skill (and the `/grill-me`
  command that starts it) to get interviewed about a plan or design until every
  branch of the decision tree is resolved. This plugin no longer ships its own
  copy. Install:

  ```bash
  claude plugin install mattpocock-skills@claude-plugins-official
  ```

## Repo layout

```
.claude-plugin/plugin.json   # plugin manifest — lists every shipped skill
.claude-plugin/marketplace.json # one-plugin marketplace pointing at this repo
skills/<bucket>/<skill>/      # one folder per skill, each with a SKILL.md
hooks/hooks.json              # plugin hooks (consent, pr-quiz and readiness gates, ticket start, wrong-folder check, focus hints)
docs/usage.md                 # usage guide: entry points, PR lifecycle, hooks, cheat sheet
scripts/consent-gate.py       # the consent gate, with test_consent_gate.py
scripts/gate_misses.py        # approval words the consent gate missed, from local transcripts (proposals only)
scripts/lib/bm25.py           # shared BM25 ranker and TF-IDF grouping; skills keep identical copies
scripts/link-skills.sh        # symlink unshipped skills into ~/.claude/skills (--all: every skill)
scripts/list-skills.sh        # list all skills in the repo
scripts/check-*.sh            # repo checks CI runs (manifest, version bump, shared blocks, ruff pin)
.pre-commit-config.yaml       # ruff check + format before each commit, same version as CI
```

To catch Python lint and format slips before CI, install the git hook once
per clone: `pre-commit install --allow-missing-config` (or the same with
`uvx pre-commit`). It runs the same pinned ruff and `ruff.toml` as the CI
`ruff` job. The hook lives in the shared `.git/hooks`, so every worktree,
including those under `.claude/worktrees/`, gets it. `--allow-missing-config`
lets commits through on older branches that do not have
`.pre-commit-config.yaml` yet, instead of failing them.

See [CLAUDE.md](./CLAUDE.md) for the conventions every skill follows.

## License

[MIT](./LICENSE)
