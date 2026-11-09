# Jira routing for this repo

The `jira` skill reads this file to pick a default project and parent epic for
new tickets created from this repo, so it doesn't have to ask every time.

- **Default project**: `PROJ`
- **Default parent epic**: `PROJ-NN` — "<epic name>"

## Area → epic routing

When the ticket subject matches an area below, use that project/epic. Otherwise
fall back to the default above, or ask.

| Topic / area        | Project | Parent epic                  |
| ------------------- | ------- | ---------------------------- |
| <area name>         | `PROJ`  | `PROJ-NN` — "<epic name>"    |
| <another area>      | `PROJ`  | `PROJ-MM` — "<epic name>"    |

## Read-only projects

Projects the team has frozen because tracking moved elsewhere. The `jira` skill
still views and searches these, but never creates, edits, comments on,
transitions, or links work items in them. It points you to the tracker named
here instead. Delete the placeholder row if you have none.

| Project | Status                     | Tracked in instead |
| ------- | -------------------------- | ------------------ |
| `PROJ`  | Read-only since YYYY-MM-DD | <other tracker>    |

## Notes

- `<area>` is **not** a project key — never pass it as `--project`.
- If the project or parent is unclear from the request, ask — don't guess.
