---
name: memo
description: "Capture a single note from the current conversation into the Obsidian vault. Use when the user says \"/memo\", \"take a note\", \"note that\", \"remember this\", \"jot this down\", \"make a memo\", \"save this for later\", or otherwise wants a stray thought, fact, or decision parked somewhere persistent. One memo = one appended bullet, raw, with tags."
---

# Memo

Park one note from the conversation into the Obsidian vault as a single raw
bullet. Low ceremony: no organizing, no reformatting — capture and append.

## What counts as a memo

Anything the user wants out of their head and into the vault: a fact, an idea, a
decision, a TODO-ish reminder, a link, a "don't forget X". It does **not** have
to relate to the current code task — treat it as a personal inbox dump.

## Target

- **Vault:** the vault named by `$OBSIDIAN_VAULT`, falling back to
  `Obsidian Vault` when the variable is unset. The commands below pass
  `vault="${OBSIDIAN_VAULT:-Obsidian Vault}"`, so the CLI resolves the vault by
  name; no file path is needed.
- **Note:** `Memos.md` at the vault root — one growing, unorganized inbox.
- **CLI:** `obsidian` (requires Obsidian app running). Docs: `obsidian help`.

If the user names a different note ("memo this to my work log"), target that
note instead with `file=<name>`.

## Capture rules

1. **Distill to one line.** Pull the note's essence from the conversation into a
   single sentence. Keep the user's own wording where it carries meaning; don't
   editorialize or expand. If the user dictated the exact text, use it verbatim.
2. **Tags.** Append 1–3 `#tags` for later filtering. Always include `#memo`.
   Add topical tags drawn from the note (e.g. `#idea`, `#bug`, `#followup`,
   `#book`, project name). Lowercase, no spaces (use `-`).
3. **Format:** one Markdown bullet — `- <note text> #memo #<topic>`
4. **No date in the line.** Obsidian tracks file mtime; keep the bullet clean.
   (If the user explicitly wants a timestamp, prefix `- (YYYY-MM-DD) `.)

## Append

Append the bullet to `Memos.md`:

```bash
obsidian vault="${OBSIDIAN_VAULT:-Obsidian Vault}" append file="Memos" content="- <note text> #memo #<topic>" silent
```

- `silent` keeps the note from stealing focus / opening a tab.
- `append` **does not create** the note — if it errors with
  `File "Memos" not found`, create it once, then the bullet is the first line:

  ```bash
  obsidian vault="${OBSIDIAN_VAULT:-Obsidian Vault}" create name="Memos" content="- <note text> #memo #<topic>" silent
  ```

  After it exists, every later memo uses `append`.
- For multiline notes use `\n` inside `content` — but prefer one bullet.

If the CLI reports the vault is not found (`$OBSIDIAN_VAULT` is unset and
there is no `Obsidian Vault`, or the variable names a vault that does not
exist), ask the user for their vault name and suggest exporting
`OBSIDIAN_VAULT` so later memos find it. If the CLI errors because Obsidian is
not running, tell the user to open Obsidian, then retry. Do **not** silently
fall back to writing the file directly — the CLI keeps Obsidian's index in
sync.

## After capturing

Confirm tersely with the exact bullet you wrote, so the user can verify wording
and tags. Example:

> Noted → `- ship pre-mortem skill before EOQ #memo #followup`

Don't read the whole note back or summarize the file.

## Multiple notes at once

If the user dumps several distinct items in one go, append each as its own
bullet (separate `obsidian append` calls or one `content` with `\n`-joined
bullets). One memo per line — never merge unrelated thoughts into one bullet.
