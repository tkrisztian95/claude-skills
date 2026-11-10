# The history lens

A bug that was fixed once can come back. This lens reads the recent history of
the files the PR touches and checks that the change does not undo an earlier
fix. Triage runs it only when a touched file has a recent fix or revert on the
base branch. `$base` and `$head` are the pinned refs from SKILL.md ("Pin the
base and the head"); reading `$base` keeps the PR's own commits out:

```bash
git log --no-merges --oneline -n 20 "$base" -- <file> | grep -iwE 'fix(es|ed|ing)?|bugfix(es)?|hotfix(es)?|revert(s|ed)?|bugs?'
```

Give the agent the matching commits per file. Have it:

1. **Read each fix.** `git show <sha> -- <file>` for the matching commits. Note
   what the fix changed: a guard, an ordering, a timeout, a default, a removed
   call, a test it added.
2. **Compare with the diff** (`git diff $base...$head -- <file>`; read the PR's
   version with `git show $head:<file>`). Flag a change that:
   - removes or weakens that guard, or restores the code the fix replaced;
   - reorders what the fix ordered, or changes a value it chose on purpose;
   - deletes or loosens the test that the fix added;
   - re-applies a change that was reverted, without saying why in the PR body.
3. **Check the PR body.** If the PR says it reverts or replaces the earlier fix
   on purpose, it is not a finding. Check that the reason still holds.

Each finding cites the fix commit and the line it undoes, for example
`Should fix | src/sync.ts:88 | drops the retry guard added in a1b2c3d ("fix:
retry storm on 429") | keep the guard or say in the PR body why it is safe`.
Severity: restoring a fixed bug in a path that runs in production is
**Blocking**. Weakening a fix or its test is **Should fix**.

Skip the lens when no touched file matches the grep. Do not read history for
files the PR only renames or formats.
