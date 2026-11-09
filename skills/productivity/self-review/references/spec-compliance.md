# The spec-compliance lens

Code can be internally consistent and still not do what was promised. This lens
reviews the diff against its **governing spec**, not against itself. Have the agent:

1. **Find the spec.** Look in this order and use everything that applies:
   - spec files the PR adds or touches, and the main specs for the area it changes
     (e.g. OpenSpec `openspec/specs/**`, `openspec/changes/**` including `archive/`,
     `design.md`, ADRs, RFCs);
   - machine contracts the code must honour (OpenAPI / AsyncAPI / JSON Schema,
     published type definitions);
   - the linked ticket's acceptance criteria (Jira / Linear / GitHub issue in the PR
     body);
   - the PR description's own claims ("no adapter change", "exactly once per
     check", "scoped per organization").
   If none exists, say so in the findings. Don't invent one.
2. **Check requirement text, not just scenarios.** For every MUST / SHALL / "at
   most" / "exactly" in a requirement the change touches, trace the code path that
   satisfies it, including transitions *between* runs: start, cancel, re-run,
   switch, reload. Scenarios are examples. When the requirement is stricter than
   its scenarios, the code has to meet the requirement.
3. **Flag scenario gaps.** If a requirement's wording forbids a behaviour that no
   scenario or test covers, report it. Suggest the missing scenario, and report the
   test that copies the narrower scenario wording.
4. **Verify the PR's claims.** Each factual claim in the description is a mini-spec.
   Confirm it against the code and contracts, e.g. that no new value crosses a
   published interface when the PR says "no contract change".
5. **Flag undocumented behaviour.** A behaviour change with no requirement backing
   it (a new side effect, a widened scope, a changed default) is a finding even if
   the code is correct. The spec should record it.

Spec-compliance findings cite **both** sides: `spec-file:line` for the requirement
and `code-file:line` for the violation. Where possible, include the concrete
sequence that breaks the requirement.
