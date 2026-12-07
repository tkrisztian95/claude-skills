---
name: pr-quiz
description: >-
  Check that you understand a pull request before you act on it, with a "3
  truths and 1 lie" quiz. Claude reads the diff, the PR body, the linked ticket
  and its acceptance criteria, the review threads and this session's decisions.
  Each round is about one change in the PR (its focus), and it has 4
  statements on that change: behaviour, scope and risk, decisions, and
  verification. Exactly 1 is a lie, drawn and sealed by a script so the lie's
  position never shows before you pick. The first lies are clear mistakes that
  matter; they get closer only after right picks. Each statement points to the
  file and function (or ticket section) to read. A read-only subagent checks
  every statement against the evidence before you see the quiz. You pick the
  lie, and the reveal teaches: why each statement is true or false, the
  evidence, a takeaway. A wrong pick is named as yours and followed by a round
  on the same focus at the same level. Use it before you mark your own PR ready,
  before you approve someone else's PR, or on a Jira or Linear ticket's PR.
  Modes: quick, deep, review. A per-repo gate (off / soft / hard, with rules on
  size, paths and labels) decides whether the quiz is offered or required.
  Results go to a local log that session-retro reads. The quiz is never posted.
  Use when the user says "quiz me on this PR", "pr-quiz", "test my
  understanding", "do I understand this change", "3 truths 1 lie", "make
  pr-quiz hard", "turn the quiz off for this repo", or is about to approve a PR
  or mark one ready.
argument-hint: "[PR number|URL|ticket key] [quick|deep|review]"
---

# PR quiz — 3 truths and 1 lie

A long PR summary is easy to approve in seconds without reading it. This skill
makes the user show they understand the change before they act on it: mark it
ready, approve it, or merge it. Each round has 4 statements about one change
in the PR, and exactly 1 is false. The user finds the lie. The reveal explains
all 4 with their evidence, so a right pick confirms the understanding and a
wrong one teaches it. The quiz is a way to learn the PR, not a test to trip
the user up.

**Who does what.** Claude writes the quiz. The user answers it. Every pick is
the user's pick. In chat, say "you picked", "your pick" and "you got it
right" or "the lie was C". Never "I missed", "I got it wrong", "my mistake",
"we missed" or an apology for a wrong pick: Claude did not answer the
question, and a wrong pick is not Claude's error.

**Private.** The quiz, the answers and the log are for the user only. Never post
any of it to a PR, a review, a ticket, a chat or a page. The log stays on this
machine.

The resolver script is `${CLAUDE_SKILL_DIR}/scripts/pr_quiz.py` (Python 3,
standard library). Below it is called `pr_quiz.py`. Every command prints one
JSON object. An error prints `{"error": "<code>", "message": "..."}` and exits
1. Show the message to the user, and do not guess past it.

## 1. Arguments

- **Target** (first argument):
  - a PR number or URL;
  - a ticket key such as `PROJ-123` (Jira) or `ENG-42` (Linear);
  - nothing: the current branch's PR.
- **Quiz mode** (second argument):
  - `quick`: 1 round;
  - `deep`: 3 rounds, and the last one is on decisions and scope-risk;
  - `review`: someone else's PR before you approve it. The log's `kind`
    comes from the PR's author, not from this mode (section 10);
  - no mode: the round count comes from config `rounds[<gate mode>]`.

## 2. Find the PR

- **PR number or URL.** Get the repo with `gh repo view --json nameWithOwner
  --jq .nameWithOwner`, or take it from the URL.
- **Ticket key.** Use the tracker tool or CLI that is available: a Jira skill
  or `acli`, or a Linear MCP tool. Never hardcode a site or a project. Read
  the ticket's description and acceptance criteria. Then find its PR from the
  ticket's links, or with `gh pr list --state open --search "<KEY>"`. If there
  is more than one PR, ask which one.
