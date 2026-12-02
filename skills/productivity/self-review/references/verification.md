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
  section.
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

`all` is the skill argument (`/self-review 123 all`). The user asking for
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
