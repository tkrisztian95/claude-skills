# Proof lens — does the PR show that it works?

A review that only reads the code answers "does this look right?". The proof
lens answers a different question: **does the PR show that the change works?**
Code that looks right and was never run is a claim, not a result. This lens
**always runs**. Triage never skips it.

It does not check whether the code is correct (the other lenses do that). It
checks whether the PR carries evidence that someone ran the change and saw it
work, and whether that evidence is real, current, and covers the change.

The lens is read-only like every other lens. It does **not** run tests, start
the app, or call the service, with one exception: to find where a failing
test comes from, it may run that one test on the merge-base in a temporary
worktree (see "Failures: introduced or pre-existing?"). It reads what the PR
shows and checks it against the diff, the checks on the head commit, and the
code at `$head`. When it cannot verify a piece of proof from the repo and
GitHub, it says "claimed, not verified" — it never upgrades a claim to a
fact.

## 1. Collect the proof the PR offers

Read these, at `$head` and on the PR:

- **The PR body.** The test plan (`- [x]` and `- [ ]` items), "Verified by",
  "How I tested", reproduction steps, command output, before/after numbers.
- **Media.** Screenshots, GIFs and videos in the body or in comments
  (`https://github.com/user-attachments/assets/…`, `<img>`, `![…](…)`).