- **Nothing.** Run `gh pr view --json number,url`. If the branch has no PR, quiz
  on `git diff <base>...HEAD`. Then there is no gate and nothing to log, so
  say so.

Get the PR facts:

```bash
gh pr view <n> --repo <owner/name> \
  --json number,url,title,body,author,headRefOid,baseRefName,labels,additions,deletions,files
```

Keep `headRefOid` (the head SHA). A pass is valid only for this SHA.

## 3. Resolve the gate

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/pr_quiz.py" mode --repo <owner/name> --pr <n> --cwd "$PWD"
```

<!-- shared:relay-warnings -->
The user sees only what you write, not this script's stderr or text a hook
injects. Repeat every warning and error the script prints, word for word. Do
not summarize one away.
<!-- /shared:relay-warnings -->

It prints `mode`, the `matched_rules`, `rounds` for that mode and the PR facts.

- **`off`:** say the gate is off for this PR, and name the rule that turned it
  off. If the user asked for the quiz directly, run it anyway. If another skill
  sent you here, stop.
- **`soft`:** offer the quiz. The user may skip it. A skip before an
  approving review or `gh pr ready` needs a short reason. Ask once, in one
  line: "Why is the quiz not needed here?" Pass the answer word for word as
  `--reason`, with `--result skip`. Any short reason is fine in soft mode. If
  the user declines or says nothing useful, don't ask again: log `--reason
  "none given"` and let them go on. Never write a reason for them.
  `pr_quiz.py log` rejects a soft skip with no `--reason` at all.
- **`hard`:** the user must pass the quiz on this head SHA before marking the
  PR ready or approving it. First run `pr_quiz.py status --repo <owner/name>
  --pr <n>`. If `satisfied` is already true, say how (`via`: `pass` or `skip`)
  and offer the quiz anyway. A hook can enforce the hard gate on `gh pr ready`
  and on an approving review when it is turned on. This skill does not block
  anything. It explains the gate and runs the quiz.

**Skip in hard mode.** The config key `allow_skip_in_hard` decides (default
`false`). `pr_quiz.py config` shows the effective value.

- **`"never"`:** no skip. Do not offer one. Say the quiz is required for this
  PR. `pr_quiz.py log` rejects a hard-mode skip, and `status` ignores every
  skip, old ones too. Only a pass opens the gate.
- **`false`:** a skip needs a reason in the user's own words. Ask: "Why is the
  quiz not needed for this PR? Your words go into the log as written." Pass the
  answer word for word as `--reason`. Never write, complete or paraphrase a
  reason yourself, and never suggest one. `pr_quiz.py log` rejects reasons
  under 10 characters and generic ones such as "skip", "no time", "n/a",
  "later" or "ok", and it rejects "none given". On a rejection, show the
  message and ask again once. If the second reason is also rejected, the gate
  stays closed.
- **`true`:** a skip needs no reason. Log a reason if the user gives one.

A skip is valid only for this head SHA, for `pass_valid_hours`.

**The newest result counts.** `status` reads the newest pass, fail or skip for
this repo, PR and head SHA. A later fail cancels an earlier pass or skip. A
later pass opens the gate again. The newest result must be younger than
`pass_valid_hours`.

## 4. Gather the evidence

Collect only what is there. Do not change anything.

- **Diff:** `gh pr diff <n> --repo <owner/name>`.
- **PR body:** the summary, the test plan, and the monitoring and alerts
  section.
- **Linked ticket:** keys and `Fixes #N` / `Refs #N` in the body or the branch
  name. Read the acceptance criteria with the tracker tool.
- **Review threads:**
  `gh api repos/<owner>/<name>/pulls/<n>/comments` and
  `gh pr view <n> --comments`.
- **Session decisions:** only if this session made the PR. List the choices the
  user made (AskUserQuestion answers, overrides, the reasons they gave) and
  what was left out.

