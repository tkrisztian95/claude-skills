# How to use these skills

Four views of the same set of skills:

1. [Starting a session](#1-starting-a-session-entry-points): which skill to reach for first.
2. [The PR lifecycle](#2-the-pr-lifecycle): from idea to retro, with the points where you decide.
3. [What runs without you asking](#3-what-runs-without-you-asking): skill-to-skill calls and hooks.
4. [Cheat sheet](#4-cheat-sheet): one row per skill.

Every skill in this repo appears here. Skills marked **personal, not shipped**
live in `skills/personal/` and are not part of the plugin. `skills/in-progress/`
holds no skill right now. Nodes marked **external** come from another plugin.
`scripts/check-manifest.sh` fails when a skill folder is missing from this page.

## Setup

- **Shipped skills** (`skills/engineering/`, `skills/productivity/`) load from
  the plugin, namespaced as `/tkrisztian95-skills:<name>`. Install with
  `/plugin install`, or, for development, load your working copy with
  `CLAUDE_CODE_PLUGIN_DIRS=<repo>` or `claude --plugin-dir <repo>`. The plugin
  also loads the hooks in `hooks/hooks.json`.
- **Personal skills** (`skills/personal/`) load through
  `./scripts/link-skills.sh`, which symlinks them into `~/.claude/skills`. By
  default it links only the unshipped buckets. `--all` links every skill, for
  when you don't load the plugin; a symlinked shipped skill does not get the
  plugin hooks.

Details and options: [README, Install](../README.md#install). The diagrams below
write `/wrap` for `/tkrisztian95-skills:wrap`, and so on.

## 1. Starting a session: entry points

Start at the question and follow the branch to the first skill to invoke.

```mermaid
flowchart LR
  Q{"What are you about to do?"}

  Q -->|"start of day"| wrap["/wrap<br/>open loops from yesterday"]
  Q -->|"new ticket or work item"| jira["jira<br/>'create a story for X'"]
  jira --> plan["plan first<br/>you approve it"]
  plan --> work["build it"]
  work --> openpr["/open-pr<br/>draft by default"]

  Q -->|"my PR is done"| ship["/ship-stack<br/>personal, not shipped"]
  ship --> selfrev["self-review<br/>report only"]
  selfrev --> quiz["/pr-quiz"]
  quiz --> ready["you mark ready"]

  Q -->|"review feedback landed"| addr["/address-review"]
  Q -->|"reviewing someone else's PR"| prrev["/pr-review<br/>shows findings first"]
  prrev -->|"before an approve"| quizrev["/pr-quiz N review"]

  Q -->|"risky change"| pm["/pre-mortem"]
  Q -->|"unsure about an approach"| so["/second-opinion<br/>'ask gemini'"]
  Q -->|"Sonar gate failing"| sonar["/sonar-gate"]
  Q -->|"server or host check"| audit["/server-audit"]
  Q -->|"'take a note'"| memo["/memo<br/>personal, not shipped"]
  Q -->|"new repo agent guidance"| init["/init-agents<br/>personal, not shipped"]

  Q -->|"end of day"| wrap
  wrap -.->|"optional handoff"| roost["nightowl:roost<br/>external plugin"]
  Q -->|"weekly"| retro["/session-retro"]
  Q -->|"first-time setup"| setup["/tkrisztian95-skills-setup"]

  classDef personal stroke-dasharray: 5 5
  classDef external stroke-dasharray: 2 2,color:#888
  classDef human stroke-width:3px
  class ship,memo,init personal
  class roost external
  class plan,ready human
```

Notes on the branches:

- **New ticket.** The "plan first" step is the optional plan-first rule that
  `/tkrisztian95-skills-setup` offers for `~/.claude/CLAUDE.md`. It is a rule,
  not a skill. Without it, ask for a plan yourself.
- **Reviewing someone else's PR.** `pr-review` gets findings (through
  `self-review`), shows them, and posts only what you approve. Before an approve,
  it runs `/pr-quiz <n> review` when the quiz gate is soft or hard. You can also
  run the quiz first to read the PR.
- **Start and end of day.** `wrap` is one loose-end sweep. Run it in the morning
  for what yesterday left open, and in the evening before you stop.
  `nightowl:roost` (another plugin, if installed) saves a handoff note; `wrap`
  says to run `wrap` first.
- **Without `ship-stack`.** Run `self-review` and `/pr-quiz` yourself, then mark
  the PR ready.

## 2. The PR lifecycle

One PR from idea to retro. Each arrow names the skill that drives it.
**YOU** marks a point where only you can give the go-ahead.

```mermaid
stateDiagram-v2
  state "Idea or ticket" as Idea
  state "Plan" as Plan
  state "Branch" as Branch
  state "Draft PR" as Draft
  state "Self-review" as SelfReview
  state "Quiz" as Quiz
  state "Ready for review" as Ready
  state "Review feedback" as Feedback
  state "Approved" as Approved
  state "Merged" as Merged
  state "Cleanup" as Cleanup
  state "Post-merge verification" as Verify
  state "Retro" as Retro

  [*] --> Idea
  Idea --> Plan : jira, plan-first rule
  Plan --> Branch : YOU approve the plan
  Branch --> Draft : open-pr
  Draft --> SelfReview : self-review, or ship-stack
  SelfReview --> Draft : fix the findings
  SelfReview --> Quiz : pr-quiz
  Quiz --> Ready : YOU mark ready
  Ready --> Feedback : reviewers comment
  Feedback --> Ready : address-review
  Ready --> Approved : YOU approve as reviewer, pr-review
  Approved --> Merged : YOU merge, never a skill
  Merged --> Cleanup : ship-stack after merge, or wrap
  Cleanup --> Verify : check tracked in the ticket
  Verify --> Retro : session-retro
  Retro --> [*]
```

The go-ahead points, and what holds each one:

| Go-ahead | Who | Held by |
| -------- | --- | ------- |
| Plan approval | you | the plan-first rule (offered by `/tkrisztian95-skills-setup`) |
| Mark ready | you | `open-pr` opens drafts and never runs `gh pr ready` unasked; `ship-stack` waits for "mark ready"; the pr-quiz gate in hard mode; the consent gate, if on |
| Approve | you, as the reviewer | `pr-review` proposes the review event and you choose; the pr-quiz gate in hard mode; the consent gate, if on |
| Merge | you, always | the never-merge rule in every PR skill; `ship-stack` never merges, even when asked; the consent gate, if on |
| Force-push | you, once per push | the rebase-not-merge rule: Claude names the branch and commits, then waits for a yes |
| Outward posts (comments, replies, tickets, issues) | you | `pr-review` shows the exact text first; `address-review` replies only from ledger evidence (review-reply gate); the consent gate, if on |

Two transitions need more words:

- **Feedback to Ready.** `address-review` probes each claim, fixes with
  red-before and green-after, and moves pre-existing issues to a follow-up. A
  rebase after that needs your yes for the force-push.
- **Cleanup to Verify.** A test-plan item that can only be checked after merge
  goes into the originating ticket, or a new issue when there is none. `open-pr`
  and `ship-stack` draft that before the merge. `wrap` flags merged PRs whose
  unticked items are not tracked anywhere.

## 3. What runs without you asking

Three lanes: the commands you type, the skills Claude reaches for on its own
(by their description, or because another skill calls them), and the hooks
that block a tool call.

```mermaid
flowchart LR
  subgraph YOU["You invoke"]
    direction TB
    setup["/tkrisztian95-skills-setup<br/>user only"]
    ship["/ship-stack<br/>personal, not shipped"]
    wrap["/wrap"]
    retro["/session-retro"]
  end

  subgraph CLAUDE["Claude invokes"]
    direction TB
    openpr["open-pr"]
    pm["pre-mortem"]
    prrev["pr-review"]
    selfrev["self-review"]
    addr["address-review"]
    quiz["pr-quiz"]
    jira["jira"]
    qlog[("quiz.jsonl log")]
  end

  subgraph HOOKS["Hooks enforce"]
    direction TB
    consent{{"consent gate<br/>outward actions"}}
    quizgate{{"pr-quiz gate<br/>ready, approve"}}
    replygate{{"review-reply gate<br/>thread replies"}}
  end

  ship --> openpr
  ship --> selfrev
  ship --> quiz
  ship -.->|"ticket moves"| jira
  wrap -.->|"hands off"| openpr
  wrap -.->|"hands off"| addr
  retro -->|"reads"| qlog
  setup -.->|"env var, on your yes"| consent

  openpr -.->|"risky change"| pm
  openpr -.->|"offers before ready"| quiz
  openpr -.->|"post-merge checks"| jira
  pm -.->|"reads the epic"| jira
  prrev -->|"no findings yet"| selfrev
  prrev -->|"before an approve"| quiz
  quiz -->|"writes"| qlog

  addr ==>|"registers on invoke"| replygate
  qlog -.->|"pass or skip checked"| quizgate
  prrev -.->|"posts checked"| consent

  classDef personal stroke-dasharray: 5 5
  class ship personal
```

Solid arrows are calls the skill makes. Dashed arrows are offers, hand-offs or
config. Calls that point back (`self-review` handing findings to `pr-review`,
`sonar-gate` offering the setup skill) and the other config the setup skill
writes are in the tables below. `/tkrisztian95-skills-setup` sets `disable-model-invocation`, so only
you can start it. Every other skill can also start from its description, when
what you say matches it.

The calls, with their source:

| From | To | When | Source |
| ---- | -- | ---- | ------ |
| `ship-stack` | `open-pr` | screenshot upload and safe PR body edits | `skills/personal/ship-stack/SKILL.md`, "This skill reuses other skills" and step 2 |
| `ship-stack` | `self-review` | before asking to mark ready | ship-stack step 3 |
| `ship-stack` | `pr-quiz` | quiz gate before ready | ship-stack guardrails and step 3 |
| `ship-stack` | `jira` | ticket moves after merge, on your yes | ship-stack step 5 |
| `pr-review` | `self-review` | when there are no findings yet | `pr-review` "Getting the findings" |
| `pr-review` | `pr-quiz` | before posting an approve | `pr-review` "Approval gate" |
| `self-review` | `pr-review` | only when you want findings posted | `self-review` guardrails |
| `open-pr` | `pr-quiz` | offered before you mark the PR ready | `open-pr` "Creating it" and "After opening" |
| `open-pr` | `pre-mortem` | suggested for a risky change | `open-pr` "Monitoring and alerts" |
| `open-pr` | `jira` or another tracker | post-merge checks go to the ticket | `open-pr` "Post-merge checks get tracked" |
| `pre-mortem` | `jira` | reads the release epic, if there is one | `pre-mortem` step 1 |
| `pr-quiz` | `jira` or Linear | when the target is a ticket key | `pr-quiz` section 2 |
| `pr-quiz` | quiz log | writes every pass, fail and skip | `pr-quiz` section 9 |
| `session-retro` | quiz log | pass rate, skips, ready or approve with no quiz | `session-retro` section 1 |
| `wrap` | `address-review`, `open-pr` | hands off picked items that need real work | `wrap` section 6 |
| `sonar-gate` | `tkrisztian95-skills-setup` | offers to seed `.claude/sonar.md` | `sonar-gate` "Configuration" |

### The hooks

| Hook | Blocks | Turned on by | When it breaks |
| ---- | ------ | ------------ | -------------- |
| **Consent gate** (`scripts/consent-gate.py`) | outward actions under your name (merge, review, comment, PR or issue create, ticket writes, deploys, publishes, API writes, write-type MCP tools) unless your latest message names the action or says yes to a question that named it | `TKRISZTIAN95_CONSENT_GATE=1` in `settings.json` `env`; off otherwise | Fails open. A missing script shows the notice `consent gate: script not found at <path>, gate is OFF`. An error inside the script allows the call without a notice. |
| **pr-quiz gate** (`scripts/pr-quiz-gate.py`) | `gh pr ready`, approving reviews (CLI, GraphQL, REST, GitHub MCP tools) while the PR's quiz mode is hard and the quiz is not passed for the current head commit | a pr-quiz config that can make the mode hard: `PR_QUIZ_MODE=hard`, or `~/.claude/pr-quiz.json` / `<repo>/.claude/pr-quiz.json` with a hard rule | Fails open with the notice `pr-quiz gate: <reason>, gate is OFF for this call`. Never blocks on its own error. |
| **Review-reply gate** (`address-review/scripts/review-reply-gate.py`) | replying to or resolving a review thread until its ledger record holds the evidence; also the REST `/replies` route | invoking `address-review` (a skill hook, on for the rest of the session); optionally always-on through `~/.claude/settings.json` | Fails open without a notice: a missing script or unreadable input allows the call. Run `/hooks` to see whether it is registered. |

The consent and pr-quiz gates ship in `hooks/hooks.json` and load only with the
plugin. A `link-skills.sh --all` install must copy them into its own
`settings.json`, as the [README hooks section](../README.md#hooks) shows. The
review-reply gate is part of the skill, so it works for both installs.

## 4. Cheat sheet

| What you'd say | Skill | Guards against | Config or env var |
| -------------- | ----- | -------------- | ----------------- |
| "open a PR for this" | `open-pr` | stray `#N` links, a merged-in base, a PR that is not a draft, untracked post-merge checks | reviewers from a `.claude/` file or CODEOWNERS; tracker from `.claude/jira.md` |
| "what could go wrong", "pre-mortem" | `pre-mortem` | shipping without naming how it fails | none; asks each run |
| "ask gemini", "/second-opinion ollama" | `second-opinion` | one model's blind spots; secrets sent to a cloud model | `gemini` or `ollama` CLI; `OLLAMA_MODEL`, `GEMINI_API_KEY` |
| "is my server secure", "/server-audit" | `server-audit` | silent host changes, printed secrets, SSH lockout | none; asks host and report path |
| "make sonar pass on this PR" | `sonar-gate` | fixing more than the gate asks for | `.claude/sonar.md`; `SONARQUBE_CLI_TOKEN`, `SONARQUBE_CLI_ORG`, `SONARQUBE_CLI_SERVER` |
| "/tkrisztian95-skills-setup" (you only) | `tkrisztian95-skills-setup` | skills that run without their config | writes `.claude/jira.md`, `.claude/sonar.md`, `~/.claude/pr-quiz.json`, `TKRISZTIAN95_CONSENT_GATE`, on your yes |
| "address the review comments" | `address-review` | fixes on a hunch, pre-existing bugs folded in, replies without evidence | ledger in `~/.claude/review-ledger/`, or `CLAUDE_REVIEW_LEDGER_DIR` |
| "create a Jira bug for X", "move PROJ-12 to Done" | `jira` | Markdown in Jira fields, writes to read-only projects, a guessed project | `JIRA_SITE`, `JIRA_USER_EMAIL`, `JIRA_API_TOKEN`; `.claude/jira.md` |
| "quiz me on this PR" | `pr-quiz` | marking ready or approving without understanding the change | `~/.claude/pr-quiz.json`, `<repo>/.claude/pr-quiz.json`, `PR_QUIZ_MODE` |
| "review this PR" | `pr-review` | posting before you see it, comments without attribution, threads nobody follows | none; needs `gh` |
| "self review", "review my PR but don't comment" | `self-review` | asking humans to review an unreviewed PR | none; needs `gh` |
| "retro", "what slipped this week" | `session-retro` | the same slip every week | `SESSION_RETRO_DIR` (default `~/.claude/retros`) |
| "/wrap", "what's left open" | `wrap` | stale drafts, leftover worktrees, untracked post-merge checks | none |
| "ship it", "it's merged, clean up" | `ship-stack` (personal, not shipped) | a merged-in base, an unconfirmed force-push, ready without your word | `.claude/ship-stack.md` |
| "take a note", "/memo" | `memo` (personal, not shipped) | losing a stray thought | `OBSIDIAN_VAULT` |
| "init agents", "/init-agents" | `init-agents` (personal, not shipped) | agent guidance that drifts from repo to repo | none |

New skill? Add it to a diagram or this table. `scripts/check-manifest.sh`
checks that every skill under `skills/engineering`, `skills/productivity`,
`skills/personal` and `skills/in-progress` is named on this page.
