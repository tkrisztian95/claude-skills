---
name: second-opinion
description: >-
  Send a short summary of what Claude is doing plus the open decision points to a
  separate model — Gemini (cloud, via the Gemini CLI) or a local model (via
  Ollama) — for an independent second opinion, then relay its take.
when_to_use: >-
  Use when the user types "/second-opinion" (optionally with a backend and model,
  e.g. "/second-opinion ollama qwen3"), or says "ask gemini", "ask ollama", "get a
  second opinion", "what does gemini/ollama think", "sanity-check this with
  another model", or wants an outside model to weigh in on the current task or a
  decision.
argument-hint: "[gemini|ollama] [model]"
---

# /second-opinion

Ask a **separate model** (separate context) to react to what Claude is doing.
Claude writes a brief summary and the decision points; the other model gives
feedback. It sees only what's passed — a genuine outside opinion.

Arguments: `$ARGUMENTS` — optional `[gemini|ollama] [model]`.

## Steps

1. **Choose the backend and model.**
   - First argument `gemini` or `ollama` (or the user said "ask gemini" / "ask
     ollama") picks the backend. A second argument picks the model.
   - Otherwise prefer `gemini` if it's on PATH, else `ollama`. If both exist,
     default to `gemini` and mention Ollama is available. If neither is
     installed, say so and name the install step rather than failing silently.
   - **Ollama model:** the argument, else `$OLLAMA_MODEL`, else run `ollama list`
     and pick an installed chat model (skip embedding models such as
     `*-embed-*`). Tell the user which model you picked. The model must appear in
     `ollama list` — `ollama run` auto-pulls a missing model, so never run one
     that isn't installed; tell the user to `ollama pull <model>` instead.
   - **Gemini model:** the argument via `-m <model>`, else omit `-m` (CLI default).

2. **Write a short brief** from the template below — a few sentences, no code
   dumps. **Data handling — the brief leaves this session:**
   - Never include secrets, tokens, API keys, credentials, customer or personal
     data, internal URLs, or large chunks of proprietary code. Describe the code
     instead of pasting it.
   - **Gemini is a cloud service.** If the repo looks work/private — `gh repo view
     --json visibility -q .visibility` is not `PUBLIC`, the remote is a company or
     self-hosted host, or you can't tell — show the user the exact brief and ask
     before sending it. Send only on a clear yes.
   - Local Ollama keeps the brief on the machine, so skip the asking step there
     (the content rules still apply).

3. **Send it non-interactively, via a file on stdin** (no argv quoting or length
   limits). Write the brief into a fresh empty temp dir and call the backend in
   the same shell command — shell variables don't persist between calls.

   **Gemini** — run from the empty dir, read-only:
   ```bash
   d=$(mktemp -d) && cat > "$d/brief.md" <<'EOF'
   <brief>
   EOF
   (cd "$d" && gemini --approval-mode plan --skip-trust \
     -p "Answer the second-opinion request above. Do not use any tools." < brief.md)
   rm -rf "$d"
   ```
   - `-p` forces headless mode; its text is appended to the stdin input.
   - `--approval-mode plan` is Gemini's read-only mode.
   - `--skip-trust` trusts the workspace for this session only. Without it,
     headless runs in an untrusted folder exit with `FatalUntrustedWorkspaceError`.
     From the empty temp dir it trusts only that dir, never the repo.
   - Caveat: in headless runs Gemini auto-approves `exit_plan_mode` and then
     switches to YOLO, so plan mode is not a hard guarantee. Always run from the
     empty temp dir, never from the repo, and keep the "no tools" instruction.

   **Ollama:**
   Same temp-file pattern, then:
   ```bash
   ollama run <model> < "$d/brief.md"
   ```
   - Plain text model, no tool access — inherently read-only.
   - Stdin input means a single non-interactive prompt; no REPL.

4. **Relay the feedback** to the user. Name which backend/model answered.
   Summarize its take on each decision point, then add where you agree or disagree
   and why. It's a second opinion, not the decider — you arbitrate.

## Prompt template

```
You are an experienced engineer giving a quick second opinion. You have no other
context than what is below — react only to this. Do not use tools.

SUMMARY:
<what the task is and what Claude did / proposes — a few sentences>

DECISION POINTS (give your take on each):
1. <decision / open question>
2. ...

Be direct and specific. For each point: your recommendation and the one reason that
drives it. Flag anything risky or missing. Keep it short.
```

## Notes

- Keep the brief tight — summary + decision points, not the whole diff. The point
  is judgment on decisions, not a code audit.
- Report which model gave the opinion so the user can weigh it (cloud Gemini vs a
  local Ollama model differ in capability).
- If the call fails (auth error, quota, missing model), quote the shortest
  decisive error line and offer the other backend. Don't retry in a loop.
