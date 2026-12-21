# Plan file format

`~/.claude/game-plan/<slug>/plan.json` holds the path. The `focus` skill
reads it with `focus.py import-plan`, which refuses a file that breaks the
rules below and says which rule.

```json
{
  "version": 1,
  "title": "Remember the last review",
  "goal": "After a reload the app says when a document was last reviewed and can show its findings again",
  "map_url": "https://claude.ai/artifact/…",
  "steps": [
    {
      "id": "s1",
      "title": "Show the right finish time in this session",
      "ticket": "ABC-101",
      "link": "https://tracker.example/ABC-101",
      "ships": "The start page shows when the last review finished",
      "gate": "additive",
      "seam": "One reader function for the time, so step 2 swaps its source",
      "status": "Done",
      "prs": [{ "url": "https://git.example/org/app/pull/41", "state": "merged" }]
    },
    {
      "id": "s2",
      "title": "Store the finish time per document",
      "ticket": "ABC-102",
      "ships": "The time survives a reload",
      "gate": "LAST_REVIEW_STORE switch, off in production"
    },
    {
      "id": "s3",
      "title": "Show stored findings again",
      "ticket": "ABC-103",
      "blocked_by": ["s2"]
    }
  ],
  "gates": [
    { "id": "g1", "title": "Security sign-off on finding text stored in the browser", "before": "s3" }
  ],
  "decisions": [
    { "question": "Does the returning state ship in this release?", "default": "yes" }
  ],
  "side_track": [
    { "title": "Plugin X identifies a file by its name", "ticket": "ABC-110", "link": "https://tracker.example/ABC-110" }
  ],
  "watch": { "how": "loop", "interval": "1h", "last_checked": "2026-12-11T09:00:00Z" }
}
```

## Fields

| Field | Required | Meaning |
|---|---|---|
| `version` | yes | Always `1`. |
| `title` | no | Short name of the path. Falls back to `goal`. |
| `goal` | no | The end state in one sentence. |
| `map_url` | no | The map page, linked from the plan node and the board header. |
| `steps` | yes | The path in order. At least one step. |
| `steps[].id` | yes | Stable id (`s1`, `s2`, …). Keep it across replans: `focus` matches items by it. |
| `steps[].title` | yes | What the step does. |
| `steps[].ticket`, `link` | no | Ticket key and URL. |
| `steps[].blocked_by` | no | Step or gate ids. Left out: the previous step. `[]`: blocked by nothing (a parallel step). |
| `steps[].ships`, `gate`, `seam` | no | Stage 4 notes. Kept in the file for the map and handoffs; `focus` ignores them. |
| `steps[].status` | no | The ticket status at the last watch pass, as the tracker names it. |
| `steps[].sessions` | no | Claude Code sessions on this machine that name the step's ticket: `id`, `title`, `state` (`running`, `idle`, `ended`), `end` (ISO time), at the last watch pass. |
| `steps[].prs` | no | PRs linked to the step: `url` and `state` (`open`, `draft`, `merged`, `closed`) at the last watch pass. |
| `gates` | no | External gates on the path. |
| `gates[].id`, `title` | yes | As for steps. Ids must not repeat across steps and gates. |
| `gates[].before` | yes | The step id the gate holds back. That step is also blocked by the gate. |
| `gates[].status` | no | The status of the ticket or sign-off that holds the gate, at the last watch pass. |
| `decisions[].question` | yes | An open decision. `default` is optional. Remove it once decided. |
| `side_track[].title` | yes | A gap outside the goal. `ticket`, `link` and `id` are optional. |
| `watch` | no | Set when the user chose to watch: `how` (`loop`, `scheduled`, `manual`), `interval`, `last_checked` (ISO time). Removed when watching stops. |

`status`, `prs`, `sessions` and `watch` are written by a watch pass. `focus` ignores
them; it keeps its own statuses.

## What `focus` makes of it

- One `plan` node under the topic, linking `map_url`.
- Each step: a `todo` item with its ticket, in path order, blocked by the step
  before it (or its own `blocked_by`) and by its gates. Only an unblocked step
  shows in the board's "needs you" queue.
- Each gate: a `waiting` item, listed under "waiting on others".
- Each decision: a `question` item. Each side-track entry: a `followup` item.
- Importing again after a replan keeps statuses, updates titles, links and
  relations, and marks open items that left the plan as `moved`.