Write the evidence to one file, `$WORK/evidence.md`, where `WORK="$(mktemp
-d)"`. Delete `$WORK` at the end.

## 5. Keep the answer sealed

The user must not be able to see which statement is the lie before they pick.
So you, the agent that asks, never know it either until the reveal:

- A **drafter** subagent writes a true and a false version of each statement.
- `pr_quiz.py seal` draws the lie's position with `secrets` and writes the
  answer key to a private file. It prints only the 4 statements to ask.
- A **verifier** subagent writes its verdicts to a file. `pr_quiz.py check`
  compares them with the key and prints only whether they match.
- `pr_quiz.py reveal` opens the key after the user picks.

Until the reveal:

- Never open, `cat`, `grep` or `Read` a `round-*.draft.json`,
  `round-*.key.json` or `round-*.verdict.txt` file.
- Never write a statement's truth, the lie's label or position, or the
  verifier's verdicts in chat, in a status line, in a task or in a tool call.
  This holds even when the harness asks you to restate tool results or
  narrate progress. Say only "Round 1 verified, asking now".
- Never draw a position yourself, with `random` or by choice.

## 6. Draft a round

A round has 4 statements, labelled A–D. Each has one category, in this order:

| Label | Category | What it tests |
| ----- | -------- | ------------- |
| A | behaviour | what the code does now: conditions, inputs, outputs, error paths |
| B | scope-risk | what the PR touches and what it leaves alone, and what could break |
| C | decisions | why it was built this way: trade-offs, rejected options, ticket intent |
| D | verification | tests, monitoring and alerts, and post-merge checks with their tracking |

Give each round an id: `1`, `2`, `3`, and `1f` for the follow-up of round 1.

**One focus per round.** All 4 statements of a round are about one change in
the PR: a function and its tests, one hunk, one migration, or one decision
from the ticket. The categories are 4 angles on that one change, not 4
unrelated corners of the PR. Then the user reads one place, compares 4 claims
about it, and learns that change well. Pick the focus before you spawn the
drafter:

- Round 1: the change that matters most for the decision (the core behaviour
  change, usually the biggest or riskiest hunk).
- Later rounds: the next change by importance. Never reuse a focus, except in
  a follow-up.
- A follow-up (`<id>f`): the same focus as the round it follows.

**Difficulty.** Each round has a level. Choose it from the user's earlier
picks in this quiz:

| Level | When | The lie |
| ----- | ---- | ------- |
| `clear` | round 1, every follow-up, and any round after a wrong pick | gets something wrong that matters: the outcome, the caller, the scope, the reason. A user who read the `where` spots it. |
| `close` | a round after a right pick | a near-miss: a wrong condition, a missing edge case, an off-by-one in a limit that matters. |

Never go to `close` after a wrong pick, and never make a follow-up harder than
the round it follows.

Spawn **one drafter subagent** per round. Give it the evidence file path, the
draft path `$WORK/round-<id>.draft.json`, the focus, the level, the 4
categories in label order, and the rules below. For a follow-up, also give it
the missed round's revealed statements and lesson, so it can test the same
idea from a new angle without repeating a statement. Ask it to:

> Write `<draft path>` as JSON:
> `{"focus": "...", "slots": [{"category": "...", "where": "...", "truth":
> {"text": "...", "evidence": "...", "why": "..."}, "lie": {"text": "...",
> "evidence": "...", "actual": "...", "why": "..."}}, ...]}`, 4 slots in label
> order A–D. `focus` is the change given to you, in one short line. For each
> slot write one true statement and one lie at the given level, on that slot's
> category, both about the focus and the same place. `where` is that place,
> written so the user can open it and read the code around it (see "Pointers"
> below); the truth and the lie share it. `evidence` is `path:line`, a ticket
> quote or a commit; for the lie, `actual` says what is really true. `why` is
> one plain sentence that teaches: for the truth, why it holds and why it
> matters; for the lie, what it gets wrong and how to see that at the `where`.
> Follow the rules for pointers, lies and alike statements below. Read only:
> change nothing but the draft file. Reply with the single word `written` and
> nothing else. Never quote a statement in your reply.

