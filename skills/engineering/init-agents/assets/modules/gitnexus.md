## GitNexus — Code Intelligence

This project is indexed by GitNexus. Use the GitNexus MCP tools to understand
code, assess impact, and navigate safely.

> If any GitNexus tool warns the index is stale, run `npx gitnexus analyze` first.

### Always

- **Run impact analysis before editing any symbol.** Before modifying a function,
  class, or method, run `gitnexus_impact({target: "symbolName", direction:
  "upstream"})` and report the blast radius (callers, affected processes, risk).
- **Run `gitnexus_detect_changes()` before committing** to verify changes only
  touch expected symbols and flows.
- **Warn on HIGH or CRITICAL risk** before proceeding.
- **Treat an empty impact result as unknown, not safe.** With no callers found,
  `gitnexus_impact` reports risk `UNKNOWN`: confirm with a text search before
  calling the change safe.
- Explore with `gitnexus_query({query: "concept"})` instead of grepping; get full
  symbol context with `gitnexus_context({name: "symbolName"})`.

### Never

- Edit a symbol without first running `gitnexus_impact` on it.
- Ignore HIGH / CRITICAL risk warnings.
- Rename with find-and-replace — use `gitnexus_rename` (understands the call graph).
- Commit without running `gitnexus_detect_changes()`.
