---
name: second-opinion
description: >-
  Send a short summary of what Claude is doing plus the open decision points to a
  separate model — Gemini (via the Gemini CLI) or a local model (via Ollama) — for
  an independent second opinion, then relay its take. Use when the user says
  "/second-opinion", "/ask-gemini", "/ask-ollama", "ask gemini", "ask ollama",
  "get a second opinion", "what does gemini/ollama think", or wants an outside
  model to weigh in on the current task or a decision.
trigger: /second-opinion
---

# /second-opinion

Ask a **separate model** (separate context) to react to what Claude is doing.
Claude writes a brief summary and the decision points; the other model gives
feedback. It sees only what's passed — a genuine outside opinion.

Two backends, pick by availability or user request:

- **Gemini** — the `gemini` CLI. Headless: `gemini -p "<prompt>"`. Cloud model.
- **Ollama** — the `ollama` CLI. Headless: `ollama run <model> "<prompt>"`. Local
  model, no network, no agentic tools (it can't touch files or run commands).

## Steps

1. **Choose the backend.**
   - If the user named one ("ask ollama" / "ask gemini" / "/ask-ollama"), use it.
   - Otherwise prefer `gemini` if it's on PATH; else `ollama` if it's on PATH. If
     both exist and the user didn't say, default to `gemini` and mention Ollama is
     available. If neither is installed, tell the user to install one rather than
     failing silently.

2. **Write a short brief** of the current task — a few sentences, no code dumps:
   - **Summary:** what the task is and what Claude has done / is proposing.
   - **Decision points:** the open questions Claude wants feedback on, numbered.

3. **Send it, read-only.**

   **Gemini:**
   ```bash
   gemini -p "$BRIEF" --approval-mode plan --skip-trust
   ```
   - `--approval-mode plan` keeps Gemini read-only (no edits, no commands).
   - `--skip-trust` is required for headless runs — without it Gemini drops to
     interactive `default` mode in untrusted folders and the call fails.
     (Equivalent: export `GEMINI_CLI_TRUST_WORKSPACE=true`.)
   - `-p` is mandatory; without it the CLI launches interactive and hangs.
   - Add `-m <model>` to pick a model.

   **Ollama:**
   ```bash
   ollama run "${OLLAMA_MODEL:-llama3.1}" "$BRIEF"
   ```
   - Pick the model with `OLLAMA_MODEL` or a positional arg; `ollama list` shows
     what's installed locally. If the named model isn't present, tell the user to
     `ollama pull <model>` rather than triggering a silent long download.
   - Ollama is a plain text model with no tool access, so it's inherently
     read-only — no extra safety flags needed.
   - Use a non-interactive single prompt (pass the brief as the argument); don't
     open the interactive REPL.

4. **Relay the feedback** to the user. Name which backend/model answered.
   Summarize its take on each decision point, then add where you agree or disagree
   and why. It's a second opinion, not the decider — you arbitrate.

## Prompt template

```
You are an experienced engineer giving a quick second opinion. You have no other
context than what is below — react only to this.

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
- Gemini must run read-only (`--approval-mode plan`) — it reviews, it must not edit
  files or run commands. Ollama has no tools, so this is moot there.
- Report which model gave the opinion so the user can weigh it (cloud Gemini vs a
  local Ollama model differ in capability).
- If the chosen backend's CLI is missing, say so and name the install step
  (`gemini` install, or `ollama pull <model>`), rather than failing silently.