**Pointers.** Every slot has a `where`, shown under the statement, so the user
can find the code and read the surrounding lines before they answer:

- **About code:** the repo-relative path and the enclosing function, method,
  class, component or module, for example
  `packages/api/src/retry.ts › withRetry()` or
  `services/billing/invoice.py › InvoiceBuilder.total`. Add `:line` when the
  function is long. Never just a directory, a bare file name, or a package.
- **About a test:** the test file and the test or `describe` name.
- **Not about code** (a decision, a ticket's intent, monitoring): the ticket
  key and the part of it (`PROJ-123 › Acceptance criteria`), the PR body
  section (`PR body › Monitoring and alerts`), or the review thread
  (`review thread on src/x.ts › parse()`).

The statement and its `where` must agree: the statement is about the code at
that place. The truth and the lie of a slot are about the same place, so the
pointer never tells them apart. Every `where` is on the round's focus: the
focus's code, its test, or the ticket or PR body section about it.

**The lie is plausible, at the round's level:**

- `clear`:
  - a wrong outcome ("returns the cached value" when it refetches);
  - a wrong caller or callee ("called from the save handler" when only the
    autosave timer calls it);
  - scope the PR does not have ("also migrates the old rows");
  - a wrong reason for a decision.
- `close`:
  - a wrong condition ("on retry" instead of "on the first call", `>=`
    instead of `>` where that boundary matters);
  - a missing edge case ("handles empty input" when it does not).

It must be false by the evidence, not by opinion. At either level it tests
something that matters for the decision, never trivia.

**All statements must look alike.** Any slot's lie can be asked next to any
other slots' truths, so these points hold for the truth and the lie of every
slot:

- Their lengths are within about 20% of each other.
- Each one is equally specific: each names a function, a condition, a value
  or a number.
- Hedging words ("usually", "mostly", "should") are in all or in none.
  "Never", "always" and "only" are not only in the lies.
- A lie is not more negative than its truth, and not the only one about a
  test.
- Each statement can be checked against the evidence file, and tests what
  matters for the decision. Line numbers and variable names are not quiz
  material.

Then seal the round:

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/pr_quiz.py" seal --work "$WORK" --round <id>
```

It prints the round's `focus` and the 4 statements with their labels,
categories and `where`, and nothing about which one is false. On `bad_draft`, send the message back to the drafter
once.

## 7. Verify before showing

Never show an unverified quiz. Spawn **one read-only verifier subagent**. Give
it the evidence file path, the PR, the 4 sealed statements with their labels
and `where`, and the verdict path from the `seal` output. Do **not** say that exactly one is
false. Ask it to:

> For each statement A–D, decide if it is true or false using only the evidence
> and the repository (read-only: no edits, no commands that change anything).
> Start at each statement's `where`. If the `where` does not exist or is not
> where the statement's subject is, mark that statement false and say so.
> Write one line each to `<verdict path>`: `<label>: true|false — <file:line,
> ticket quote or commit> — <one-sentence reason>`. Reply with the single word
> `written` and nothing else. Never put a verdict in your reply.

Then run:

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/pr_quiz.py" check --work "$WORK" --round <id>
```

- **`"match": true`:** the verifier found exactly the sealed lie false and the
  3 truths true. Show the quiz.
- **`"match": false`:** the round is thrown away and is never asked. Say only
  "Round <id> did not verify, drafting it again" in chat. Send the
  `disagree` lines to a new drafter so it can fix those slots, then seal again
  (a new draw) and verify again. You may redraft **at most twice**.
- **Third mismatch:** tell the user "I couldn't verify a quiz for this PR", say
  what disagreed, and stop. Log nothing. In hard mode the gate stays closed.
  The user can ask again, skip as section 3 allows, or change the mode.

## 8. Ask

1. Run `date +%s` just before the question.
2. Ask with `AskUserQuestion`:
   - one question, single select;
   - question text: "Which statement is the lie?";
   - 4 options, labels `A`–`D`; each description is the sealed statement word
     for word, then a new line `Where: <where>`.

   The option boxes can be narrow. Just before the question, print the round
   header `Round <id> — <focus>`, then the 4 statements in chat, each as
   `**A** <statement>` with `↳ <where>` on the next line, so the pointers are
   easy to copy. Print them exactly as sealed: no comment, no order change, no
   emphasis on one.
3. Run `date +%s` again when the answer comes back. The difference is that
   question's answer time.

If the user types something else instead of picking:

- a wish to skip: handle it as section 3 says;
- anything else: answer briefly and ask the same question again. Do not hint
  at the answer.

## 9. Reveal

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/pr_quiz.py" reveal --work "$WORK" --round <id> --pick <A-D>
```

It prints `picked_by: "user"`, the user's `pick`, the lie's label, whether
the pick was `correct`, a `feedback` line, the `focus`, every statement with
`true`, `evidence` and `why`, the lie's `actual`, and on a wrong pick the
`missed_category`.

**Open with `feedback`, word for word.** It is written to the user ("You
picked B, but B is true. The lie was D …"), because the user made the pick.
Keep that voice for the whole reveal: "you picked", "your pick". Never write
as if Claude answered: no "I missed", "I got it wrong", "my mistake", "we
missed", and no apology for the user's pick.

Then teach. Show all 4 statements, the user's pick first, each with:

- **TRUE** or **FALSE**, and "(your pick)" on the one the user picked;
- its category and its `where`;
- its `why`, the lesson in one sentence;
- the evidence: `path:line` with the function or module, a ticket quote or a
  commit.

For the lie, also say what is actually true (`actual`). End the reveal with
**Takeaway:** one or two sentences, in your own words, on what this round
shows about the focus. On a wrong pick, the takeaway names what made the
picked statement true and what to look for at the lie's `where` next time.

- **Right pick:** the round is passed. The next round may be `close` (see
  section 6).
- **Wrong pick:** run a **follow-up round** (id `<id>f`) so the user can apply
  the lesson right away:
  - the same focus as the missed round;
  - all 4 slots on `missed_category`;
  - level `clear`, never harder than the missed round;
  - new statements that test the same idea from a new angle, never a repeat
    of a statement the user has just seen;
  - draft and seal it as in section 6, verify it as in section 7 and ask as
    in section 8. Before you ask, say in one line that this round checks the
    lesson just shown.

  A missed round counts as passed when its follow-up is passed. There is only
  one follow-up for each missed round. If the follow-up is missed too, the
  quiz is failed. Reveal it, teach it the same way, and stop.

Run the planned number of rounds. In `deep` mode the third round has slots
A and B on decisions and C and D on scope-risk. Draft, seal and verify it the
same way.

**At the end**, after the last reveal, list the takeaways of every round in
order, one line each with its focus, so the user leaves with a short summary
of the PR. It stays in chat, like the rest of the quiz.

## 10. Log the result

Log every outcome: a pass, a fail, or a skip.

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/pr_quiz.py" log --repo <owner/name> --pr <n> \
  --head-sha <headRefOid> --mode <gate mode> --result pass|fail|skip \
  --rounds <rounds asked, follow-ups included> --missed <categories of missed lies, comma-separated> \
  --answer-seconds <mean seconds per question> [--reason "<user's words>"] \
  --cwd "$PWD"
```

- **Kind is decided by the script, not by you.** Leave `--kind` out. The
  script compares the PR author (`gh pr view --json author`) with the
  signed-in user (`gh api user`): the same login logs `kind: author`, another
  login logs `kind: review`. It does not depend on the quiz mode, or on which
  skill ran earlier in the session (`self-review` on your own PR, then
  `pr-review` on a teammate's, is still `review` for the teammate's). Pass
  `--kind author|review` only when the script fails with `kind_unknown`
  (`gh` cannot tell). If it prints a warning that it ignored your `--kind`,
  repeat the warning.
- `--reason` is required for a skip in `soft` mode (the user's line, or
  `none given`), and for a skip in `hard` mode as section 3 says.
- `--missed` is empty on a clean pass. A fail always has at least one category.
- The log is `${SESSION_RETRO_DIR:-~/.claude/retros}/quiz.jsonl`. The
  `session-retro` skill reads it for pass rate, skips, answer speed, the
  category missed most, and approvals with no quiz.

After the log, tell the user what the gate allows now. For example: "Passed
for head `abc1234`. Valid for 24 h, or until the next push or a later fail."

## Changing the config

Requests such as "make pr-quiz hard" or "turn the quiz off for this repo"
change the base mode of one scope:

- **user:** `~/.claude/pr-quiz.json`, for every repo;
- **project:** `<repo root>/.claude/pr-quiz.json`, for this repo; it wins
  over user.

Show the change first, then write it only on the user's OK:

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/pr_quiz.py" config --scope project --set-mode hard --dry-run --cwd "$PWD"
# show "before" and "after"; then, on OK:
python3 "${CLAUDE_SKILL_DIR}/scripts/pr_quiz.py" config --scope project --set-mode hard --cwd "$PWD"
```

`config` with no flags shows the effective config and where each layer came
from. The `PR_QUIZ_MODE=off|soft|hard` environment variable overrides the base
mode of both files, and rules still apply on top.

When the user changes the mode, mention that rules can set the mode by size,
paths, labels or base branch. Show the shipped example,
[assets/pr-quiz.example.json](./assets/pr-quiz.example.json):

```json
{
  "mode": "soft",
  "rules": [
    {"when": {"max_changed_lines": 20}, "mode": "off"},
    {"when": {"min_changed_lines": 400}, "mode": "hard"},
    {"when": {"paths": ["**/migrations/**", "**/auth/**"]}, "mode": "hard"},
    {"when": {"labels": ["risk:high"]}, "mode": "hard"}
  ],
  "pass_valid_hours": 24,
  "rounds": {"soft": 1, "hard": 3},
  "allow_skip_in_hard": false
}
```

How the config works:

- **Rules run in order.** Every rule that matches applies, so the last match
  wins.
- **The keys of one `when` must all match.** The keys are:
  - `min_changed_lines` and `max_changed_lines`: additions plus deletions;
  - `min_files`;
  - `paths`: fnmatch globs; it matches when any changed file matches;
  - `labels`: it matches when any PR label matches;
  - `base`: the base branch name.
- **`allow_skip_in_hard`** is `false` (skip with a reason), `true` (skip
  without a reason) or `"never"` (no skip). Any other value counts as `false`,
  and `config` reports it under `invalid`.
- **Rules add up across files.** The rules list is the user rules followed by
  the project rules, in that order. When a user rule and a project rule both
  match, the project rule is later, so it wins.
- **Other keys: project overrides user, key by key.** `rounds` merges one
  level deep. Edits to rules, `pass_valid_hours`, `rounds` or
  `allow_skip_in_hard` are JSON edits: show the diff and write only on the
  user's OK.

## Rules

- Never post the quiz, the answers or the result anywhere.
- Never show a quiz the subagent did not verify.
- Never reveal or hint which statement is the lie before the user picks: not
  in chat, not in a status line, not in a tool call. Seal every round with
  `pr_quiz.py seal`, and never open a draft, key or verdict file before the
  reveal.
- Never write or paraphrase a skip reason for the user.
- The user picks; Claude only writes the quiz. Never word a reveal as if
  Claude missed the answer or made the user's pick.
- Log every pass, fail and skip.
