## AI usage record

This project keeps a written record of how AI was used, in `docs/ai-usage.md`,
and keeps the raw session exports out of git.

- **Record every decision that overrides the AI's recommendation.** When the
  user chooses differently from what you recommended, or sets a direction you
  had not proposed, add a row to the "Decisions I made or overrode" table in
  `docs/ai-usage.md`: the topic, what you proposed, what the user decided, and
  where it is recorded (an ADR, a plan, this file). Do it in the same commit as
  the decision.
- **Keep the other sections true.** When the workflow or the way code is
  reviewed changes, update those sections of `docs/ai-usage.md` as part of the
  change.
- **Session exports go to `ai-logs/`, never into git.** Claude Code `/export`
  writes `YYYY-MM-DD-HHMMSS-<slug>.txt` into the current working directory.
  Before every commit, move any such file from the project root or a subfolder
  into `ai-logs/`:

  ```bash
  mkdir -p ai-logs && find . -path ./ai-logs -prune -o -path '*/node_modules' -prune -o -type f -name '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]-*.txt' -print -exec mv -n {} ai-logs/ \;
  ```

  `mv -n` never overwrites an existing log. Report what was moved in one line.
  `ai-logs/` is gitignored; never commit it or a stray export.

**Optional, set up by the user:** a `SessionStart` hook in
`.claude/settings.json` can run the same move at the start of every session:

```json
{
  "hooks": {
    "SessionStart": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "cd \"$CLAUDE_PROJECT_DIR\" && mkdir -p ai-logs && find . -path ./ai-logs -prune -o -path '*/node_modules' -prune -o -type f -name '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]-*.txt' -print -exec mv -n {} ai-logs/ \; | sed 's/^/Moved session export to ai-logs\\/: /'"
          }
        ]
      }
    ]
  }
}
```

Do not add this hook yourself; show the snippet when the user asks for it.
