---
name: focus
description: >-
  Keep track of what you are working on across sessions, repos and PRs. Each
  topic (a project or problem domain) gets its own live Claude artifact board:
  goal, in/out of scope, every linked PR across repos with CI checks, review
  decision, unresolved threads and address-review ledger progress, a topic tree
  of what branched off and what needs follow-up, the sessions working on it and
  a drift log. Topics are grouped into
  buckets by folder (work, personal, ...), so a work session never sees personal
  topics. A session on a topic's branch joins it automatically and updates its
  board; an untracked session gets hints to start or join one. With the opt-in
  hooks, every prompt is checked for drift: an off-topic request gets a warning
  and the choice to finish, park it, or start a new session. Use for "/focus",
  "what am I working on", "I lost track", "give me an overview of this work",
  "make an artifact of my PRs", "start a topic for X", "link this PR to the
  topic", "park this", "add a follow-up", "what's still open on this topic",
  "am I drifting", "which session was doing Y".
argument-hint: "[new <name> | join <slug> | add-pr <url> | add-branch | park <subject> | item ... | import-plan <file> | list | done]"
allowed-tools: Bash(python3 ${CLAUDE_SKILL_DIR}/scripts/focus.py *)
---

# Focus: one board per topic

You lose track when work spreads over several sessions, repos and PRs. This
skill keeps one **topic** per project or problem domain, gives each topic its
own private Claude artifact (the **board**), and ties sessions to topics so the
right board is updated and drift is called out.

## Concepts

- **Bucket.** Chosen from the session's folder by path-prefix rules in
  `~/.claude/focus/config.json`. Topics live per bucket in
  `~/.claude/focus/<bucket>/topics.json`. A session only sees the topics of its
  own bucket. Folders that match no rule use the bucket `default`.
- **Topic.** Title, goal, in/out of scope, the `owner/repo@branch` pairs it
  owns, the PRs it tracks (`owner/repo#N`, any repo), and its board URL.
- **Board.** A Claude artifact rendered from
  [`assets/topic-page.html`](assets/topic-page.html). Its data lives in the
  artifact's `db`, which you write with the `ArtifactData` tool, so you update
  rows and never republish the page to change data. Collections: `topic`
  (doc `main`), `queue` (doc `main`), `prs`, `items` (the topic tree),
  `sessions`, `drift`, and
  `parked` (older boards only; parked items now live in the tree).
- **Queue.** Two cards at the top of the board, rebuilt by every refresh.
  **Needs you, in suggested order:** a PR whose refresh failed; a blocked PR
  (failing checks, changes requested, conflicts); open review threads; a PR
  behind its base; a green draft to mark ready; an approved, clean PR to
  merge (the user's call); open questions; open follow-ups and to-dos, oldest
  first. Within a step, the PR lowest in its stack comes first. **Waiting on
  others:** reviews on ready PRs (with the requested reviewers), running
  checks and `waiting` items. Side topics that branched off are your own work
  in another session, so they stay in the tree only. Session start
  shows the top three "needs you" entries from the last refresh.
- **Topic tree.** Everything that hangs off the topic: the root, one node per
  linked PR, review follow-ups from each PR's address-review ledger (under
  their PR), and stored items (`i1`, `i2`, ...) of kind `followup`, `branch`
  (a side topic moved to its own session or topic), `parked`, `question`,
  `todo` or `waiting` (something someone else owes the topic). Each item has a parent, a status (`open`, `done`, `moved`,
  `parked`) and an optional link. Stored items live in
  `~/.claude/focus/<bucket>/<slug>/items.json`. The board shows the tree with
  done branches hidden until the viewer ticks "Show done items".
- **Session link.** A session is on a topic when it joined it (`join`, `new`),
  or when its repo and branch are claimed by exactly one active topic. A
  default branch (`main`, `master`, `develop`, ...) is never claimed, so many
  topics can work from it.

The helper is `python3 ${CLAUDE_SKILL_DIR}/scripts/focus.py`. Below it is
written `focus.py`. Every command prints JSON. Run it from the session's working
directory: it reads the bucket, repo and branch from there.

<!-- shared:relay-warnings -->
The user sees only what you write, not this script's stderr or text a hook
injects. Repeat every warning and error the script prints, word for word. Do
not summarize one away.
<!-- /shared:relay-warnings -->

**Session id.** With the hooks on, every prompt's context has a line
`[focus] Session <id> ...` or `[focus] session id: <id>`. Pass that id as
`--session <id>` to `new`, `join` and `leave`. Without the hooks there
is no id: run `new`/`join` without `--session`. The branch claim still links
future sessions on that branch, but this session's prompts are not counted.

