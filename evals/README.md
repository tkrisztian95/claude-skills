# Evals

Measurements for the shipped skills. Run them before and after a change to a
skill's `description` or to the layout of its `SKILL.md`, and put the numbers
in the PR. They call `claude -p`, so they cost tokens: they are not part of CI.

| Eval | What it measures | When to run it |
| --- | --- | --- |
| [`static_metrics.py`](static_metrics.py) | Characters the skills add to Claude Code's skill listing, descriptions over the spec's 1024-char limit, body lines and estimated body tokens. Free, no model calls. | Any change to a SKILL.md. |
| [`trigger/run_trigger_eval.py`](trigger/run_trigger_eval.py) | Routing: for each query in [`trigger/eval_set.json`](trigger/eval_set.json), which skill Claude invokes, if any. Reports routing accuracy on the positive queries and the false-trigger rate on the near-miss negatives. | A change to any `description` or `when_to_use`. |
| [`recall/run_recall_eval.py`](recall/run_recall_eval.py) | Whether Claude still finds text that moved from a SKILL.md body into `references/`. Questions in [`recall/questions.json`](recall/questions.json) ask for facts that exist only in the moved files. | Moving text out of a SKILL.md body. |

## Running

From the repo root:

```bash
python3 evals/static_metrics.py

# Routing, in two scenarios. 'isolated' loads only this plugin; 'crowded' loads
# your own installed plugins too (the installed copy of this plugin is disabled,
# so the working copy is the only one).
python3 evals/trigger/run_trigger_eval.py --plugin-dir . --eval-set evals/trigger/eval_set.json \
  --scenario isolated --runs 2 --out /tmp/isolated.json
python3 evals/trigger/run_trigger_eval.py --plugin-dir . --eval-set evals/trigger/eval_set.json \
  --scenario crowded --runs 2 --out /tmp/crowded.json

python3 evals/recall/run_recall_eval.py --plugin-dir . --runs 2 --out /tmp/recall.json
```

The recall eval runs `claude -p` with no extra read approval, as an installed
user's background job would: `claude -p` denies a `Read` outside the working
directory unless something approves it. A skill whose instructions point at
its own `references/` files needs `allowed-tools: Read` in its frontmatter, or
those reads are denied. `--approve-reads` adds the plugin dir with `--add-dir`
to separate "the skill can't read the file" from "Claude doesn't look for it".

To compare two versions, export the old one first (`git archive <ref> | tar -x -C /tmp/old`)
and pass `--plugin-dir /tmp/old`. Don't edit the working copy while a run is
going: the run reads the skills as it goes.

## How the routing eval works, and its limits

- Each query runs `claude -p` and is stopped at the first tool call, before the
  tool runs. Only read-only tools (`Skill`, `Read`, `Glob`, `Grep`) are offered,
  so no query can push, post or edit anything.
- The result is the first action: our skill, another plugin's skill, a
  non-skill tool (`tool:Grep`), or `none`. A query that makes Claude look for
  context first counts as a miss, so write queries that carry their own context.
- In the `crowded` scenario, Claude Code's listing budget decides which skills
  keep their description, ranked by how often you use each skill. Results
  differ between machines: compare rounds on the same machine.
- Two runs per query is a small sample: one query is about 2 points of
  accuracy. Treat a change of one or two queries as noise unless it repeats.

Skill-creator's own `run_eval.py` tests one skill at a time as a temporary
command. That does not fit this repo: an installed copy of this plugin
competes with the temporary command, and it cannot show two of these skills
competing with each other.

## Results

[`trigger/results/`](trigger/results/) holds the rounds from the first
context-cost pass: `r0` is the baseline, `r1` the round after the description
trim, and `r4` the round after the body split and the jira / linear pointers.
`*-static.json` is the matching `static_metrics.py` output. `r0` and `r1` used
the first version of `eval_set.json`, whose second-opinion query referred to a
design the session could not see; compare rounds on the other 53 queries:

| Round | Routing, isolated | Routing, crowded | False triggers | Listing chars |
| --- | --- | --- | --- | --- |
| r0 baseline | 0.988 | 0.930 | 0.0 | 20602 |
| r1 descriptions trimmed | 1.0 | 0.977 | 0.0 | 9445 |
| r4 final | 1.0 | 0.977 | 0.0 | 9430 |

The remaining crowded miss is jira → linear: with hundreds of skills
installed, the listing budget drops `jira`'s description, so it shows by name
only. No description change reaches a skill whose description is not shown.

[`recall/results/`](recall/results/) holds the recall check for the split of
`pr-findings` and `open-pr` (`old` = before the split, `new` = after):

| Version | Reads approved | No approval (`claude -p`, background job) |
| --- | --- | --- |
| Before the split | 32/32 | 32/32 |
| After the split | 32/32 | 20/32 |

With reads approved, the split loses nothing. Without approval, `claude -p`
denies reading the skill's own `references/` files. A `Read` allow rule for the
plugin folder in your settings fixes that (checked by hand:
`Read(//<plugin dir>/**)`). Don't use `allowed-tools: Read` in the skill
instead: any `allowed-tools` makes the Skill call itself need approval, so
`claude -p` fails to load the skill at all.
