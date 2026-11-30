---
name: pr-quiz
description: >-
  Check that you understand a pull request before you act on it, with a "3
  truths and 1 lie" quiz. Claude reads the diff, the PR body, the linked ticket
  and its acceptance criteria, the review threads and this session's decisions.
  It writes 4 statements, one each on behaviour, scope and risk, decisions, and
  verification. Exactly 1 is a plausible near-miss lie. A read-only subagent
  checks every statement against the evidence before you see the quiz. You pick
  the lie, and the reveal shows the evidence for each statement; a miss leads to
  a harder round on that category. Use it before you mark your own PR ready,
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
ready, approve it, or merge it. Each round has 4 statements about the PR, and
exactly 1 is false. The user finds the lie. The reveal shows the evidence for
all 4, so a right pick confirms the understanding and a wrong one fixes it.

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
  - `review`: someone else's PR before you approve it, logged as `kind=review`;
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
- **`soft`:** offer the quiz. The user may skip it. Log a skip with
  `--result skip`. A reason is optional.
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
  "later" or "ok". On a rejection, show the message and ask again once. If the
  second reason is also rejected, the gate stays closed.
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

## 5. Write a round

A round has 4 statements, labelled A–D. Each has one category, in this order:

| Label | Category | What it tests |
| ----- | -------- | ------------- |
| A | behaviour | what the code does now: conditions, inputs, outputs, error paths |
| B | scope-risk | what the PR touches and what it leaves alone, and what could break |
| C | decisions | why it was built this way: trade-offs, rejected options, ticket intent |
| D | verification | tests, monitoring and alerts, and post-merge checks with their tracking |

Exactly 1 statement is false. Pick its position with this command, not by
choice:

```bash
python3 -c 'import random;print(random.randint(1,4))'
```

1 is A and 4 is D.

**The lie is a plausible near-miss:**

- a wrong condition (`>=` instead of `>`, "on retry" instead of "on the first
  call");
- a wrong file or function;
- a missing edge case ("handles empty input" when it does not);
- scope the PR does not have ("also migrates the old rows");
- or a wrong reason for a decision.

It must be false by the evidence, not by opinion.

**All 4 must look alike.** Before you go on, check these points:

- Their lengths are within about 20% of each other.
- Each one is equally specific: each names a file, a function, a condition or
  a number.
- Hedging words ("usually", "mostly", "should") are in all 4 or in none.
  "Never", "always" and "only" are not only in the lie.
- The lie is not the only negative sentence, and not the only one about a test.
- Each statement can be checked against the evidence file, and tests what
  matters for the decision. Line numbers and variable names are not quiz
  material.

Keep a private answer key: the lie's label and the evidence for each statement
(`file:line`, ticket text or commit).

## 6. Verify before showing

Never show an unverified quiz. Spawn **one read-only subagent**. Give it the
path of the evidence file, the PR, and the 4 statements with their labels. Do
**not** tell it which one is the lie, or that exactly one is false. Ask it to:

> For each statement A–D, decide if it is true or false using only the evidence
> and the repository (read-only: no edits, no commands that change anything).
> Return one line each: `<label>: true|false — <file:line, ticket quote or
> commit> — <one-sentence reason>`.

Compare its labels with your answer key:

- **Match:** exactly 1 false, and it is your lie. Show the quiz.
- **Mismatch:** a "truth" is false, the lie is true, or there are 0 or 2+
  false statements. Regenerate the round with a new random position. You may
  regenerate **at most twice**.
- **Third mismatch:** tell the user "I couldn't verify a quiz for this PR", say
  what disagreed, and stop. Log nothing. In hard mode the gate stays closed.
  The user can ask again, skip as section 3 allows, or change the mode.

## 7. Ask

1. Run `date +%s` just before the question.
2. Ask with `AskUserQuestion`:
   - one question, single select;
   - question text: "Which statement is the lie?";
   - 4 options, labels `A`–`D`, each description the statement word for word as
     verified.
3. Run `date +%s` again when the answer comes back. The difference is that
   question's answer time.

If the user types something else instead of picking:

- a wish to skip: handle it as section 3 says;
- anything else: answer briefly and ask the same question again.

## 8. Reveal

Show all 4 statements, each with:

- **TRUE** or **FALSE**;
- its category;
- the evidence: `file:line`, a ticket quote or a commit.

For the lie, also say what is actually true.

- **Right pick:** the round is passed.
- **Wrong pick:** explain in 2–3 sentences why the picked statement is true and
  where the lie goes wrong. Then run a **harder follow-up round** on the missed
  category (the lie's category):
  - all 4 statements are on that category;
  - the near-misses are closer;
  - verify it as in section 6 and ask as in section 7.

  A missed round counts as passed when its follow-up is passed. There is only
  one follow-up for each missed round. If the follow-up is missed too, the
  quiz is failed. Reveal it, and stop.

Run the planned number of rounds. In `deep` mode the third round has 2
statements on decisions and 2 on scope-risk. Use the same verification, and
pick the lie's position with the same command.

## 9. Log the result

Log every outcome: a pass, a fail, or a skip.

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/pr_quiz.py" log --repo <owner/name> --pr <n> \
  --head-sha <headRefOid> --mode <gate mode> --result pass|fail|skip \
  --rounds <rounds asked, follow-ups included> --missed <categories of missed lies, comma-separated> \
  --answer-seconds <mean seconds per question> --kind author|review [--reason "<user's words>"] \
  --cwd "$PWD"
```

- `--kind review` is for `review` mode, or for any PR the user did not write.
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
- Never write or paraphrase a skip reason for the user.
- Pick the lie's position with the random command, every round.
- Log every pass, fail and skip.