## Setup (once)

1. **Buckets.** Write `~/.claude/focus/config.json`. Start from
   [`assets/config.example.json`](assets/config.example.json) and replace the
   paths with the user's own folders. Ask before writing it. Keys:
   - `buckets`: `[{"name": "work", "paths": ["~/code/work"]}, ...]`. The
     longest matching prefix wins. Optional `"tickets": ["ABC"]` lists the
     ticket prefixes of that bucket's work: the plugin's wrong-folder check then
     warns when a prompt names such a ticket in another bucket's folder.
   - `hints`: `all` (default: a status line on every prompt and every PR
     event), `start` (only at session start) or `off` (context only, nothing
     shown).
   - `nudge_after_prompts` (default 40): from this many prompts on, every tenth
     prompt suggests finishing and starting a fresh session.
   - `stale_hours` (default 24): older board data gets a refresh hint.
   - `live_minutes` (default 30): at session start, another session seen in
     the same checkout within this many minutes triggers a warning. Two
     sessions in one checkout share its branch, so they share its topic and
     its commits. Suggest a worktree for separate work.
   - `suggest_topics` (default `true`): in an untracked session, the prompt
     hook names the active topic a message clearly matches (see "Hints in an
     untracked session"). `false`, or `FOCUS_SUGGEST=0` in the environment,
     turns it off.
2. **Hooks** (optional, recommended). The plugin ships `SessionStart`,
   `UserPromptSubmit` and `PostToolUse` hooks that do nothing until
   `TKRISZTIAN95_FOCUS=1` is set, in `env` of `~/.claude/settings.json` (all
   sessions) or a project's `.claude/settings.local.json`. Offer to add it and
   ask before writing. A new session picks it up.

Without the hooks the skill still works, but only while it is loaded: do the
drift check below yourself for the rest of the session.

## `/focus new <name>`: start a topic

1. Run `focus.py where` to learn the bucket, repo, branch and the active
   topics. If one already covers this work, suggest `join` instead.
2. Draft from the conversation: a slug (lowercase, hyphens), a title of two to
   five words, a one- or two-sentence goal, and three to six in-scope and
   out-of-scope items. Show the draft and let the user change it.
3. `focus.py new <slug> --title "..." --goal "..." --in "..." --out "..." --session <id>`.
   It claims the current branch unless it is a default branch or you pass
   `--no-branch`.
4. Render the page: `focus.py render <slug> --out <scratchpad>/focus-<slug>.html`.
5. Publish it with the `Artifact` tool: `file_path` from step 4, `icon`
   `"board"`, a one-sentence `description` with the goal, and
   `capabilities: {"db": {"rules": [{"path": "", "read": "view", "write": "admin"}]}}`.
   Only you (as the owner) and editors write the board; anyone it is shared
   with can read it.
6. `focus.py set-url <slug> <artifact url>`.
7. Seed the data: run `focus.py export <slug>`, then one `ArtifactData`
   `batch` with a `set` per entry in `writes`, using its `collection`,
   `doc_id` and `file_path`. On a new board every document is new, so no
   `if_version`.
8. Check once: `ArtifactData` `list` on `topic` must return `main`. Give the
   user the URL and offer once to pin it.

## `/focus` (no arguments): refresh this topic's board

1. `focus.py where --session <id>` gives the topic. No topic: list the
   bucket's topics and offer `join` or `new`. Stop there.
2. `focus.py export <slug>` runs `gh` for every linked PR (state, checks,
   review decision, unresolved threads, merge state) and reads each PR's
   address-review ledger (`~/.claude/review-ledger/<owner>/<repo>/pr-<N>.md`,
   or `$CLAUDE_REVIEW_LEDGER_DIR`). It writes one JSON file per row and prints
   them as `writes`.
3. `ArtifactData` `list` on `topic`, `queue`, `prs`, `items`, `sessions` and `drift` to get each existing
   document's `version`.
4. One `batch`: `set` each row from its `file_path`, with `if_version` when the
   document already exists. Add a `delete` for each `prs` document whose PR is
   no longer linked. If the batch fails on a version, list again and redo it
   once.
5. Report in chat, in three lines at most: what changed since the last
   refresh, what needs the user (failing checks, open threads, conflicts), and
   every entry in `pr_errors` as it was printed.

Also refresh, without being asked, at the end of any turn where a hook said
"board update due", or after you opened, merged, readied or replied on a PR of
this topic.

## Other commands

- **`join <slug>`**: `focus.py join <slug> --session <id>`, then refresh. It
  claims the current branch (not a default branch). If `add-branch` reports
  `also_claimed_by`, tell the user: the branch is now ambiguous.
- **`add-pr <url|owner/repo#N>...`**: `focus.py add-pr <slug> ...`, then
  refresh. PRs from any repo can join a topic.
- **`add-branch [repo@branch]`**: claim another branch, for example one in a
  second repo.
- **`park <subject>`**: write a `⏸ Parked: <subject>` line in your reply (see
  "Topic tree markers"). Without the hooks, run
  `focus.py item-add <slug> parked "<subject>"`. Confirm in one line.
- **`item add|status|move`**: by hand, when a marker does not fit.
  `focus.py item-add <slug> <kind> "<title>" [--under <id>] [--link <url>]`,
  `focus.py item-status <slug> <id> open|done|moved|parked`,
  `focus.py item-move <slug> <id> --under <id>` (refuses a move under the
  item's own descendant). `focus.py items <slug>` lists the stored items.
  Parents are `root`, a PR node `pr~<owner>~<repo>~<N>`, or an item id.
- **`import-plan <file>`**: track a plan from the `game-plan` skill on
  this topic's board. `focus.py import-plan <slug> <file>`, then refresh. It
  adds one `plan` node with the steps as `todo` items in path order (each
  links its ticket), gates as `waiting`, open decisions as `question` and
  side-track tickets as `followup`. A step is blocked until the step before it
  and its gates are done, so the "needs you" queue shows only the next step,
  and the tree marks the rest "blocked". The board header links the plan map.
  Mark a step done with `✓ Done: <id>` or `item-status` when its PR merges.
  After a replan, import the file again: items are matched by plan id, so
  statuses stay, changed titles and links update, and open steps no longer in
  the plan become `moved`. Repeat the `created`, `updated` and `retired`
  counts it prints.
- **`list`**: `focus.py list` (or `--all` for done topics), shown as a short
  table with the URLs.
- **`edit`**: `focus.py edit <slug> --goal ... --in ... --out ...` (each
  `--in`/`--out` list replaces the old list), then refresh.
- **`leave`**: `focus.py leave --session <id>`. The session is untracked again.
- **`done`**: run the `wrap` skill first if it is installed, so loose ends get
  picked up. Then `focus.py status <slug> done` and refresh once more. The
  board stays as the record. Before marking it done, list the open tree
  items and ask what happens to each: done, moved to another topic, or
  tracked in a ticket. `parked` works the same way with
  `status <slug> parked`, and `status <slug> active` brings a topic back. Only
  active topics claim branches, so a session on a done or parked topic's
  branch starts untracked.

## Drift check (every prompt while on a topic)

With the hooks on, each prompt's context restates the topic's goal and scope
and lists the bucket's other topics. Without hooks, use the topic you loaded.

- **Off-topic:** the request is outside the goal and scope, or belongs to
  another topic. Start the reply with one line,
  `⚠ Drift: this looks like <subject or other topic>, not "<topic title>".`,
  then offer three choices: finish the current topic first, park the new
  subject, or start a new session for it, where `/focus join <slug>` links
  that session to the matching topic. Do not start the off-topic work until
  the user picks. When they pick, record it with a marker: `⏸ Parked: <subject>`
  or `⑂ Branch: <subject>`.
- **First prompt after joining by branch:** when the hook says the session
  joined automatically and this is its first prompt, the user may have opened
  it for other work in a checkout whose branch belongs to this topic. Offer:
  stay on the topic; or `/focus leave` and `/focus new <name> --no-branch` in
  this session, then move that work to its own branch in a worktree
  (`git worktree add ../<repo>-<name> -b <branch> origin/main`) before
  committing; or park it.
- **Logging is automatic.** With the hooks on, a `Stop` hook finds the
  `⚠ Drift: this looks like <subject>, not ...` line in your reply, counts it
  for the session and logs the subject. The next refresh writes it to the
  board's `drift` collection. So keep that line's wording exact, and run no
  command for it. Without the hooks, `focus.py drift --session <id>` counts it
  by hand.
- **Not drift:** questions about the topic's own code, tests, PRs, reviews,
  tickets and tooling, and quick factual questions that start no new work.
  When unsure, ask in one line rather than warn.
- **Every third drift** in a session and every **long session** (the hook
  says so): suggest finishing the open item and continuing in a fresh
  session, where `/focus join <slug>` relinks the topic and `/recap` picks up
  the old session. Do not point to `/wrap` or `/focus done` for this: `wrap`
  is the end-of-day sweep and `done` closes the topic.

## Topic tree markers

With the hooks on, a `Stop` hook reads these lines in your replies and adds
them to the topic tree. No command, so no permission prompt. Each goes on its
own line as plain text: never in backticks or a code block, which the hook
skips on purpose so that quoting the rules adds nothing.

| Line | When | Adds |
| ---- | ---- | ---- |
| `↳ Follow-up: <title>` | you defer something ("later", "out of scope for this PR", "follow-up"), or find work this topic still owes | an open `followup` under the PR of the current branch, else under the root |
| `↳ Follow-up [under <id>]: <title>` | the follow-up belongs to a specific item or PR node | the same, under that node |
| `⑂ Branch: <title>` | a side topic moves to its own session or topic | a `branch` node |
| `⏸ Parked: <subject>` | the user parks something | a `parked` node |
| `⏳ Waiting: <who>: <what>` | the topic waits on someone else: a review, a mock, a ticket | a `waiting` node, listed under "Waiting on others" |
| `✓ Done: <id>[, <id>...]` | a stored item is finished | sets those items to `done` |

The prompt context lists the open items with their ids, so you can close or
nest under them. Each line is added once, even if the hook runs again. The
next refresh writes the tree to the board. Review follow-ups recorded in an
address-review ledger appear under their PR on their own; don't repeat them
as markers.

## Hints in an untracked session

When the context says the session is not linked to a topic:

- If the context says `This message matches topic "<title>" (slug <slug>; ...)`,
  suggest `/focus join <slug>` in one line, with the topic's title. Never join
  it yourself: the user decides. The hook ranks the active topics' titles,
  goals, scope and open items against the message (BM25), and names one only
  when it clearly leads and shares at least 2 specific words with the message.
  It names each topic once per session.
- Otherwise, if the request fits an active topic, name it and suggest
  `/focus join <slug>`.
- Otherwise end the reply with one line:
  `💡 Untracked session. /focus new <name> starts a topic with its own board.`
- If the branch is claimed by several topics, ask which one. Never guess.

Give these hints even when the request is about something else. The user asked
for them.

## Without the Artifact tool

`Artifact` and `ArtifactData` exist only for a claude.ai account. Without them,
use a local file: `focus.py render <slug> --local --out <path>.html` embeds a
snapshot of the data in the page. Give the user the path, and re-run the
command to refresh it. Drift entries and markers are not recorded in this mode;
say so once.

## Failure modes

- **`gh` fails for one PR** (auth, no access to the repo, rate limit): its row
  holds the error and the board shows "Could not refresh". Report it. Never
  drop the row.
- **A write is refused** (version conflict, quota, no access): report the error
  text as printed. Retry a version conflict once after a new `list`, and
  nothing else.
- **Board stale:** each PR strip shows when it was refreshed, and anything
  older than a day says "stale".
- **PR made through an MCP tool:** the link and refresh hints cover `gh` and
  the GitHub MCP server's PR tools (`create_pull_request`,
  `merge_pull_request`, `update_pull_request`, `pull_request_review_write`
  and the other review-write tools). A PR changed through another MCP server
  gives no hint. Link it with `add-pr` and refresh by hand.
- **Hook problems:** a broken config or registry prints
  `focus hook: <reason>, hints are OFF for this call` and the prompt goes
  through. A missing script prints
  `focus hook: script not found at <path>, hints are OFF`. The hooks never
  block a prompt or a tool call.
- **Topic suggestion problems:** an error in the suggestion, or a run slower
  than 50 ms, writes one line to `~/.claude/focus/suggest.log` (or
  `$CLAUDE_FOCUS_DIR/suggest.log`); an error shows no suggestion and the rest
  of the hook goes on. A wrong suggestion is only a hint: the user ignores it,
  and `FOCUS_SUGGEST=0` or `"suggest_topics": false` turns it off.
- **Turn it off:** unset `TKRISZTIAN95_FOCUS`, or set `"hints": "off"` to keep
  the context but hide the status lines.

## Guardrails

- The board is private when published. Never share it or change who can open
  it unless the user asks.
- Keep secrets, tokens and customer data out of the goal, scope, tree items
  and drift notes: anyone the board is shared with can read them.
- Work and personal stay apart: never link a PR or branch from one bucket's
  folder to a topic in another bucket.
- Topic text is the user's. Show a draft before writing a new goal or scope,
  and never rewrite it on your own during a refresh.
