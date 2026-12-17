# Re-checking and scoring findings

A lens agent is told to find problems, so it leans toward finding them. Its
findings are claims, not facts. This file covers the step after the merge: give
each serious finding to a **separate** read-only checker agent, which tries to
prove or disprove it from the code, then score what survives.

## Which findings get a checker

- **Blocking** and **Should fix** findings: always, inside the agent budget.
- **Nits** and **Open questions / coverage**: no checker. They keep verdict
  `UNCHECKED` and the orchestrator scores them.
- Findings from the built-in `/code-review`: the same rules. Its own filter does
  not replace this step.

## Grouping and the agent budget

Group the findings by file: **one checker per file**, which checks every finding
in that file, each one on its own. The whole run, lenses plus checkers, uses
**at most 10 agents**. The skip check and triage helpers do not count.

1. Checker slots = 10 minus the lens agents you started. The lens agents are
   capped at 6 (see SKILL.md), so there are always at least 4.
2. Order the files by their most severe finding: Blocking first, then Should
   fix, then the number of findings.
3. Give each file a slot in that order. When files are left over, put two small
   files (one or two findings each) into one checker before you leave anything
   unchecked.
4. Whatever does not fit keeps verdict `UNCHECKED`. Name each one in the
   report's "Not re-checked" line. Never present an unchecked finding as checked.

## What a checker gets, and what it does not

Give the checker:

