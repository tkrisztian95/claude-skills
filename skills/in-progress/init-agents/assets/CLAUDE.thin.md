# Claude Code

All agent guidance for this project lives in [AGENTS.md](AGENTS.md) — the single
source of truth. This file is intentionally thin: it imports `AGENTS.md` via
Claude Code's `@<path>` syntax so the full contents load into memory
automatically.

Add or edit guidance in `AGENTS.md`, not here. The only content that belongs in
this file is Claude-specific harness wiring (hooks, settings pointers, generated
tool blocks) that doesn't apply to other agents.

@AGENTS.md
