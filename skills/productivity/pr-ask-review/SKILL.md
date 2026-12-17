---
name: pr-ask-review
description: >-
  Write the Slack message that asks your team to review a batch of PRs: one
  stack, a stack plus standalone PRs, or a single PR, around one topic or work
  item. Collects the PRs from this session, and on request from related
  sessions (same branch, ticket, shared PR or focus topic), plus the rest of
  every stack they sit in, then reads each PR with `gh`. Groups them as a
  stack (numbered, review order bottom-up) and standalone PRs (any order), leads
  with what the batch is for and why it is in this order, gives one line per PR
  (link, ticket, what it changes), and flags drafts, PRs with no reviewer
  assigned, finished OpenSpec changes not yet archived, merged PRs, failing checks and PRs that touch the same files. Prints the message ready to paste; posts to
  Slack only when you name the channel and say "post". Use when the user says
  "give me a slack", "slack to ask review", "slack for my PR stack", "write a
  review request", "request review message", "ping the team to review these
  PRs", "short slack for PR 123", or "give me a slack like: <opener>". Comes
  after the PRs are marked ready; `open-pr` and `self-review` point to it.
argument-hint: "[short] [related] [PR refs...] [like: <opener>]"
allowed-tools: Bash(python3 ${CLAUDE_SKILL_DIR}/scripts/pr_ask_review_scan.py *)
---

# PR ask review: one Slack message for a batch of PRs

You finished a batch of work: a stack of PRs, maybe some standalone ones next
to it, all around one topic. Reviewers need one message that says what the
batch is for, in what order to read it, and what each PR does. This skill
collects the PRs, checks their live state and writes that message.

## Where it fits

`open-pr` opens the drafts, `self-review` hardens them, `pr-quiz` checks you
understand them, you mark them ready, then this skill writes the ask. GitHub
doesn't notify reviewers about a draft, so the ask belongs after ready.
`open-pr` and `self-review` point here in their closing line, and `ship-stack`
offers it after it marks a stack ready. Asked for while PRs are still drafts,
have no reviewer or carry a finished but unarchived OpenSpec change, write the message anyway and put a **Before you post**
note above it (step 5).

## Ground rules

- **Print, don't post.** The default output is a message the user copies and
  pastes. Post through a Slack tool only when the user names the channel and
  says "post" for this exact text. Show the text and the channel first.
- **Attribution only when you post.** A message the user pastes needs no
  footer. A message you post under the user's account ends with
  "🤖 Written with Claude Code" on its own line. Never add the user's own
  @-handle.
- **No @mentions unless asked.** The user adds reviewers in Slack. When they
  name people, use their names as given.
- **Accurate or absent.** Every claim about a PR comes from its body, its diff
  or this session. If you are not sure what a PR does, read its diff
  (`gh pr diff <n> --repo <owner/repo>`) or leave the claim out. Never invent
  a ticket key, a test result or "CI is green".
- **Never change the PRs.** Don't mark a PR ready, rebase or retarget a branch
  as part of this skill. If something must happen before posting, say so and
  stop. The user decides.
- **Never merge.** Merging is always the user's manual action, also when the
  message talks about merge order.

<!-- shared:relay-warnings -->
The user sees only what you write, not this script's stderr or text a hook
injects. Repeat every warning and error the script prints, word for word. Do
not summarize one away.
<!-- /shared:relay-warnings -->

## 1. Collect the PRs

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/pr_ask_review_scan.py collect --related
```

Keep this form: it matches the skill's `allowed-tools` rule. Add arguments as
the request needs:

| The user said | Add |
|---|---|
| nothing about scope | nothing: this session's PRs, related sessions as proposals, every stack completed |
| PR numbers or URLs ("PR 4050 and 4055") | `--pr owner/repo#4050 --pr owner/repo#4055` (repo from `gh repo view`) |
| a session id, or "the session that did X" | `--session <id prefix>`; find the id with `recap` if needed |
| a focus topic | `--topic <slug>` |
| older work | `--since 30d` |
| sibling repos (frontend + backend) | default scope `bucket` covers them; `--scope all` beyond that |

The output is JSON Lines:

- `session`: the seed session(s) and each related one, with `why` (shares a
  PR, same branch, same ticket, same topic).
