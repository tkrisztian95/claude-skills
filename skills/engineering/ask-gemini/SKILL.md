---
name: ask-gemini
description: Send a short summary of what Claude is doing plus the open decision points to the Gemini CLI for an independent second opinion. Use when the user says "/ask-gemini", "ask gemini", "get a second opinion", "what does gemini think", or wants an outside model to weigh in on the current task or a decision.
trigger: /ask-gemini
---

# /ask-gemini

Ask **Gemini** (separate model, separate context) to react to what Claude is doing. Claude writes a brief summary and the decision points; Gemini gives feedback. Gemini sees only what's passed — genuine outside opinion.

Requires `gemini` on PATH. Headless form: `gemini -p "<prompt>"`.

## Steps

1. **Write a short brief** of the current task — a few sentences, no code dumps:
   - **Summary:** what the task is and what Claude has done / is proposing.
   - **Decision points:** the open questions Claude wants feedback on, as a numbered list.
2. **Send it to Gemini, read-only:**
   ```bash
   gemini -p "$BRIEF" --approval-mode plan --skip-trust
   ```
   - `--approval-mode plan` keeps Gemini read-only (no edits, no commands).
   - `--skip-trust` is required for headless runs — without it Gemini drops to interactive `default` mode in untrusted folders and the call fails. (Equivalent: export `GEMINI_CLI_TRUST_WORKSPACE=true`.)
   - Add `-m <model>` to pick a model.
3. **Relay Gemini's feedback** to the user. Summarize its take on each decision point, then add where you agree or disagree and why. Gemini is a second opinion, not the decider — you arbitrate.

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

- Always run read-only (`--approval-mode plan`) — Gemini reviews, it must not edit files or run commands.
- `-p` is mandatory; without it the CLI launches interactive and hangs.
- Keep the brief tight — summary + decision points, not the whole diff. The point is judgment on decisions, not a code audit.
- If `gemini` is missing, tell the user to install it rather than failing silently.
