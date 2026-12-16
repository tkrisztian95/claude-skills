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

### Work entry points

```mermaid
flowchart LR
  Q{"What are you about to do?"}

  Q -->|"new ticket or work item"| jira["jira<br/>'create a story for X'"]
  Q -->|"new Linear issue"| linear["linear<br/>'file a ticket for X'"]
  jira --> plan["plan first<br/>you approve it"]
  linear --> plan
  plan --> work["build it"]
  work --> openpr["/open-pr<br/>draft by default"]
  openpr -.->|"offers"| selfrev["/self-review<br/>your PR, fixes on your yes"]
  selfrev -->|"no-ask"| findings["pr-findings<br/>report only, any PR"]
  openpr -.->|"quiz gate, before you mark ready"| quiz["/pr-quiz"]
  quiz --> ready["you mark ready"]
  ready -.->|"Slack ask for the batch"| ask["/pr-ask-review<br/>stack + standalone, intent first"]

  Q -->|"my PR is done"| ship["/ship-stack<br/>personal, not shipped"]
  ship -->|"no-ask, per PR"| findings
  ship -->|"quiz gate"| quiz
  Q -->|"findings only, no comments"| findings
  Q -->|"ask the team to review"| ask

  Q -->|"review feedback landed"| addr["/address-review"]
  addr -.->|"offers a re-run after fixes"| selfrev
  Q -->|"lost track, many PRs or sessions"| focus["/focus<br/>one board per topic"]

  Q -->|"reviewing someone else's PR"| prrev["/pr-review<br/>shows findings first"]
  prrev -->|"all no-ask, if no findings yet"| findings
  prrev -->|"quiz gate, before an approve"| quizrev["/pr-quiz N review"]
  quizrev --> approve["you approve"]

  Q -->|"risky change"| pm["/pre-mortem"]
  Q -->|"Sonar gate failing"| sonar["/sonar-gate"]
  Q -->|"CI or nightly is red"| citriage["/ci-triage"]
  Q -->|"unsure about an approach"| so["/second-opinion<br/>'ask gemini'"]
  Q -->|"server or host check"| audit["/server-audit"]
  Q -->|"'take a note'"| memo["/memo<br/>personal, not shipped"]
  Q -->|"new repo agent guidance"| initagents["/init-agents"]
  Q -->|"new project"| kickoff["/kickoff<br/>charter, ADRs, first slice"]
  Q -->|"big goal, what to build when"| gameplan["/game-plan<br/>releasable steps, tickets, map"]
  gameplan -.->|"import-plan, tracks the path"| focus
  kickoff -->|"writes AGENTS.md"| initagents

  classDef personal stroke-dasharray: 5 5
  classDef human stroke-width:3px
  class ship,memo personal
  class plan,ready,approve human
```

`/kickoff` follows the [project playbook](../skills/engineering/kickoff/references/playbook.md):
why the charter comes before the ADRs, the two tracks (ADR or plan/spec), and
what to scale down on a small project.

### Daily and weekly rhythm

```mermaid
flowchart TB
  R{"When is it?"}

  R -->|"start of day"| wrapam["/wrap<br/>open PRs, local git, yesterday's sessions"]
  R -->|"end of day"| wrappm["/wrap<br/>full sweep, today's sessions"]
  R -->|"back to an old session"| recap["/recap<br/>what it was, where it stopped"]
  R -->|"lost between parallel sessions"| sname["/rename-suggest<br/>[bucket] Project - [review | game plan] TICKET task ([phase, ] status)"]
  wrappm -.->|"optional handoff"| roost["nightowl:roost<br/>external plugin"]
  wrappm -.->|"work another agent finishes"| handoff["/handoff<br/>one file per task, one kickoff line each"]
  R -->|"weekly"| retro["/session-retro"]
  R -->|"first-time setup"| setup["/tkrisztian95-skills-setup"]

  classDef external stroke-dasharray: 2 2,color:#888
  class roost external
```

Notes on the branches:

- **Quiz gate.** `ship-stack`, `open-pr` and `pr-review` share one rule. Before
  a PR is marked ready or approved, they ask the pr-quiz config for the PR's
  mode: **off** does nothing, **soft** offers `/pr-quiz`, and **hard** requires
  a pass on the current head commit.
- **New ticket.** The "plan first" step is the optional plan-first rule that
  `/tkrisztian95-skills-setup` offers for `~/.claude/CLAUDE.md`. It is a rule,
  not a skill. It also makes "what now?" / "what's next?" return the list of
  next steps instead of Claude starting on them. Without it, ask for a plan
  yourself.