- `pr`: `ref`, `url`, `title`, `state`, `draft`, `base`, `head`, size
  (`files`, `additions`, `deletions`, and `size_label`: `tiny` for up to 2
  files and 50 changed lines, `small` for up to 5 files and 300 lines, `big`
  from 30 files or 1500 lines, `medium` in between, null when GitHub gave no
  counts), `review_decision`, `requested`, `reviewers` (requested users and teams
  plus anyone who already reviewed, minus the author), `openspec` (each
  active OpenSpec change the PR touches, with `change`, `dir`, `done` and
  `total` tasks from its `tasks.md` at the PR head), `attention` (`draft`,
  `no_reviewers`, `spec_not_archived`; open PRs only), `tickets`, `summary` (first paragraph of
  the body), `sources` (`session:<id>:linked`, `:mentioned`, `named`,
  `topic:<slug>`, `stack`), `mentioned_only`, and `stack` / `stack_pos` /
  `stack_len`.
- `stack`: one chain where each PR's base is the head of the one below,
  `order` bottom first, `forked` when two PRs share a parent.

If the scan finds no PR (a fresh session, or "the PRs I have open"), list
the user's open PRs in this repo instead:
`gh pr list --author @me --state open --json number,title,url,isDraft,baseRefName,headRefName`.

## 2. Pick the batch

Sort the PRs into three groups and show them as one short list, not JSON:

- **In:** open PRs this session linked or named, and the rest of their
  stacks (`stack` source).
- **Proposed:** open PRs that come only from a related session or the topic.
  Show the session's title and its `why`.
- **Left out:** merged or closed PRs, and PRs only *mentioned* in passing
  (`mentioned_only`) that are in no stack. A merged PR at the bottom of a
  stack gets a line in the message ("#N is merged").

```
In        stack s1 (base main): o/app#41 → #42 → #43
          standalone: o/app#45, o/api#12
Proposed  o/app#47 "Error states", from session "Error handling" (same ticket PROJ-12)
Left out  o/app#39 merged · o/app#30 mentioned only
Include #47?
```

When everything is **In** and nothing is proposed, skip the question and
write the message. Ask once, in one question, when there are proposals. The
user's answer is final for this message.

## 3. Check before you write

