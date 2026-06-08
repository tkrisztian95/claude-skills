---
name: open-pr
description: >-
  Open a pull request with `gh` — push the branch, write a clear title and body
  (summary, changes, test plan), and add the Claude Code attribution footer. Use
  whenever the user wants to open, create, raise, submit, or "put up" a PR, or
  says "open a PR for this", "gh pr create", "make a pull request". The headline
  rule this skill enforces: never let a bare `#N` in the body auto-link to an
  unrelated PR/issue — only use `#N` for a genuine cross-reference, otherwise word
  it, escape it, or backtick it.
---

# Open a Pull Request

Create a well-formed PR and avoid the auto-link footguns that turn a tidy body
into a mess of accidental cross-references.

## ⚠️ The `#N` auto-link trap (the main reason this skill exists)

In GitHub-flavored markdown, **a bare `#` followed by a number always auto-links
to the issue/PR with that number** — in PR/issue bodies and comments. AI tools
constantly trip on this: they write an ordered list or label items as "`#1`",
"`#2`", "option `#3`", and GitHub silently renders each as a link to PR/issue 1,
2, 3 — which are unrelated and confusing.

**Rule:** only write `#N` when you actually mean "cross-reference PR/issue N".
Everywhere else, suppress the link:

| Intent | ❌ auto-links wrongly | ✅ safe |
| ------ | -------------------- | ------- |
| Enumerating | `Three fixes: #1 …, #2 …` | `Three fixes: 1) …, 2) …` (or a real markdown list) |
| Labeling an option | `Go with option #2` | `Go with option 2` / `option \#2` / `` option `#2` `` |
| Step / item number | `see step #3` | `see step 3` |
| Real cross-ref | — | `#412` (genuinely linking PR/issue 412) |

For a markdown list, just use `-` or `1.` syntax — never hand-number with `#`.
Same caution for **`@name`** (auto-mentions a user) and bare 7–40 char hex
(auto-links as a commit) — only use them when you mean them.

## Before opening

1. **Branch.** Don't open a PR from the default branch. If on `main`/`master`,
   create a branch first. Confirm what's committed: `git status`, `git log
   <base>..HEAD --oneline`.
2. **Push.** `git push -u origin HEAD` so the branch exists on the remote.
3. **Base.** Default base is the repo's default branch (usually `main`). Confirm
   if the repo uses a different integration branch.

## Writing the PR

**Title** — a single concise line, conventional-commit style where the repo uses
it (`feat(scope): …`, `fix: …`). Titles don't auto-link `#N`, but keep them clean
anyway.

**Body** — use the template in [assets/pr-body-template.md](./assets/pr-body-template.md).
Structure:

- **Summary** — what changes and why, in a sentence or two.
- **Changes** — a markdown bullet list of the notable changes (use `-`, not `#`).
- **Screenshot** — keep the heading and leave the slot for the author to fill;
  don't paste or invent one (you can't drag an image into GitHub). If the change
  has no UI surface (refactor, build/CI, docs-only), write `N/A — <reason>`.
- **Test plan** — how it was/should be verified. Use `- [ ]` checkboxes only for
  things genuinely meant to be tracked; otherwise plain bullets.
- **Footer** — end with the Claude Code attribution:

  ```
  ---

  🤖 Generated with [Claude Code](https://claude.com/claude-code)
  ```

Scan the finished body once for stray `#N` / `@name` before creating.

## Creating it

Pass the body via a file or heredoc (avoids shell-escaping the markdown):

```bash
gh pr create --base main --head "$(git branch --show-current)" \
  --title "feat(x): …" --body-file /tmp/pr-body.md
```

Or `--body "$(cat <<'EOF' … EOF)"`. Add `--draft` if the user wants a draft,
`--web` to open it in the browser for final review.

Return the PR URL. If linking a tracked issue ("Closes #123"), that's a
legitimate `#N` — keep it.

## Updating an existing PR body

Never overwrite a PR description from scratch — you'll wipe content the author
added by hand. Fetch first, edit surgically:

```bash
gh pr view <n> --json body --jq .body > /tmp/pr-body.md   # current body
# edit /tmp/pr-body.md, then:
gh pr edit <n> --body-file /tmp/pr-body.md
```

When editing, **preserve**:

- **Screenshots / recordings** — any `https://github.com/user-attachments/assets/…`
  URL under `## Screenshot` (or anywhere). These were uploaded by the author and
  cannot be regenerated; keep them verbatim, including the surrounding `<img>` /
  `![]()` markup.
- **Checkbox progress** — the `[x]`/`[ ]` state in `## Test plan`.
- **Footer references** — any auto-appended issue/tracker links.

Only rewrite the sections you actually mean to change. If unsure whether a line
is author-added, leave it.

## After opening

- **Don't merge.** Opening a PR never implies permission to merge — that's a
  separate, explicit, user-approved action. Wait for a clear "merge it"
  instruction; a green CI or "looks good" is not it.
- For reviewing the PR and following up on comments, that's the `pr-review`
  skill's job.
