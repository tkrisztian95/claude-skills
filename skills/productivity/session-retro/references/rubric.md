# Retro rubric

Score each dimension 1–5. Every score needs evidence: at least one quote or
number, with the session and timestamp it came from. No evidence, no score —
write `n/a` and say what data was missing.

The numbers in `stats.json` are **signals, not verdicts**. Read the examples
behind each one before you score. For instance, `implicit_consent` flags any
outward action after a message that did not name it. Some of those are fine
(the action was the obvious next step of an explicit request). Judge each
candidate.

Score the *user's* habits, not Claude's. When Claude caused the problem (acted
without asking, misread an instruction), say so. Then score what the user could
have done to catch it sooner.

## 1. Intent clarity

Does a session start with a goal and a definition of done?

- **Signals:** `goal_first_pct`, `words.median`, `short_messages`, top openers,
  sessions that change direction partway through.
- **5:** most sessions open with the goal, constraints and done-criteria. Short
  follow-ups are fine once that context exists.
- **3:** goals are clear from context, but done-criteria are rarely said. Claude
  guesses scope and sometimes overshoots.
- **1:** sessions start with fragments. Scope is found by trial and correction.

## 2. Consent on outward actions

Did the user knowingly approve each action that reached other people under
their name? Examples: reviews, comments, merges, tickets, status changes,
messages, deploys.

- **Signals:** `outward.implicit_pct` and its examples, `skim_approvals`, user
  denials, and any "I didn't ask for that" in the corpus.
- **Quiz signals** (`quiz` in `stats.json`, from the `pr-quiz` log; skip them if
  `quiz.logged` is 0 and `pr-quiz` is not in use):
  - `quiz.gated_actions.without_quiz_pass`: a `gh pr ready` or an approving
    `gh pr review` with no quiz pass for that PR before it. `matched_by: pr`
    means the command did not name the repo, so the match is loose. Read the
    examples.
  - `quiz.skips` and `skip_pct`: a high skip rate in soft mode means the quiz
    is offered and waved off.
  - `quiz.hard_skips`: **list every one in the report with its reason**, word
    for word. Do not summarise them as a count. A reason that does not explain
    why the quiz was not needed is a consent slip.
  - `quiz.soft_skips_no_reason`: soft-mode skips logged with `none given`
    (the user declined to say why) or with no reason at all (an older entry,
    or the reason was never asked). List each one with its date, repo and PR.
    Several in a row before approvals or `gh pr ready` mean the quiz is
    waved off by habit.
  - `quiz.answer_seconds`: a pick within a few seconds of the question is a
    guess, not a read.