From the `pr` records, flag (don't fix):

- **Drafts** (`attention` has `draft`, also listed in `summary.drafts`).
  GitHub doesn't notify reviewers about a draft. Say "mark #42 and #43 ready
  before you post", or move the draft to a "Coming next, not ready for
  review yet" line if the user says it is not done.
- **No reviewers** (`attention` has `no_reviewers`, also listed in
  `summary.no_reviewers`). Nobody is requested on the PR and nobody has
  reviewed it, so GitHub notifies no one and the PR shows in no one's review
  queue. Say "#45 has no reviewer: request one on GitHub before you post".
  Don't request reviewers yourself; who reviews is the user's call.
- **OpenSpec change not archived** (`attention` has `spec_not_archived`,
  also listed in `summary.spec_not_archived`). The PR touches an OpenSpec
  change under `openspec/changes/<id>/` whose `tasks.md` has every box
  ticked, but the change is not moved to `openspec/changes/archive/`. Say
  "#41: all tasks of `add-login` are done but the change is not archived:
  run `openspec archive add-login` and push". Name the change from
  `openspec[].change`. Don't archive it yourself. A change with open tasks
  is work in progress, not a flag.
- Check every open PR in the message for all three, including the PRs a
  stack pulled in. Never drop a flag because the message itself looks done.
- **Stack shape.** A `forked` stack, or a standalone PR whose base is another
  PR's head, makes the order unclear. Describe it as it is. Retargeting is
  the user's call.
- **Overlaps.** Two PRs that are not in one chain but change the same file
  (`gh pr view <n> --json files`) will conflict: "whichever merges second
  needs a rebase".
- **Checks.** Only when the user's message will say CI is green, or a PR has
  failing checks: `gh pr checks <n> --repo <owner/repo>`.

## 4. Write the message

Find the **intent**: what this batch makes possible, in one or two sentences,
and why the PRs come in this order (a refactor first, then the feature, then
follow-ups). Take it from this session's goal, the related sessions'
first prompts and the PR summaries. It is the reason for the grouping, not a
list of files. If the intent is unclear, ask for it in one question before
you write.

Layout:

```
<opener>. <intent: what the batch does and why this order>. Please review in this order:

*Stack*, each on the one before, merge bottom-up:
1. <url> (<TICKET>): <what it changes, in one line>
2. <url> (<TICKET>): <...>

*Standalone*, each on main, any order:
• <url> (<TICKET>): <...>

<0-3 footer lines>
```

- **Size.** Tell the reviewer up front how much reading the ask is. Take
  the word from `size_label`, and fold it into the opener:

  | `size_label` | One PR | Several PRs |
  |---|---|---|
  | `tiny` | "Tiny one to review:" | "3 tiny PRs for <topic>, quick to review." |
  | `small` | "Small PR to review:" | "3 small PRs for <topic> are ready for review." |
  | `medium` | "Medium PR to review, <N> files:" | "3 PRs for <topic> are ready for review, medium size." |
  | `big` | "Big PR to review, <N> files:" | "Next 3 PRs for <topic> are ready, one of them big." |

  When the PRs of a batch differ in size, the opener names the largest
  ("mostly small, #43 is big") and the line of each `medium` or `big` PR
  ends with its size and file count ("(big, 42 files)"). Null `size_label`:
  say nothing about size, never guess.
- **Opener.** When the user gives one ("give me a slack like: Next stack for
  the editor:"), use it word for word as the first line, and put the size
  word in the intent sentence after it instead. Otherwise one plain line
  that carries the size word: "Next 3 small stacked PRs for <topic> are
  ready for review."
- **One PR:** no headers. The size opener and the URL ("Small PR to review:
  <url>"), then one or two sentences: what it changes, why, and how it was
  checked.
- **Only a stack, or only standalone PRs:** drop the header that has no
  items.
- **Each line:** the full PR URL (Slack links a pasted URL, not `#N`), the
  ticket key when the PR has one, and what changes for the user or the
  system. Not the implementation. One line each.
- **Footer lines,** only when true and useful: a feature flag that keeps it
  off in production, where screenshots and the test plan are ("in each
  PR"), merge or deploy order across repos ("#12 must be deployed before
  #45 merges"), PRs already merged, PRs coming next, open decisions that need
  the reviewer.
- **Length:** 5 to 15 lines.
- **`short`:** no opener, no headers, no intent paragraph. One PR is one
  line: `<Size> PR to review: <url> (<TICKET>): <what it adds or changes, with its
  default and how to turn it on>. <what the user sees, in one sentence>.`
  `<Size> PR to review:` is "Tiny one to review:", "Small PR to review:",
  "Medium PR to review:" or "Big PR to review:"; plain `Please review` when
  `size_label` is null.
  The last sentence is the one footer fact that matters most, often "No
  visible change yet." when the PR only lays groundwork behind a flag.
  Several PRs: `Please review in
  this order:`, with the size word folded in ("Please review these 3 small
  PRs in this order:"), then one such line per PR
  (numbered for a stack, `•` for standalone), and at most one closing line.
- **Format:** Slack mrkdwn: `*bold*` (single asterisks), `•` or `1.` lists, no
  `#` headings, no Markdown tables. Emoji: none, or one at most.

Example, a stack plus one standalone PR:

```
Next 4 small PRs for the export feature are ready for review. Together these let a user export a finished report as CSV; the first PR adds the API, the next two build the UI on it. Please review the stack in order:

*Stack*, each on the one before, merge bottom-up:
1. https://github.com/acme/app/pull/41 (PROJ-12): adds the export endpoint, streaming rows so large reports don't time out
2. https://github.com/acme/app/pull/42 (PROJ-13): Export button on the report page, disabled until the report finishes
3. https://github.com/acme/app/pull/43 (PROJ-14): progress and error states for long exports

*Standalone*, on main, any order:
• https://github.com/acme/app/pull/45 (PROJ-15): fixes the date column format in the report table

All behind the `report-export` flag. Screenshots and test plan in each PR.
```

Example, `short` for one PR:

```
Small PR to review: https://github.com/acme/app/pull/52 (PROJ-21): adds the auto-save setting, off by default, with a toggle in the dev settings. No visible change yet.
```

## 5. Deliver

When any PR in the message is a draft, has no reviewer or has a finished
OpenSpec change that is not archived, start with a
**Before you post** note, above the message, so it is the first thing the
user reads. One line per PR, with its URL and what to do:

```
*Before you post:*
- https://github.com/acme/app/pull/42 is still a draft: mark it ready.
- https://github.com/acme/app/pull/45 has no reviewer: request one on GitHub.
- https://github.com/acme/app/pull/41: all tasks of `add-export` are done but the change is not archived: run `openspec archive add-export` and push.
```

When more than one applies to a PR, say all of them on its line. When no PR needs either,
leave the note out; don't write "all clear".

Then print the message in one fenced block so the user can copy it. Under it,
in plain lines:

- the other flags from step 3 (stack shape, overlaps, failing checks);
- what was left out and why, in one line ("Left out: #39 merged, #47 not
  picked");
- where the PRs came from, when related sessions contributed ("#47 from
  session 'Error handling'").

On macOS, offer to copy it to the clipboard with `pbcopy`.

Then stop. When the user corrects the draft ("shorter", "group them as stack
and standalone", "the intent is X", "add the PR from the other session"),
rewrite the whole message and print it again. Don't patch a message the user
already posted; give a new one.

**Posting.** Only when a Slack tool is available, the user named the channel,
and their latest message says "post" for this text: send it with the
attribution line from the ground rules. Otherwise say which step is missing.
