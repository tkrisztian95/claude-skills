# <owner>/<repo> PR <N> — review ledger

<!--
One `## <THREAD_ID> — <reviewer> — <file:line>` section per review thread.
THREAD_ID is the GraphQL node id (PRRT_...). The review-reply gate finds a
record by that heading and checks the fields below before it lets a reply or
resolve through. Field names must stay exactly as written.

Every value is something you OBSERVED: a command and its output, a file:line,
a commit SHA, a link. Never fill a field with a plan, a guess, or a placeholder.

Verdict (first word):  real | not-reproducible | reviewer-wrong | needs-discussion
Scope (first word, only when Verdict is real):
  introduced             — the PR added it; fix it here
  introduced-followup    — the PR added it, but the fix is deferred to a
                           follow-up issue/PR (the user agreed)
  pre-existing-required  — on the base branch too, but this PR cannot work or be
                           complete without the fix; fix it here, own commit
  pre-existing-followup  — on the base branch too, not needed by this PR;
                           follow-up issue/PR instead

Required fields:
  always:                         Claim, Probe (confirm), Probe (disprove), Verdict
  Verdict real:                   + Base check, Scope
  Scope introduced / -required:   + Fix (with SHA), Verify (after), Inverse check
  Scope pre-existing-required:    + Required because
  Scope introduced-followup:      + Deferred because, Follow-up (URL or ticket key)
  Scope pre-existing-followup:    + Follow-up (URL or ticket key)
  Verdict needs-discussion:       reply allowed, resolve blocked

Consent (one line per record, written in step 7, not checked by the gate):
  Posted:      after the reply/resolve went out — ISO time, what went out
               (reply only, or reply + resolve), and the user's exact words
               that named the action. "post" / "reply" means reply only;
               resolving needs "resolve", "post and resolve" or "post all"
  Not posted:  instead of Posted, when the item did not go out — and why
-->

## PRRT_xxxxxxxxxxxx — <reviewer> — <path/to/file.ts:42>
- Claim: <the reviewer's claim, restated in your own words>
- Probe (confirm): <what you ran to reproduce it, and what it showed — e.g. `npm test -- foo.test.ts -t "x"` → FAIL (TypeError at foo.ts:42)>
- Probe (disprove): <where you looked for evidence the claim is wrong — guards, callers, contracts, intended behavior — and what you found>
- Verdict: <real | not-reproducible | reviewer-wrong | needs-discussion> — <one-line reason>
- Base check: <does it reproduce on the base branch? how you checked — base worktree run, `git blame`, `git log -S` — and the result>
- Scope: <introduced | introduced-followup | pre-existing-required | pre-existing-followup>
- Required because: <only for pre-existing-required: why this PR cannot work or be complete without it>
- Deferred because: <only for introduced-followup: why the fix waits, and the user's words that agreed>
- Follow-up: <only for introduced-followup / pre-existing-followup: issue/PR URL or ticket key, created after the user agreed>
- Fix: <commit SHA> <one-line summary>
- Verify (after): <same probe, run locally after the fix and before the push, and its result — e.g. same test → PASS; or `not feasible locally: <why>` + the strongest local evidence you got instead + the check still owed>
- Inverse check: <the case the reviewer did not mention still works — test/command and result>
- Reply: <drafted | posted | not posted> — <one line of what the reply says; resolve or leave open>
- Posted: <after it went out: ISO time, reply + resolve | reply only, approved by "<the user's exact words>" — e.g. 2026-11-10T14:03Z, reply + resolve, approved by "post and resolve 1, 3"; or 2026-11-10T14:03Z, reply only, approved by "post">
- Not posted: <instead of Posted: why it did not go out — e.g. not in the approved subset ("post 1, 3"); user said hold; post failed: <error>>