- the PR title and body (the author's intent);
- `$base` (`origin/<baseRefName>`) and `$head` (the PR's `headRefOid`), and
  whether the working tree is at `$head` (see SKILL.md, "Pin the base and the
  head");
- the file path and its diff hunk(s);
- for a doc-drift finding (a document line made false by a change in another
  file), also the diff hunk that the finding names, because the document line
  itself is often unchanged. Pass it as a related hunk, without saying which
  lens found it;
- for each finding: an ID, the `file:line`, and the **claim** in one or two
  sentences. A CLAUDE.md or spec finding includes the quoted rule and the path
  of the file it comes from, because that rule is part of the claim.

Do **not** give it the lens agent's reasoning, the severity, the suggested fix,
or which lens found it. The checker must reach its own view from the code. If it
sees the lens's argument, it tends to agree with it.

Model: `opus` when any finding in the file is a bug, logic, edge-case or
security finding; `sonnet` for the rest (spec, CLAUDE.md, tests, proof,
diagrams, input validation, history). If the model is not available, omit `model` and use the
session default.

## Checker prompt

Adapt this. Keep the read-only rule and the return format word for word.

````text
You are a read-only checker. You verify claims about a pull request. You do not
review the PR for new problems and you do not fix anything.

Rules: read-only. Use Read, Grep, Glob and read-only Bash (git diff, git log,
git blame, git show, git grep, gh pr view, gh pr diff, gh pr checks, and
GET-only gh api calls with no -X, -f or -F). No edits, no writes, no checkout,
no gh commands that change anything.

PR: <title>
Body:
<body>
base=<origin/baseRefName>   head=<headRefOid>
Working tree at head: <yes|no>. If no, read files only with
`git show $head:<path>` and search with `git grep <pattern> $head`; the files
on disk are not the PR.
File: <path>
Diff hunk(s):
<hunks>
Related hunk(s) in other files, named by a claim (omit when none):
<related hunks>

For each claim below:
1. Verdict. Try to prove it AND try to disprove it. Read the surrounding code,
   the callers, any guard elsewhere, the types, the tests, and the spec or
   CLAUDE.md file it cites. CONFIRMED = the code shows the problem happens.
   REFUTED = the code shows it cannot happen, or the cited rule does not say
   that or does not apply to this file. UNSURE = you cannot settle it from the
   code (it depends on runtime state, config or data you cannot see).
2. Scope. Did this PR introduce it? Check `git diff $base...$head -- <path>`,
   `git blame -L <line>,<line> $head -- <path>`, and the base version
   (`git show $base:<path>`). INTRODUCED = the PR added the code, or made old
   code reachable in a new way (a new caller, a new input shape).
   PRE-EXISTING = the same problem exists on the base branch and the PR does
   not make it reachable in a new way. UNKNOWN = you cannot tell (for example,
   the base version cannot be read).
   A claim that a document line is now false because of a related hunk is
   judged by that hunk, not by blame on the document line: INTRODUCED when
   the hunk is in `git diff $base...$head`, even when the document line is
   old.
3. Confidence: any integer from 0 to 100. These anchors are reference points:
   0   = not confident: a false positive that fails light scrutiny
   25  = somewhat confident: might be real, could not verify
   50  = moderately confident: real, but minor or rare in practice
   75  = highly confident: real and important, will be hit in practice
   80  = confirmed and real: the evidence shows it happens, and it will matter
   100 = certain: real, the evidence shows it directly, it will happen often
   A CLAUDE.md or AGENTS.md claim scores 80 or more only if you can quote the
   exact rule and it applies to this file.
   A proof claim ("no test covers this", "no screenshot", "the check fails on
   head", "the test passes on base too") is CONFIRMED only after you looked
   for the proof yourself: git grep the tests at head, read the PR body and
   its comments, list the check runs on head. Proof you find refutes it.

Claims:
<ID> | <file:line> | <claim>
...

Return only these lines, one per claim, nothing else:
<ID> | CONFIRMED|REFUTED|UNSURE | INTRODUCED|PRE-EXISTING|UNKNOWN | <0-100> | <file:line evidence>: <one sentence>
````

The evidence must cite at least one `file:line` (or `spec-file:line`, or a commit
SHA for scope). A proof finding may cite the PR body section, a comment URL or a
check-run URL instead. A verdict without any of these counts as `UNSURE`.

## Applying the results

For each finding:

- **REFUTED** → drop it. List it in the report's "Dropped after re-checking"
  line with the checker's evidence, so the user can bring it back.
- **PRE-EXISTING** (with CONFIRMED or UNSURE) → move it to the
  **Pre-existing (propose a follow-up)** section. It is not a finding of this
  PR and does not count toward Blocking. Same rule as `address-review`: a
  pre-existing problem gets a follow-up (a ticket or a separate PR), not a fix
  in this PR, unless this PR cannot work without the fix. If you think it can't,
  say so and let the user decide.
- **CONFIRMED** or **UNSURE** and **INTRODUCED** → keep it, with the checker's
  confidence and evidence.
- **UNKNOWN** scope → treat it as **INTRODUCED**. Better to show a pre-existing
  problem than to hide one this PR added.

The orchestrator may lower a checker's score (for example, two checkers disagree
on overlapping findings), but never raise it. If the checker's evidence
contradicts its own verdict, treat the finding as `UNSURE` and score 50 or less.

**Unchecked findings** (nits, open questions, findings over the budget): score
them yourself with the same scale, and write your own `file:line` evidence.
Their verdict stays `UNCHECKED`.

## The finding row

After this step every finding is a seven-field row:

```
severity | file:line | problem | suggested fix | confidence | verdict | evidence
```

- `severity`: Blocking, Should fix, Nit, or Open question.
- `confidence`: an integer 0-100, from the checker, or the orchestrator for
  `UNCHECKED`.
- `verdict`: `CONFIRMED`, `UNSURE`, or `UNCHECKED`. `REFUTED` rows are dropped
  and only counted. Pre-existing rows keep their verdict and sit in their own
  section. After the opt-in verifier round (see "Second pass" below), a row can
  also be `PROVEN`.
- `evidence`: at least one `file:line` (or `spec-file:line`, or a commit SHA;
  for a proof finding, the PR body section, a comment URL or a check-run URL),
  then one sentence. From the checker, or the orchestrator for `UNCHECKED`.

Lens agents still return the first four fields only. The checker adds the last
three. The report prints each row as one line, and `pr-review` reads the seven
fields from there.

## Filtering by confidence

| Confidence | Default report | With `all` |
| ---------- | -------------- | ---------- |
| 80-100 | shown in its severity section | shown in its severity section |
| 50-79 | counted in the "Not shown" line | shown in **Lower confidence** |
| below 50 | counted in the "Not shown" line | named by `file:line` in the "Not shown" line |

`all` is the skill argument (`/pr-findings 123 all`, or `/self-review 123 all`). The user asking for
"everything", "all findings" or "lower confidence too" counts as `all`.
`pr-review` always passes `all` and applies its own threshold. Severity and
confidence are separate: a Nit can score 100, and a Blocking claim can score 40.
Never raise a score to get a finding into the report.

The threshold stays at **80**. A hidden **Blocking** finding is never only a
count: the "Not shown" line names each one by `file:line`, at any score, so a
Blocking claim at 75 is still in front of whoever decides to mark the PR ready.

Pre-existing findings follow the same threshold, inside their own section: 80
or more by default; with `all`, a pre-existing finding at 50–79 is also listed
in **Pre-existing (propose a follow-up)**, not in **Lower confidence**.

## Second pass: verifiers that run a probe (opt-in)

The checker reads code and reasons about it. Some claims can't be settled that
way: they score 50–79, or come back `UNSURE`. A **verifier** goes one step
further: it **runs** something that proves or disproves the claim: a failing
test or a script, the repo's own test harness, or the app on a local dev server.
Which one depends on the claim (see "Probe level" below). It works only in
throwaway worktrees.
This round never starts on its own. It runs only when the user picks it after
the report (see SKILL.md, "After the report — verify or go on").

### Candidates

In this order:

1. every **Blocking** finding under 80, at any score (the ones the "Not shown"
   line names);
2. **Should fix** findings at 50–79;
3. **Blocking** and **Should fix** findings left `UNCHECKED` over the agent
   budget;
4. any shown finding whose verdict is `UNSURE`;
5. Nits and Open questions at 50–79, only when the user picks them by
   `file:line`.

Findings below 50 and pre-existing findings are candidates only when the user
names them. A `REFUTED` finding is a candidate only when the user brings it
back from the "Dropped" line.

### Probe level

Not every claim can be settled by a unit test. Before you ask the user, give
each candidate a level from `probe-levels.md` (next to this file): `code`,
`harness` or `server`. Three things decide it: where the problem would show,
what the repo can run, and whether it is safe to start here. Pick the lowest
level at which the symptom is visible: `code` for a wrong return value, a
`harness` or `server` for a redirect, a header, a layout or a console error.

When any candidate needs `harness` or `server`, write the "Run setup" block from
that file once and give it to those verifiers, so each one does not search for
it again.

### Budget and models

A separate round, with its own budget: **at most 4 verifier agents**, one per
file, in a single message so they run in parallel. Fill the slots in the order
of the candidate list. When files are left over, put two small files (one or
two findings each) into one verifier before you leave anything out. Name what
is left out in the updated report. Model: `opus` when any finding in the file
is a bug, logic, edge-case or security finding; `sonnet` otherwise. If the
model is not available, omit `model`.

Before you start them, say what will run: "Verify 5 findings in 3 files with 3
agents (2 opus, 1 sonnet). Each runs a probe in a throwaway worktree: 3 at code
level, 1 with the Playwright suite, 1 on a local dev server (`npm run dev` on a
free port, in-memory database)." That sentence is part of the question the user
answers, so they approve the cost and what gets started. A verifier never goes
to a higher level than the user approved.

**Running a probe runs the PR's code** (its tests, its install scripts, its
build) on this machine. On the user's own PR that is their own code. On
someone else's PR, and always on a PR from a fork (`gh pr view <num> --json
isCrossRepository,author`), say so in the option, plainly: "This runs code
from <author>'s PR (a fork) on your machine." Run it only when the user picks
that option after reading it. If the repo has a dev container or a sandbox
setup, tell the verifiers to run the probe inside it.

### What a verifier gets

The same as a checker (see "What a checker gets, and what it does not"): the
PR title and body, `$base`, `$head`, the file and its hunks, and each claim
with its ID and `file:line`. Also the level you gave each claim, and the run
setup when a level is `harness` or `server`. Not the lens agent's reasoning,
the severity, the suggested fix, the lens name, or the first checker's verdict
and score. It must reach its own view.

### Verifier prompt

Adapt this. Keep the sandbox rules and the return format word for word.

`````text
You are a verifier. You prove or disprove claims about a pull request by
running a probe: a test, a script, the repo's test harness or the app on a
local dev server, whichever shows that the problem happens or cannot happen.
You do not review the PR for new problems and you do not
fix anything.

Sandbox rules, all of them hard:
- Work only in throwaway detached worktrees that you create and remove:
    head_dir="$(mktemp -d)"; git worktree add --detach "$head_dir" <head>
    base_dir="$(mktemp -d)"; git worktree add --detach "$base_dir" <base>
  Never edit, check out or run anything in the user's working tree. Never
  create a branch, commit, push, or run a gh command that changes anything.
- You may write new test or script files inside those worktrees, install the
  project's dependencies there with its own install command, and run its tests
  or your script there.
- No calls to production or shared services, no real credentials, no reading
  .env or secret files, no migrations against a real database. Use the
  project's test setup, an in-memory or local stand-in, or a stub.
- Start the app only for a claim at level `server`, or when the repo's harness
  starts it itself, and only when everything it connects to is local, a stub or
  a throwaway container. If you can't tell what it connects to, don't start it.
  - Pick a free port (check that nothing listens on it) and bind to localhost.
    Other verifiers run at the same time: never assume the default port is
    yours, and never probe a server you did not start.
  - Run it in the background, log to a file in your worktree, and wait for the
    ready URL or log line with a time limit (3 minutes), not a fixed sleep.
  - Docker Compose: use your own project name (`-p probe-<random>`).
  - In a browser, use a headless one or a tab you opened yourself, on localhost
    only. Never sign in with a real account.
  - Stop everything you started before you return, also after a failure: the
    process and its children, by the ID or port you recorded, and
    `docker compose -p probe-<random> down -v`. Never stop a process or a
    container you did not start.
- One probe per claim, a few minutes each; up to 10 minutes at level `harness`
  or `server`, start-up included. One running app may serve all your claims.
  If the probe can't run here (it
  needs production data, a device, a paid or third-party service, or setup you
  can't do), stop and say so. Never guess a result.
- Before you return, and after the app is stopped, remove both worktrees:
    git worktree remove --force "$head_dir"; git worktree remove --force "$base_dir"

PR: <title>
Body:
<body>
base=<origin/baseRefName>   head=<headRefOid>
File: <path>
Diff hunk(s):
<hunks>
Run setup (omit when every claim is at level `code`):
<run setup>

For each claim below:
1. Design the smallest probe that fails if the claim is true and passes if it
   is false, at the level the claim names. `code`: a test or a script that
   calls the code with the input the claim names. `harness`: a test in the
   repo's own integration, end-to-end or component setup. `server`: start the
   app, then send the real request with curl, or drive the page in a browser
   and read the status, the headers, the DOM or the console.
   You may go to a lower level when it shows the problem directly. Never go to
   a higher one: return UNSURE and name the level it needs.
2. Run it on head. Red (the problem happens) = PROVEN. Green with the input
   the claim names = DISPROVEN, but only at the level the claim names or
   above. Green at a lower level, could not run, or the result does not decide
   it = UNSURE, with the reason. An app that does not start is not red, unless
   the claim is that it does not start.
3. Scope: run the same probe on base. Red on head and on base = PRE-EXISTING.
   Red on head, green on base = INTRODUCED. Could not run on base = UNKNOWN.
4. Confidence 0-100, on the checker's scale. A probe you ran that shows the
   problem directly may score 80 or more. A probe that only shows something
   close to the claim scores 50 or less.

Claims:
<ID> | <file:line> | <code|harness|server> | <claim>
...

Return only these blocks, one per claim, nothing else:
<ID> | PROVEN|DISPROVEN|UNSURE | INTRODUCED|PRE-EXISTING|UNKNOWN | <0-100> | probe (<level that ran>): <command> -> <red|green|did not run: reason> | <file:line evidence>: <one sentence>
```<language>
<the probe, 40 lines at most; at level `harness` or `server` also the start
command with its port and the output line that shows the result; omit the block
when nothing ran>
```
`````

### Applying the results

- **PROVEN** → the verdict becomes `PROVEN` and the confidence becomes the
  verifier's score. This is the one case where a score may go up: a run is new
  evidence, not a second opinion. At 80 or more the finding moves into its
  severity section. Keep the probe: the report shows it under the finding,
  because it is the regression test the author will want.
- **DISPROVEN** → drop it. Add it to the "Dropped after re-checking" line with
  the probe command, so the user can see why.
- **UNSURE** → the finding stays where it was, with its old score, and gets
  `verify: UNSURE — <reason>` added to its evidence.
- **PRE-EXISTING** (with PROVEN or UNSURE) → move it to **Pre-existing
  (propose a follow-up)**, as for a checker.
- A result with no `probe (<level>):` part, or a PROVEN verdict whose probe did
  not run, counts as `UNSURE`. So does a DISPROVEN verdict whose probe ran at a
  lower level than the claim's: a green unit test does not clear a claim about
  the running app.

After the round, check that no worktree was left behind: `git worktree list`
must not show any of the verifiers' temporary directories. Remove any that is
left (`git worktree remove --force <dir>`), and say so in the report. When a
probe ran at level `harness` or `server`, check the same way that no app was
left running: nothing listens on the ports the verifiers used, and
`docker compose ls` shows no `probe-` project from this round. Stop only those.

### The updated report

Do not reprint the whole report. Print the result of the round:

```
Verified 4 of 4 findings with 3 agents: 2 proven, 1 disproven, 1 unsure.
### Proven
- Blocking | src/lib/session.ts:142 | resume() divides by `total` without guarding 0 | return early when total is 0 | 92 | PROVEN | probe (code): npm test -- session.resume -> red on head, green on base | src/lib/session.ts:138: no zero check before the division
  (the probe, in a code block)
- Should fix | src/middleware.ts:31 | an expired session redirects /login to itself | skip the check on /login | 95 | PROVEN | probe (server): curl -sIL --max-redirs 5 -b session=expired localhost:4173/login -> red on head (redirect limit reached), green on base (200) | src/middleware.ts:31: the matcher includes /login
  (the start command and the probe, in a code block)
### Still unsure
- Should fix | src/lib/c.ts:9 | the retry loop has no upper bound | cap it at 3 attempts | 60 | UNSURE | verify: UNSURE — needs the production queue config
Dropped after verifying (1): src/a.ts:12 — probe (code) `node probe-a.js` -> green on head.
```

Then repeat the **Overall** paragraph only if the result changes it.