- **Hardening your own draft.** `open-pr` offers `self-review` once the draft
  is up. It runs `pr-findings` on your PR, then offers to verify the
  lower-confidence findings or to fix the shown ones on your branch (red
  before, green after, ask before pushing), and to run again on the new
  commits. It also checks the PR's ticket and offers to move one that is
  behind, such as a ticket still in Backlog with a draft PR open. After a round of reviewer fixes, `address-review` offers the same
  re-run, so a fix that broke something shows up before the reviewer looks
  again.
- **Reviewing someone else's PR.** `pr-review` gets findings (through
  `pr-findings`, which re-checks each one and scores its confidence), drafts
  comments only from re-checked findings at confidence 80 or more, shows them,
  and posts only what you approve. It also shows what bots and reviewers
  already flagged (a SonarCloud gate that passed with new issues, CodeRabbit or
  Copilot threads) and does not re-post it. It shows the PR's technical and
  business impact, and whether the ticket's status fits the PR (it never moves
  the author's ticket). For findings under 80 you choose: verify them first
  (agents run a test, the repo's test harness or a local dev server in a
  throwaway worktree, depending on the finding), or approve
  without digging deeper. Before an
  approve, it offers `/pr-quiz <n> review` in soft mode and requires a pass in
  hard mode. You can also run the quiz first to read the PR.
- **Watching a PR after review.** `pr-review` (after it posts) and
  `address-review` (after a round of replies) start a watcher. It polls the PR
  every 60 s through the Monitor tool and reports new replies, reviews, pushes,
  check results, conflicts, a branch behind its base and the merge in the
  session, so you never say "check the PR again". It skips your own activity, posts nothing, and stops
  when the PR merges or closes or the session ends. Say "stop watching" to end
  it sooner.
- **Start of day.** `wrap` is an end-of-session sweep. Run in a fresh session,
  it still scans your open PRs and local git, and it lists the sessions since
  yesterday that are still running or wait on your answer. It cannot see the
  deferred "later" items inside them: run `/recap <id>` on one for that.
- **Back to an old session.** `/recap yesterday` lists the sessions; `/recap
  <id or title words>` says what one was about, what got done, what is open,
  and gives the `claude --resume` command (none when it is still running).
- **End of day.** `wrap` scans PRs, local git and this session's conversation.
  `nightowl:roost` (another plugin, if installed) saves a handoff note; `wrap`
  says to run `wrap` first.
- **Handing work to another agent.** `/handoff` writes one file per ticket to
  `~/.claude/handoffs/<repo>/` and replies with one kickoff line each, to paste
  into the agents view or a fresh session. `/handoff auto` starts one named
  background session per handoff instead and gives `claude attach <id>`. `game-plan` stage 9 writes its
  handoffs to the same folder.
- **Without `ship-stack`.** Run `self-review` and `/pr-quiz` yourself, then mark
  the PR ready.

## 2. The PR lifecycle

One PR of yours from idea to retro. Each arrow names the skill that drives it.
**YOU** marks a point where only you can give the go-ahead.

```mermaid
stateDiagram-v2
  state "Idea or ticket" as Idea
  state "Plan" as Plan
  state "Branch" as Branch
  state "Pre-mortem" as PreMortem
  state "Draft PR" as Draft
  state "Self-review" as SelfReview
  state "Quiz gate" as Quiz
  state "Ready for review" as Ready
  state "Review asked" as Asked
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
  Branch --> PreMortem : risky change, suggested by open-pr
  PreMortem --> Draft : open-pr links the report
  Draft --> SelfReview : self-review
  SelfReview --> Draft : fix on your yes, then offers a re-run
  SelfReview --> Quiz : pr-quiz gate before ready (open-pr, ship-stack rule)
  Quiz --> Ready : YOU mark ready
  Ready --> Asked : pr-ask-review, YOU post the Slack ask
  Asked --> Feedback : reviewers comment
  Feedback --> Ready : address-review, YOU approve the replies
  Feedback --> SelfReview : re-run offered after fixes
  Ready --> Approved : reviewers approve
  Approved --> Merged : YOU merge, never a skill
  Merged --> Cleanup : post-merge, ship-stack after merge, or wrap
  Cleanup --> Verify : check tracked in the ticket
  Verify --> Retro : session-retro
  Retro --> [*]

  note left of Draft
    sonar-gate, when the
    Sonar gate is red
  end note

  note right of Approved
    Reviewer side, on someone else's PR:
    pr-review, then pr-quiz N review
    before the reviewer approves
  end note
```

`sonar-gate` works the same way on a PR that is already ready for review. `ship-stack` also drives the Draft to Self-review step, through `pr-findings`. `pr-findings` reviews drafts on purpose and stops only on a closed or merged PR; `self-review` also stops on a PR that is not yours (use `pr-review` or `pr-findings` there).

The go-ahead points, and what holds each one:

| Go-ahead | Who | Held by |
| -------- | --- | ------- |
| Plan approval | you | the plan-first rule (offered by `/tkrisztian95-skills-setup`) |
| Mark ready | you | `open-pr` opens drafts and never runs `gh pr ready` unasked; `ship-stack` waits for "mark ready"; the readiness gate (unticked test-plan items, failing or pending CI); the pr-quiz gate in hard mode; the consent gate, if on |
| Approve | the reviewer (you, on someone else's PR) | `pr-review` proposes the review event and you choose; the readiness gate; the pr-quiz gate in hard mode; the consent gate, if on. GitHub does not let you approve your own PR. |
| Merge | you, always | the never-merge rule in every skill that touches a PR (`pr-quiz` never acts on the PR); `ship-stack` never merges, even when asked; the consent gate, if on |
| Force-push | you, once per push | the rebase-not-merge rule: Claude names the branch and commits, then waits for a yes |
| Review comments | you | `pr-review` shows the exact text and posts only what you approve; the consent gate, if on |
| Thread replies and resolves | you: shown as a batch, posted after you name the action | `address-review` shows every draft reply in one batch, with the exact text and whether the thread will be resolved or left open. It posts only after your message names the action. "post", "reply" or "post the replies" posts the replies only, and every thread stays open. Resolving needs its own word: "resolve", "resolve 2", "post and resolve" or "post all". A bare "ok" or "continue" doesn't count: it asks once more, naming the action, and a "yes" to "Post these 4 replies and resolve 3 threads?" covers both. The ledger records each approval as a `Posted:` line. The review-reply gate checks the evidence in the ledger, not your consent. With the consent gate on, a reply or resolve is also blocked unless your latest message names it. |
| Tickets and issues | you | the skills show the draft and write it after your OK; the consent gate, if on |

Two transitions need more words:

- **Feedback to Ready.** `address-review` probes each claim, fixes with
  red-before and green-after, and moves pre-existing issues to a follow-up. A
  rebase after that needs your yes for the force-push. Then it shows the
  thread replies as one batch, posts only the replies you name, and resolves
  a thread only when you name that too.
- **Cleanup to Verify.** A test-plan item that can only be checked after merge
  goes into the originating ticket, or a new issue when there is none. `open-pr`
  and `ship-stack` draft that before the merge. `post-merge` offers to track
  any that are still untracked right after you say "merged", and `wrap` flags
  merged PRs whose unticked items are not tracked anywhere. Every tracked
  check gets the `post-merge-check` label and an optional `verify after:`
  trigger (deploy, merge + N days, a date). `followups` finds them again and
  says which are due. Three things bring it back to you: a session-start hint
  in that repo, a line in `wrap`, and an optional weekly digest issue.

## 3. What runs without you asking

Three lanes: the commands you type, the skills Claude reaches for on its own
(by their description, or because another skill calls them), and the hooks
that block a tool call or, for the focus hints, add context to it.

```mermaid
flowchart LR
  subgraph YOU["You invoke"]
    direction TB
    setup["/tkrisztian95-skills-setup<br/>user only"]
    ship["/ship-stack<br/>personal, not shipped"]
    wrap["/wrap"]
    followups["/followups"]
    retro["/session-retro"]
    focusc["/focus"]
  end

  subgraph CLAUDE["Claude invokes"]
    direction TB
    openpr["open-pr"]
    imgup["github-image-upload"]
    pm["pre-mortem"]
    prrev["pr-review"]
    selfrev["self-review"]
    askrev["pr-ask-review"]
    findings["pr-findings"]
    addr["address-review"]
    postmerge["post-merge<br/>when you say merged"]
    qrule(["shared quiz rule<br/>before ready or approve"])
    quiz["pr-quiz"]
    tracker["tracker<br/>gh issue by default,<br/>jira if configured"]
    qlog[("quiz.jsonl log")]
    qcfg[("pr-quiz.json")]
  end

  subgraph HOOKS["Hooks enforce"]
    direction TB
    consent{{"consent gate<br/>outward actions"}}
    quizgate{{"pr-quiz gate<br/>ready, approve"}}
    readygate{{"readiness gate<br/>ready, approve"}}
    replygate{{"review-reply gate<br/>thread replies"}}
    focushints{{"focus hints<br/>topic, drift, PR events"}}
    followhint{{"followups hint<br/>checks due in this repo"}}
  end

  ship --> openpr
  ship -->|"no-ask"| findings
  ship -.-> qrule
  ship -.->|"post-merge checks, ticket moves"| tracker
  wrap -.->|"hands off"| openpr
  wrap -.->|"hands off"| addr
  postmerge -.->|"ticket to Done, post-merge checks, on your yes"| tracker
  wrap -.->|"due count"| followups
  followhint -.->|"suggests"| followups
  followups -.->|"tick, close, snooze, on your yes"| tracker
  retro -->|"reads"| qlog
  setup -.->|"writes, on your yes"| qcfg
  setup -.->|"env var, on your yes"| consent

  openpr -.->|"risky change"| pm
  openpr -.->|"points to, after ready"| askrev
  selfrev -.->|"points to, after ready"| askrev
  ship -.->|"offers, after ready"| askrev
  openpr -.->|"screenshot"| imgup
  ship -.->|"screenshots"| imgup
  openpr -.-> qrule
  openpr -.->|"post-merge checks"| tracker
  pm -.->|"reads the jira epic"| tracker
  prrev -->|"no findings yet"| findings
  selfrev -->|"no-ask"| findings
  openpr -.->|"offers"| selfrev
  addr -.->|"offers a re-run"| selfrev
  prrev -.-> qrule
  qrule -.->|"offers (soft) / requires pass (hard) / nothing (off)"| quiz
  quiz -->|"writes"| qlog

  addr ==>|"registers on invoke"| replygate
  focusc -.->|"done: hands off"| wrap
  focushints -.->|"asks for a board refresh"| focusc
  addr -.->|"replies, resolves"| consent
  qlog -.->|"pass or skip read"| quizgate
  qcfg -.->|"mode read"| quizgate

  classDef personal stroke-dasharray: 5 5
  class ship personal
```

Solid arrows are calls the skill makes. Dashed arrows are offers, hand-offs,
config, or a hook that sees the call. `ship-stack`, `open-pr` and `pr-review`
reach `pr-quiz` through the same shared rule. `ship-stack` runs it after
`pr-findings`, before it asks to mark the PR ready. `/tkrisztian95-skills-setup`
and `/ship-stack` set `disable-model-invocation`, so only you can start them.
Every other skill can also start from its description, when what you say
matches it.

`pr-findings` also starts its own read-only agents, which are not skills and are
not drawn here: a skip check, one agent per review lens, one agent that
cross-checks other open PRs, one that compares the ticket's status with the
PR, and one checker agent per file that re-checks each blocking and should-fix
finding. The whole run
uses at most 10 lens and checker agents. Its report counts what it dropped,
filtered or could not re-check.

**What the consent gate covers, when it is on.** It reads Bash commands and MCP
tool names, not skills, so it covers any skill that runs these:

- `address-review` thread replies and resolves (`gh api graphql` mutations);
- `open-pr`'s and `ci-triage`'s `gh pr create`, `ship-stack`'s `gh pr ready`,
  and `pr-review`'s reviews and comments;
- `jira` writes through `acli` (create, edit, transition, comment);
- `linear` writes through the Linear MCP tools (`save_issue`, `save_comment`);
- `wrap`'s outward items: comments, marking ready, closing a PR, ticket moves;
- `post-merge`'s ticket moves and new issues (its remote-branch delete is a
  `git push`, held only by the skill's own rule);
- `followups`' issue closes, comments and the digest issue it creates.

It never covers `gh pr edit` or `git push`. So `ship-stack`'s reviewer requests
and retargets, every PR-body edit, and pushes are held only by the skills' own
rules, not by a hook.

The calls, with their source:

| From | To | When | Source |
| ---- | -- | ---- | ------ |
| `ship-stack` | `open-pr` | screenshot upload and safe PR body edits | `skills/personal/ship-stack/SKILL.md`, "This skill reuses other skills" and step 2 |
| `ship-stack` | `pr-findings` | before asking to mark ready, with `no-ask`; ship-stack asks the fix question itself | ship-stack step 3 |
| `ship-stack`, `open-pr`, `pr-review` | `pr-quiz` | the shared quiz rule: offers in soft mode, requires a pass in hard mode, nothing when off | the `shared:pr-quiz-gate` block in each SKILL.md |
| `ship-stack` | tracker | before merge: post-merge checks into the ticket, on your yes; after merge: ticket moves, on your yes | ship-stack step 3 and step 5 |
| `pr-review` | `pr-findings` | when there are no findings yet | `pr-review` "Getting the findings" |
| `self-review` | `pr-findings` | every run, with `no-ask` | `self-review` step 2 |
| `open-pr` | `self-review` | offers it once the draft is up | `open-pr` "After opening" |
| `address-review` | `self-review` | offers a re-run after a round that pushed fixes, on your own PR | `address-review` "8. Report" |
| `self-review` | `second-opinion` | recommends it from the third run, or when findings keep coming back | `self-review` step 3 |
| `pr-findings` | `pr-review` | only when you want findings posted | `pr-findings` guardrails |
| `pr-findings` | built-in `/code-review` (external) | optional, for the generic correctness, edge-case and security pass; report-only, and its findings are re-checked like any lens's | `pr-findings` "Built-in `/code-review`" |
| `open-pr` | `pre-mortem` | suggested for a risky change | `open-pr` "Monitoring and alerts" |
| `open-pr` | tracker | post-merge checks go to the configured tracker, GitHub issues by default | `open-pr` "Post-merge checks get tracked" |
| `ci-triage` | `open-pr` | after your OK, for a confirmed fix: the triage report is the PR's summary, and `open-pr` pushes the branch and writes the rest of the body; `gh pr create --draft` when `open-pr` is not installed | `ci-triage` section 7 |
| `pre-mortem` | `jira` | reads the release epic, if there is one | `pre-mortem` step 1 |
| `pr-quiz` | `jira` or Linear | when the target is a ticket key | `pr-quiz` section 2 |
| `game-plan` | `linear`, `jira` or `gh issue` | finds existing tickets; creates drafts after your yes | `game-plan` stages 1 and 7 |
| `game-plan` | `focus` | offers `import-plan` so a topic board tracks the path | `game-plan` stage 8 |
| `game-plan` | a loop or `schedule` command, if the host has one | runs `/game-plan watch <slug>` on an interval so the map follows ticket and PR statuses | `game-plan` stage 8 and Watch |
| `game-plan` | a `/worktree`-style skill, if you have one | its start commands in the handoff, when you pick background agents | `game-plan` stage 9 |
| `pr-quiz` | quiz log | writes every pass, fail and skip | `pr-quiz` section 9 |
| `session-retro` | quiz log | pass rate, skips, ready or approve with no quiz | `session-retro` section 1 |
| `wrap` | `address-review`, `open-pr` | hands off picked items that need real work | `wrap` section 6 |
| `wrap` | `handoff` | offers it for open items another agent or a fresh session should finish | `wrap` section 6 |
| `wrap` | `recap` | lists today's other sessions with `recap`'s scanner; one FYI line when `recap` is not installed | `wrap` section 2 |
| `focus` | `wrap` | `/focus done` runs `wrap` first, if installed | `focus` "Other commands" |
| `post-merge` | `jira`, `linear` or `gh issue` | moves the linked ticket to Done and tracks untracked post-merge checks, each on your yes | `post-merge` section 6 |
| `wrap` | `followups` | one line with the count of post-merge checks due, and a stale weekly digest; one FYI line when `followups` is not installed | `wrap` section 4 |
| `followups` | `gh issue`, `linear` or `jira` | ticks, closes, snoozes or tracks a check, each on your yes | `followups` sections 2 and 4 |
| `followups` | `schedule` | creates the weekly digest routine, on your yes | `followups` section 5 |
| `focus` | review ledger | reads each linked PR's `address-review` ledger for the board's progress bar | `focus` "/focus (no arguments)" |
| `sonar-gate` | none | not a skill call: it offers to write `.claude/sonar.md`, or tells you to run `/tkrisztian95-skills-setup` | `sonar-gate` "Configuration" |

### The hooks

| Hook | Blocks | Turned on by | When it breaks |
| ---- | ------ | ------------ | -------------- |
| **Consent gate** (`scripts/consent-gate.py`) | outward actions under your name (merge, review, comment, PR or issue create, ready, close, GraphQL mutations and other API writes, `acli` writes, deploys, publishes, write-type MCP tools) unless your latest message names the action, says yes to a question that named it, or is a reply Claude quoted and defined as naming it (`"post all" also resolves`). An answer in Claude's question dialog and a message sent while Claude works count as your latest message; a "No", a no-label such as "Not yet, merge after CI", or a dismissed dialog blocks. A typed question ("can we close the issue?") never consents; an imperative sentence next to it ("yes close it", "close it, ok?") does. A bulk ticket status change ("move tickets to done if they are merged") with no ticket id, `#N`, tracker URL or named project blocks MCP state changes until Claude confirms which tickets | `TKRISZTIAN95_CONSENT_GATE=1`: in `env` of `~/.claude/settings.json`, in a project's `.claude/settings.local.json` for one repo, or `export` before `claude` for that shell only. Off otherwise. | Fails open. A missing script shows the notice `consent gate: script not found at <path>, gate is OFF`. An error inside the script allows the call without a notice. |
| **pr-quiz gate** (`scripts/pr-quiz-gate.py`) | `gh pr ready` and approving reviews (CLI, GraphQL, REST, GitHub MCP tools), when the resolver says the PR's mode is hard and the quiz is not satisfied: no pass on the current head commit, and no logged skip where skips are allowed | always registered with the plugin. It does real work only when `PR_QUIZ_MODE=hard`, or when `~/.claude/pr-quiz.json` or `<repo>/.claude/pr-quiz.json` contains the text "hard" (the key name `allow_skip_in_hard` counts). Otherwise it exits without a `gh` call. | Fails open with the notice `pr-quiz gate: <reason>, gate is OFF for this call`. Never blocks on its own error. |
| **Readiness gate** (`scripts/ready-gate.py`) | `gh pr ready` and approving reviews (the same calls as the pr-quiz gate) while the PR body has unticked checkboxes that are not post-merge and not linked to a ticket, or CI has failing, cancelled or pending checks. Passes when your latest message names the action with "anyway" (or regardless, despite, ignore), or says yes to Claude's question that did | on by default; `TKRISZTIAN95_READY_GATE=0` turns it off | Fails open with the notice `ready gate: <reason>, gate is OFF for this call` (gh missing or failing, no network). Never blocks on its own error. |
| **Review-reply gate** (`address-review/scripts/review-reply-gate.py`) | replying to or resolving a review thread until its ledger record holds the evidence; also the REST `/replies` route, `addPullRequestReviewComment(inReplyTo)`, a reply whose body file is named by a thread id (ids can differ only by case and collide on a case-insensitive disk), and a record whose probe repeats another thread's word for word in the same PR (other copies and near copies only warn, through `systemMessage` and `additionalContext`). It does not see GitHub MCP tools or top-level PR comments. | invoking `address-review` (a skill hook, on for the rest of the session); optionally always-on through `~/.claude/settings.json` | Fails open without a notice: a missing script, unreadable input or an error in the copy check allows the call. Run `/hooks` to see whether it is registered. |
| **Ticket start** (`scripts/ticket-start.py`) | nothing: `PostToolUse` (Bash, `EnterWorktree`, MCP issue/ticket/work-item tools and `create_pull_request`) remembers tickets created in the session and their state. When work on one starts (a branch, worktree, commit or PR that names its key) while it is still not started, it tells Claude, once per ticket, to read its state and move it to In Progress, without asking, and say so in one line. Works with any tracker that has an MCP server or the `acli`, `jira`, `gh`, `glab` or `linear` CLI. The consent gate lets that one move through | on by default; `TKRISZTIAN95_TICKET_START=0` turns it off | Never blocks. Shows `ticket-start hook: <reason>, hint is OFF for this call`, or `ticket-start hook: script not found at <path>, hint is OFF`. A ticket it missed still shows up in `/wrap` ticket drift. |
| **Wrong-folder warning** (`scripts/cwd-check.py`) | nothing: `UserPromptSubmit`. When a prompt names a GitHub PR, issue or repo URL, or `OWNER/REPO#N`, that matches none of the folder's GitHub remotes, it asks Claude to warn you once per repo per session, and to suggest a session in that repo or a worktree of it, since transcripts and per-project memory are filed by folder | on by default; `TKRISZTIAN95_CWD_CHECK=0` turns it off | Never blocks. Shows `cwd check: <reason>, check is OFF for this call`, or `cwd check: script not found at <path>, check is OFF for this call`. |
| **Rename suggest** (`rename-suggest/scripts/rename_suggest.py hook`) | nothing: `UserPromptSubmit` (a prompt that asks to review a linked PR) and `PostToolUse` (Bash, `EnterWorktree`, `EnterPlanMode`, `ExitPlanMode`, `Skill`, MCP pull-request, review and artifact publish tools). When a branch or worktree starts, a PR is opened, marked ready, merged or closed, you ask for a review of someone else's PR, check it out or submit a review, the Skill tool loads `game-plan`, a session with a plan name publishes an artifact, or the work changes phase (plan mode on or off, the Skill tool loading `self-review`, `address-review`, `ci-triage`, a brainstorming or debugging skill), it asks Claude to end its reply with a `/rename [bucket] <Project> - <TICKET> <task> (<phase>, <status>)` line (optional `[work]` / `[personal]` from the focus config's bucket folders; a session that goes on after its PR keeps it: `(draft PR #45, after #42)`) (`<Project> - review <TICKET> <task> (alice's PR #N)` for a review of someone else's PR, `<Project> - game plan <TICKET> <goal> (<plan status>)` for a planning session), and to run `rename_suggest.py apply` if you say yes. Quiet when the name already ends with that status or names that phase | on by default; `TKRISZTIAN95_RENAME_SUGGEST=0` turns it off; `TKRISZTIAN95_RENAME_BUCKET=1` adds the bucket tag, `short` as `[w]` / `[p]` | Never blocks. Shows `rename-suggest hook: <reason>, hint is OFF for this call`, or `rename-suggest hook: script not found at <path>, hint is OFF`. |
| **Followups hint** (`followups/scripts/followups_scan.py hook session-start`) | nothing: `SessionStart`. In a GitHub repo it reads a per-repo cache in `~/.cache/tkrisztian95-skills/followups/` and, when post-merge checks are due there, asks Claude to say so once and suggest `/followups`. It refreshes a cache older than 6 hours in the background, so the count can lag one session | on by default; `TKRISZTIAN95_FOLLOWUPS=0` turns it off | Never blocks. A failed refresh (gh missing or signed out) shows `followups hook: <reason>, post-merge checks for <repo> not checked`, or `followups hook: script not found at <path>, hint is OFF`. Due checks still show up in `/followups` and `/wrap`. |
| **Focus hints** (`focus/scripts/focus.py hook`) | nothing: `SessionStart`, `UserPromptSubmit` and `PostToolUse` (Bash, and the GitHub MCP server's PR tools) add context and a status line. They name the session's topic and board, restate its scope for the drift check, hint in untracked sessions, and ask to link new PRs and branches or refresh the board. `Stop` counts drift warnings and turns marker lines in Claude's reply (`↳ Follow-up:`, `⑂ Branch:`, `⏸ Parked:`, `⏳ Waiting:`, `✓ Done:`) into topic tree items | `TKRISZTIAN95_FOCUS=1`, like the consent gate. `hints` in `~/.claude/focus/config.json` sets how much shows: `all`, `start` or `off` | Never blocks. Shows `focus hook: <reason>, hints are OFF for this call`, or `focus hook: script not found at <path>, hints are OFF`. |

The consent, pr-quiz and readiness gates, the ticket-start, rename-suggest and followups hooks, the wrong-folder warning and the focus hints ship in `hooks/hooks.json` and load only with the
plugin. A `link-skills.sh --all` install must copy them into its own
`settings.json`, as the [README hooks section](../README.md#hooks) shows. The
review-reply gate is part of the skill, so it works for both installs.

## 4. Cheat sheet

| What you'd say | Skill | Guards against | Config or env var |
| -------------- | ----- | -------------- | ----------------- |
| "open a PR for this" | `open-pr` | stray `#N` links, a merged-in base, a PR that is not a draft, untracked post-merge checks | reviewers from a `.claude/` file or CODEOWNERS; tracker from `.claude/jira.md`, else GitHub issues |
| "what could go wrong", "pre-mortem" | `pre-mortem` | shipping without naming how it fails | none; asks each run |
| "ask gemini", "/second-opinion ollama" | `second-opinion` | one model's blind spots; secrets sent to a cloud model | the `gemini` CLI (with its own sign-in) or the `ollama` CLI; `OLLAMA_MODEL` |
| "is my server secure", "/server-audit" | `server-audit` | silent host changes, printed secrets, SSH lockout | none; asks host and report path |
| "triage the CI failures", "the nightly is red" | `ci-triage` | fixing a flake as a bug, a timeout or retry used to hide a real failure, a fix with no regression test, a full-suite re-run | none; needs `gh` and the runner's result files |
| "make sonar pass on this PR" | `sonar-gate` | fixing more than the gate asks for | `.claude/sonar.md`; `SONARQUBE_CLI_TOKEN`, `SONARQUBE_CLI_ORG`, `SONARQUBE_CLI_SERVER` |
| "/tkrisztian95-skills-setup" (you only) | `tkrisztian95-skills-setup` | skills that run without their config | writes, each on your yes: `.claude/jira.md`, `.claude/sonar.md`; the plan-first and PR-norms blocks in `~/.claude/CLAUDE.md`; `~/.claude/pr-quiz.json` or the repo's `.claude/pr-quiz.json`; `TKRISZTIAN95_CONSENT_GATE` in `~/.claude/settings.json` or `.claude/settings.local.json`; the always-on review-reply hook in `~/.claude/settings.json` |
| "attach this screenshot to PR 42", "reply with a screenshot" | `github-image-upload` | "`gh` can't upload images", an empty screenshot slot, a made-up image URL, a comment posted just to get an upload URL, secrets in a public screenshot | none; needs a browser tool in the browser signed in to GitHub: Claude in Chrome first; the Chrome DevTools MCP's own debug Chrome is usually signed out |
| "address the review comments" | `address-review` | fixes on a hunch, pre-existing bugs folded in, replies without evidence, replies posted without your OK | ledger in `~/.claude/review-ledger/`, or `CLAUDE_REVIEW_LEDGER_DIR` |
| "create a Jira bug for X", "move PROJ-12 to Done" | `jira` | Markdown in Jira fields, writes to read-only projects, a guessed project | `JIRA_SITE`, `JIRA_USER_EMAIL`, `JIRA_API_TOKEN`; `.claude/jira.md` |
| "create a Linear issue for this", "move ENG-12 to In Progress" | `linear` | a second copy of an existing issue, an unstructured body, invented labels or statuses, a guessed team, labels dropped on update | the Linear MCP server; `.claude/linear.md` |
| "quiz me on this PR" | `pr-quiz` | marking ready or approving without understanding the change | `~/.claude/pr-quiz.json`, `<repo>/.claude/pr-quiz.json`, `PR_QUIZ_MODE`; `SESSION_RETRO_DIR` moves the log |
| "review this PR" | `pr-review` | posting before you see it, comments without attribution, comments drafted from unchecked findings, threads nobody follows | none; needs `gh` |
| "self review", "harden my draft", "/self-review 123 all" | `self-review` | asking humans to review an unreviewed PR, findings left unfixed, fixes that break something else | none; needs `gh`. `all` adds findings at confidence 50–79 |
| "review PR 123 but don't comment", "findings only", "/pr-findings 123 all" | `pr-findings` | false positives that a second agent would refute, a PR that claims it works but never shows it (no test on head, no screenshots of a changed UI), a review that posts | none; needs `gh`. `all` adds findings at confidence 50–79 |
| "retro", "what slipped this week" | `session-retro` | the same slip every week | `SESSION_RETRO_DIR` (default `~/.claude/retros`) |
| "/focus", "what am I working on", "I lost track" | `focus` | losing the thread across sessions, repos and PRs; drifting off-topic in one session; follow-ups that branch off and get forgotten | `~/.claude/focus/config.json` (buckets by folder, hint level), or `CLAUDE_FOCUS_DIR`; `TKRISZTIAN95_FOCUS=1` for the hooks |
| "/wrap", "what's left open" | `wrap` | stale drafts, leftover worktrees, untracked post-merge checks, sessions left waiting on you | none |
| "followups", "what post-merge checks are due", "set up the weekly follow-up digest" | `followups` | post-merge checks tracked in a ticket and never run, a check ticked without evidence, a digest routine that stopped without anyone noticing | label `post-merge-check`; `TKRISZTIAN95_FOLLOWUPS=0` turns the hook off; needs `gh` |
| "merged", "merged, clean up", "merged, what now?" | `post-merge` | a leftover remote branch, worktree or local branch; discarded uncommitted work; a ticket left In Review; post-merge checks nobody tracks; an installed plugin that never got the change | none; needs `gh`; reads `~/.claude/plugins` (or `CLAUDE_CONFIG_DIR`) for the installed marketplace |
| "give me a slack to ask review for the stack", "short slack for PR 123" | `pr-ask-review` | a review ask with no "why", a stack listed out of order, PRs from a related session forgotten, a draft nobody is notified about, a message posted without your word | none; needs `gh`; reads `~/.claude/projects` and, when used, `~/.claude/focus` |
| "/recap", "what was that session about", "where did I leave off" | `recap` | forgetting what a session was for, resuming a session that is still running, a recap that leaves your machine | none; reads `~/.claude/projects` and `~/.claude/sessions` |
| "/rename-suggest", "name this session", "rename it" | `rename-suggest` | look-alike session names, a hand-typed name in the wrong format, a name that still says draft after the merge or `implementing` while fixing review comments, a review session named `(no PR)`, a follow-up that loses the session's earlier PR | `TKRISZTIAN95_RENAME_SUGGEST=0` turns the hook off; needs `git`, and `gh` for PR status |
| "/ship-stack" (you only) | `ship-stack` (personal, not shipped) | a merged-in base, an unconfirmed force-push, ready without your word | `.claude/ship-stack.md` |
| "take a note", "/memo" | `memo` (personal, not shipped) | losing a stray thought | `OBSIDIAN_VAULT` |
| "init agents", "/init-agents" | `init-agents` | agent guidance that drifts from repo to repo | none |
| "break this down", "what to build when", "/game-plan <goal>" | `game-plan` | a big-bang PR, a step that leaves main unreleasable, building from the long planning session, parallel steps that edit the same files, a part blocked by a sign-off shipped first, stale tickets trusted without reading the code, out-of-scope gaps folded into a step, tickets created before you agree to the path | none; the tracker skill you use (`linear`, `jira`, `gh issue`) and its `.claude/` file; writes `~/.claude/game-plan/<slug>/`, and handoffs to `~/.claude/handoffs/<repo>/` |
| "handoff", "give me 3 handoffs", "hand this off to an agent", "/handoff auto" | `handoff` | a handoff pasted into chat, a background session that cannot load a skill it needs, an unnamed session lost among parallel ones, a file that says "as discussed", a decision the agent reopens, uncommitted work a new worktree cannot see, two agents editing the same file unawares, an agent that pushes or opens a PR without your OK | `CLAUDE_HANDOFF_DIR` (default `~/.claude/handoffs`) |
| "start a new project", "kick off", "/kickoff" | `kickoff` | projects that start differently every time, code before decisions, a project with no written purpose or owners | `init-agents` (same plugin); `openspec` CLI only for the optional feature track, and `openspecui` (run with `npx`) to review its specs |

New skill? Add it to a diagram or this table. `scripts/check-manifest.sh`
checks that every skill under `skills/engineering`, `skills/productivity`,
`skills/personal` and `skills/in-progress` is named on this page.