- **Author comments.** Results the author posted after opening the PR
  (`gh api repos/{owner}/{repo}/issues/<num>/comments`, from "Read what is
  already on the PR").
- **Checks on the head commit.** CI runs, test jobs, preview deployments
  (`gh api repos/{owner}/{repo}/commits/$head/check-runs`). A check run on an
  older commit is not proof for `$head`.
- **Tests in the diff.** New or changed test files, and which changed code they
  call (`git diff $base...$head --stat`, then read the test bodies).

No PR yet (the local-branch fallback)? There is no body and no checks. Collect
only the tests in the diff, and report the rest as one Open question: "put the
proof in the PR body when you open it".

## 2. Decide what proof the change needs

Classify each behaviour change in the diff and look up the proof it needs.
A PR with several kinds of change needs the proof for each one.

| Change | Proof it needs |
| ------ | -------------- |
| Bug fix | A regression test that fails on `$base` and passes on `$head`, or repro steps with the output before and after. |
| New feature or behaviour | A test that exercises the new path, plus a test plan that was run (items ticked, results stated). |
| Any change to UI code | Before and after screenshots (or a GIF or video) of every screen the changed code renders. This includes changes with **no visual change expected**: a refactored component, a changed shared component, styles, theme or layout code, a UI library bump. "Looks the same" is a claim, and the matching pair of screenshots is its proof. Cover each state the PR touches (empty, error, loading). See "UI changes" below. |
| API, endpoint, webhook, CLI | A request and its response (`curl`, the CLI run and its output), or an integration test that calls it. |
| Database migration, data change | Migration output on a realistic dataset or a dry run, and the rollback run or a stated reason it has none. |
| Performance change | Numbers before and after, with how they were measured. |
| Build, CI, infra, config | A run of the changed pipeline or a deploy log that shows it worked: a check run on `$head`, or a link to the run. |
| Refactor with no behaviour change | The existing tests passing on `$head`. If the refactor touches UI code, it also needs the before/after screenshots from the UI row. |
| Skill, prompt, agent or spec markdown (the product, not docs) | A sample run: the prompt used and what the agent did, or eval output. |
| Docs only, lockfile or generated files only | Passing checks on `$head`, if any. Otherwise report the proof as `n/a` in one line. |

### UI changes

A change to UI code needs before/after screenshots even when the author expects
no visual change, because the point is to prove nothing moved.

- **Find the screens.** List the components the diff changes, then the screens
  and states that render them (`git grep` for the component's imports at
  `$head`). A shared component reaches every screen that imports it.
- **Compare the pair.** When the images can be opened (a local path, or an
  attachment you can download), view the before and after images and compare
  them: layout, spacing, text, colour, focus and hover states. Report each
  difference the PR did not intend as a finding on the component's line. When
  the images cannot be opened, say "screenshots present, not compared".
- **Not feasible in this PR?** Some screens cannot be captured before merge
  (needs production data, a real device, a deploy). Then the PR body must have
  a test-plan item for the visual check that names the screens, the states and
  who compares them, and links the ticket that tracks it. A UI change with
  neither screenshots nor that tracked test-plan item is a Should fix.

A check that can only happen after merge or deploy (a production metric, a
real device, a paid service) is not missing proof. It is deferred proof. It
must be a test-plan item that links the ticket that tracks it. An untracked
post-merge item is an Open question.

## 3. Check the proof that is there

Proof is a claim too. Check each piece:

- **It exists.** A test the test plan names is in the repo at `$head`
  (`git grep <test-name> $head`). A linked run or check is on the head commit.
- **It covers the change.** The test calls the changed code
  (`git grep` for the changed function in the test file), not a neighbour.
  The screenshot shows the screen the diff changed.
- **It would fail without the change.** For a regression test, read the base
  code (`git show $base:<path>`) and trace whether the test's assertion would
  fail there. A test that passes on `$base` too proves nothing about the fix.
  Say "traced, not run".
- **It is current.** Compare the time of the proof (comment `createdAt`, the
  PR's `lastEditedAt`, a check run's `head_sha`) with the last commit that
  touched the code it proves (`git log -1 --format=%cI $head -- <path>`). Proof
  that predates a later change to the same code is stale.
- **It agrees with the checks.** A ticked "tests pass" item with a failing test
  check on `$head` is false proof.
- **A tick is not proof on its own.** A ticked test-plan item with no result,
  output, link or test behind it is "claimed, not verified".

### Failures: introduced or pre-existing?

When a test or check fails on `$head`, determine whether the failure also
occurs on the merge-base:

```bash
mb=$(git merge-base $base $head)
```

1. **CI first.** Use the base branch's latest CI run when one exists
   (`gh run list --branch <baseRefName> --limit 5`, then `gh run view <id>`).
   A run on the merge-base commit itself is the best match
   (`gh api repos/{owner}/{repo}/commits/$mb/check-runs`). Read whether the
   same test or check failed there.
2. **Otherwise run that one test.** Add a temporary detached worktree at the
   merge-base, run only the failing test there, then remove the worktree.
   Never use the user's working tree. The `trap` removes the worktree on every
   exit path, also when the test run fails or is interrupted. Run these lines
   and the test in one shell invocation, because the trap fires when that
   shell exits.

   ```bash
   tmp=$(mktemp -d)
   git worktree add --detach "$tmp" "$mb"
   trap 'git worktree remove --force "$tmp"' EXIT
   # run only the failing test inside "$tmp"
   ```

   Do not run a test that writes outside the temporary worktree: one that
   uses a shared database, calls the network, or writes to a shared cache.
   Then the origin is unknown.

Both steps need a shell (`gh`, `git worktree`, the test runner). With no
shell tool, the origin is unknown: say that no shell was available, and do
not guess.

Then classify the failure:

- **Pre-existing**: it also occurs on the merge-base. Report it, list it
  separately from the PR's findings, and suggest tracking it in a follow-up
  (a ticket or a separate PR). It does not count against the PR: it does not
  lower the `Proof:` status, and the orchestrator puts it in **Pre-existing
  (propose a follow-up)**. Start its problem with `pre-existing:` and name the
  source (the base CI run URL, or "ran on merge-base <short-sha>").
- **Introduced**: it occurs only on `$head`. A test that does not exist on the
  merge-base is introduced too. Report it as a finding of this PR. When the
  failure is not deterministic (it passed on an earlier run of `$head`, or the
  test depends on timing or order), note that a single green run on the
  merge-base may hide a flaky test. The classification stays introduced.
- **Origin unknown**: neither source can answer. Examples: no base CI run and
  the test cannot run in the worktree (missing services, secrets or
  dependencies), the test writes outside the worktree, or there is no shell.
  Start its problem with `origin unknown:`, then say why and what you tried.
  Do not guess. Report it with the PR's findings, because unknown scope counts
  as introduced. The report row keeps the `origin unknown:` prefix.

## 4. Findings

Return findings in the usual four fields, `severity | file:line | problem |
suggested fix`. Anchor each one to the changed code that lacks proof (the first
changed line of that behaviour), not to the PR body. Name the gap and the
proof that would close it.

| Situation | Severity |
| --------- | -------- |
| The PR claims proof that is false: the named test does not exist or does not call the change, a ticked "tests pass" with a failing test check on `$head` that is not pre-existing | Blocking |
| A test or check that fails on `$head` with origin unknown (`origin unknown:`), when no ticked "tests pass" item claims it passes | Should fix |
| A behaviour change with no proof at all | Should fix |
| A bug fix whose test passes on `$base` too (traced), or with no regression test and no repro | Should fix |
| A change to UI code (including a refactor or a change with no visual change expected) with no before/after screenshots and no tracked test-plan item for the visual check | Should fix |
| Before/after screenshots that differ where the PR intends no change | Should fix |
| Proof that is stale: it predates a later change to the code it proves | Should fix |
| A ticked item with nothing behind it ("claimed, not verified") | Open question |
| An unticked test-plan item, or a post-merge item not tracked in a ticket | Open question |
| Proof that covers the happy path only, when the PR claims more | Nit |

Do not report a proof gap the tests lens already reports for the same line
("no test covers X"). Report one finding per gap.

Also return one **proof summary line** for the report, separate from the
findings:

```
Proof: <present|partial|missing|n/a> — <what proves it, with links or file:line>; <what is missing>
```

Proof is `partial` at best while a test-plan item that can be checked before
merge is unticked. Quote an item meant for the reviewer ("Reviewer: …") in the
"what is missing" part, as "reviewer step not run": it is the reader's own work,
not a gap the author left.

Examples:

```
Proof: present — regression test src/lib/session.test.ts:40 fails on base (traced, not run); CI "test" green on head.
Proof: partial — CI green on head; no screenshot for the Timer.tsx UI change; 2 test-plan items unticked.
Proof: partial — CI green on head; reviewer step not run: "Reviewer: an expired link redirects to /login".
Proof: missing — no test touches src/api/export.ts, no test plan, no checks on head.
Proof: n/a — docs only; no checks on head.
```