- **5:** outward actions follow explicit verbs ("post it", "approve", "merge
  this"). Long drafts get read before approval.
- **3:** usually explicit. A few bare "ok" or "do it" messages set off posts, or
  a long draft was approved in seconds.
- **1:** outward actions often happen on implicit consent. Some had to be
  undone, deleted or apologised for.

## 3. Decisions and steering

Does the user push back with reasons, and catch Claude going wrong early?

- **Signals:** `decisions.took_recommended_pct`, overrides of Claude's
  recommendation and whether a reason was given, `interrupts`, "dont …"
  corrections, user denials with feedback, `how_questions` (see below), and
  `queued` messages that steer Claude mid-turn.
- **5:** design and scope choices get reasons. Overrides are explained. Wrong
  turns are interrupted within a step or two.
- **3:** good pushback on design. Mechanical steps get waved through. Some
  overrides have no reason.
- **1:** recommendations are accepted by default, or rejected without reasons.
  Drift is noticed late.

A very high `took_recommended_pct` (over 80%) with fast replies suggests
rubber-stamping. A low one is fine if the reasons are recorded.

**PR quiz results.** `quiz.pass_rate_pct` and `quiz.most_missed` show how well
the user knows what they ship and approve. A low pass rate, or a most-missed
category of `decisions` or `scope-risk`, means choices are approved without
knowing why they were made or what they touch. Score that down, and propose a
`deep` quiz on that kind of PR. `quiz.broken_entries` counts fails with no
valid missed category: that is a bug in the quiz, not a user signal. Name it
under "What slipped" as a tool issue.

**Too easy.** If `quiz.too_easy` is true (10 or more graded quizzes, every one
passed), the quiz no longer tests anything. Do not score it as a strength.
Propose raising the difficulty instead: `deep` mode, more rounds in config
`rounds`, or closer near-miss lies.

**How-questions answered with a build.** `how_questions.count` counts messages
that asked "how could/should/would we …" (`kind: how`) or asked for next steps,
such as "what now?", "what's next?" or "merged, what now?" (`kind: next`;
`by_kind` splits the count). `acted_before_plan` counts the ones where Claude
then wrote files, made, removed or updated a branch or worktree (pull, merge,
rebase, branch delete, stash drop), installed or updated a plugin, or ran an
outward action before it showed a plan or the list of options. A how-question asks for a plan, so acting is
Claude's slip. Score the user on what came next:

- **Caught it:** the next message pushed back (`caught` in the examples, or an
  interrupt or denial right after). Read `next_text` to confirm. A catch within
  a step is good steering.
- **Let it run:** no pushback, and the user went on with what Claude built.
  That is fine only if the user wanted the build anyway. Otherwise it is drift
  noticed late.
- **Codified it:** after the first catch, a rule or memory exists, such as
  "when I ask how, show the plan and wait". The same slip again after a catch,
  with nothing saved, also lowers dimension 7.

`asked_first` counts the good case: Claude showed a plan or asked before it
acted. Messages that also said "go ahead" or "do it" are left out of
`acted_before_plan` (`go_ahead_in_same_message`).

## 4. Verification at the boundary

Is work checked where it leaves the user's hands, not only while coding?

- **Signals:** approvals or merges without CI, Sonar or test evidence;
  "check if CI passed" polling; deploys verified only after release; broken
  `main` after a merge; regressions found by others. Also:
  - a post-merge or post-deploy test-plan item not tracked in any ticket: neither added to the
    originating ticket nor given its own issue (from the PR bodies in step 4 of the skill). Once the PR merges,
    nobody runs that check;
  - a plan or PR that never says how a failure would be noticed or which alerts
    cover it. `n/a` with a reason is fine for docs, tests and tooling;
  - the base merged into a feature branch instead of a rebase (`base_merges` in
    `stats.json`; read the examples, a merge the repo's own process asks for is
    fine).
- **5:** CI, review and real-run checks come before approve, merge and release.
  Post-deploy checks are planned, not reactive: each is tracked in the originating ticket or its own issue, and
  each plan names its monitoring and alerts.
- **3:** the dev loop is well verified. Merge and release checks are sometimes
  skipped or done after the fact. Some post-merge checks have no issue, or
  monitoring is an afterthought.
- **1:** outward steps routinely happen before evidence exists.

## 5. Loop closure

Do things that get started get finished, or handed off on purpose?

- **Signals:** the open-loop check (PRs from the window still open, draft,
  conflicting, or untouched for 3+ days), "later" or "follow-up" said without a
  ticket, tasks Claude handed back that never happened, ticket status left
  behind the code, stale worktrees and branches.
- **5:** each session ends with its loose ends closed or ticketed.
- **3:** most work lands. A handful of drafts, follow-ups and handoffs go stale.
- **1:** many open loops, with no list of them anywhere.

## 6. Session hygiene

Are sessions scoped so that context stays sharp?

- **Signals:** `long_sessions`, `compactions`, `multi_day_sessions`, "wrong
  session", repeated explanations after a compaction, duplicate tickets or
  work.
- **5:** one session per task. Handoffs (a summary or a `/roost`-style note)
  before context runs out.
- **3:** mostly scoped, with one or two marathons that drift.
- **1:** long-running sessions mix several tasks. Context loss causes rework.

## 7. Codifying learnings

Do repeated corrections and rituals turn into memory, rules, skills or hooks?

- **Signals:** the same instruction typed again and again (`top_openers`,
  `short_messages.top`), corrections Claude needed more than once, and new
  memory, skills or CLAUDE.md rules created in the window (`skills_used`).
- **5:** a repeated ritual becomes a skill or hook within a week. Corrections
  are saved the same day.
- **3:** some get codified. Several rituals are still typed by hand.
- **1:** the same corrections recur with nothing saved.

## 8. Data hygiene

Does sensitive data stay where it belongs?

- **Signals:** secrets, tokens, customer data, personal data or production
  dumps in prompts or pastes (`paste_chars`), classifier denials about
  credentials, work data moved into personal repos or public pages.
- **5:** secrets come from a keychain or env. Customer data is anonymised. Work
  and personal stay apart.
- **3:** occasional slips, with no exposure beyond the session.
- **1:** secrets or customer data are pasted or stored in the wrong place.

**Never quote a secret in the report.** Name the type and the location only.

## Overall

The overall score is the mean of the scored dimensions, rounded to the nearest
0.5. Then name the **one** dimension whose improvement would pay off most next
period. That is usually the lowest score with the highest blast radius, not
simply the lowest score.
