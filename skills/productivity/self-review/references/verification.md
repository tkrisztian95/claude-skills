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
in that file, each one on its own. The whole run, lenses plus checkers, stays
under about **10 agents**. The skip check and triage helpers do not count.

1. Checker slots = 10 minus the lens agents you started (at least 3; merge
   lenses at triage time to keep them).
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
- the base branch name and the head ref;
- the file path and its diff hunk(s);
- for each finding: an ID, the `file:line`, and the **claim** in one or two
  sentences. A CLAUDE.md or spec finding includes the quoted rule and the path
  of the file it comes from, because that rule is part of the claim.

Do **not** give it the lens agent's reasoning, the severity, the suggested fix,
or which lens found it. The checker must reach its own view from the code. If it
sees the lens's argument, it tends to agree with it.

Model: `opus` when any finding in the file is a bug, logic, edge-case or security
finding; `sonnet` for the rest (spec, CLAUDE.md, tests, diagrams, input
validation, history). If the model is not available, omit `model` and use the
session default.

## Checker prompt

Adapt this. Keep the read-only rule and the return format word for word.

````text
You are a read-only checker. You verify claims about a pull request. You do not
review the PR for new problems and you do not fix anything.

Rules: read-only. Use Read, Grep, Glob and read-only Bash (git diff, git log,
git blame, git show, gh pr view, gh pr diff). No edits, no writes, no gh
commands that change anything.

PR: <title>
Body:
<body>
Base: <base>   Head: <head>
File: <path>
Diff hunk(s):
<hunks>

For each claim below:
1. Verdict. Try to prove it AND try to disprove it. Read the surrounding code,
   the callers, any guard elsewhere, the types, the tests, and the spec or
   CLAUDE.md file it cites. CONFIRMED = the code shows the problem happens.
   REFUTED = the code shows it cannot happen, or the cited rule does not say
   that or does not apply to this file. UNSURE = you cannot settle it from the
   code (it depends on runtime state, config or data you cannot see).
2. Scope. Did this PR introduce it? Check `git diff <base>...HEAD -- <path>`,
   `git blame -L <line>,<line> <path>`, and the base version
   (`git show origin/<base>:<path>`). INTRODUCED = the PR added the code, or
   made old code reachable in a new way (a new caller, a new input shape).
   PRE-EXISTING = the same problem exists on the base branch and the PR does
   not make it reachable in a new way.
3. Confidence, 0-100, on this scale:
   0   = not confident: a false positive that fails light scrutiny
   25  = somewhat confident: might be real, could not verify
   50  = moderately confident: real, but minor or rare in practice
   75  = highly confident: real and important, will be hit in practice
   100 = certain: real, the evidence shows it directly, it will happen often
   A CLAUDE.md claim scores 75 or more only if you can quote the exact rule
   and it applies to this file.

Claims:
<ID> | <file:line> | <claim>
...

Return only these lines, one per claim, nothing else:
<ID> | CONFIRMED|REFUTED|UNSURE | INTRODUCED|PRE-EXISTING | <0-100> | <file:line evidence>: <one sentence>
````

The evidence must cite at least one `file:line` (or `spec-file:line`, or a commit
SHA for scope). A verdict without a `file:line` counts as `UNSURE`.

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

The orchestrator may lower a checker's score (for example, two checkers disagree
on overlapping findings), but never raise it. If the checker's evidence
contradicts its own verdict, treat the finding as `UNSURE` and score 50 or less.

**Unchecked findings** (nits, open questions, findings over the budget): score
them yourself with the same scale. Their verdict stays `UNCHECKED`.

## The finding row

After this step every finding is a six-field row:

```
severity | file:line | problem | suggested fix | confidence | verdict
```

- `severity`: Blocking, Should fix, Nit, or Open question.
- `confidence`: 0-100, from the checker, or the orchestrator for `UNCHECKED`.
- `verdict`: `CONFIRMED`, `UNSURE`, or `UNCHECKED`. `REFUTED` rows are dropped
  and only counted. Pre-existing rows keep their verdict and sit in their own
  section.

Lens agents still return the first four fields only. The checker adds the last
two. `pr-review` reads the six fields from the report.

## Filtering by confidence

| Confidence | Default report | With `all` |
| ---------- | -------------- | ---------- |
| 80-100 | shown in its severity section | shown in its severity section |
| 50-79 | counted in the "Not shown" line | shown in **Lower confidence** |
| below 50 | counted in the "Not shown" line | counted in the "Not shown" line |

`all` is the skill argument (`/self-review 123 all`). The user asking for
"everything", "all findings" or "lower confidence too" counts as `all`. Severity
and confidence are separate: a Nit can score 100, and a Blocking claim can score
40. Never raise a score to get a finding into the report.

Pre-existing findings follow the same threshold.
