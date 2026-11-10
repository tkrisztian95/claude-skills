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
     check", "scoped per organization");
   - the repo's `CLAUDE.md` and `AGENTS.md` files on each changed file's path
     (see "CLAUDE.md and AGENTS.md compliance" below).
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
6. **Check that docs match the code.** For each changed doc (README, `docs/**`,
   changelog, code comment), check every concrete claim it makes against the code
   at `$head`: command names, flags, options, defaults, file paths, config keys,
   output and examples. A claim the code contradicts is a finding. Cite the
   `doc-file:line` and the `code-file:line`. On a docs-only PR this is the main
   check.

Read every file at the PR head. When the working tree is not at `$head` (see
SKILL.md, "Pin the base and the head"), use `git show $head:<path>` and
`git grep <pattern> $head`, not the files on disk.

## CLAUDE.md and AGENTS.md compliance

The repo's agent guidance files are rules too. Check them in the same lens:

1. **Collect the files, path-scoped.** For each changed file, walk from the repo
   root down to that file's directory and collect every `CLAUDE.md` and
   `AGENTS.md` on the way. A file in `src/api/` is governed by `./CLAUDE.md`,
   `./src/CLAUDE.md` and `./src/api/CLAUDE.md` (and the `AGENTS.md` siblings),
   not by `./docs/CLAUDE.md`. Read them at the PR head
   (`git show $head:<path>`). Triage may hand you the list already. Only files in the repo count: a reviewer's personal
   `~/.claude/CLAUDE.md` is not a rule of this repo.

   It checks the files in the `$head` commit, not on disk, so it works when the
   PR is not checked out:

   ```bash
   git diff --name-only "$base...$head" | while IFS= read -r f; do
     d=$(dirname "$f")
     while :; do
       for g in CLAUDE.md AGENTS.md; do
         p="$d/$g"; [ "$d" = . ] && p="$g"
         git cat-file -e "$head:$p" 2>/dev/null && echo "$f <- $p"
       done
       [ "$d" = . ] && break
       d=$(dirname "$d")
     done
   done
   ```

2. **Flag only a rule you can quote.** A finding needs the exact rule text, the
   guidance file and line it comes from, and the changed line that breaks it.
   The rule must apply to that file: it is in a guidance file on the file's path,
   and its wording covers this kind of file or change. No quote, no finding.
   General advice ("keep functions small") is not a rule unless the file states
   it as one.
3. **Respect silenced rules.** Skip a violation that the code explicitly
   silences: a lint-ignore or suppression comment (`eslint-disable-next-line`,
   `# noqa`, `// @ts-expect-error`, `#[allow(...)]`, `// NOSONAR`), or a comment
   that names the rule and says why it does not apply here.
4. **Cite both sides**, as below: `CLAUDE.md:line` (with the quoted rule) and
   `code-file:line`. The checker re-reads the rule, so put the quote in the
   problem text.

Example: `Should fix | scripts/sync.sh:12 | breaks "Every script starts with
set -euo pipefail" (scripts/CLAUDE.md:8) | add set -euo pipefail after the
shebang`.

## Citing

Spec-compliance findings cite **both** sides: `spec-file:line` for the requirement
and `code-file:line` for the violation. Where possible, include the concrete
sequence that breaks the requirement.
