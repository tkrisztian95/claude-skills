#!/usr/bin/env python3
"""Tests for review-reply-gate.py. Run: python3 -m unittest discover -s <this dir>"""

import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest

GATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "review-reply-gate.py")
TID = "PRRT_kwDOAbc123"

REPLY = (
    "gh api graphql -f query='mutation { addPullRequestReviewThreadReply(input: "
    '{pullRequestReviewThreadId: "' + TID + '", body: "Fixed in commit abc1234."}) { comment { id } } }\''
)
RESOLVE = "gh api graphql -f query='mutation { resolveReviewThread(input: {threadId: \"" + TID + "\"}) { thread { id } } }'"

BASE = f"""
## {TID} — copilot — src/foo.ts:42
- Claim: `items` can be undefined and `.map` throws
- Probe (confirm): `npm test -- foo.test.ts -t "undefined items"` → FAIL on branch (TypeError)
- Probe (disprove): caller bar.ts:88 guards path A only; path B unguarded, claim holds
"""

INTRODUCED = BASE + """- Verdict: real
- Base check: passes on main @ 5c803beb, the new path B is added by this PR
- Scope: introduced
- Fix: 0123abcd guard `items ?? []`
- Verify (after): same test → PASS
- Inverse check: non-empty `items` test still PASS
"""


class GateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ledger = os.path.join(self.tmp.name, "ledger")
        os.makedirs(os.path.join(self.ledger, "acme", "app"))

    def tearDown(self):
        self.tmp.cleanup()

    def write_ledger(self, body):
        with open(os.path.join(self.ledger, "acme", "app", "pr-7.md"), "w", encoding="utf-8") as fh:
            fh.write("# acme/app PR 7\n" + textwrap.dedent(body) + "\n## PRRT_other — x — y\n- Claim: other\n")

    def run_gate(self, command, tool="Bash", cwd=None):
        payload = {"tool_name": tool, "tool_input": {"command": command}, "cwd": cwd or self.tmp.name}
        env = dict(os.environ, CLAUDE_REVIEW_LEDGER_DIR=self.ledger)
        return subprocess.run(
            [sys.executable, GATE], input=json.dumps(payload), capture_output=True, text=True, env=env
        )

    def assertAllowed(self, proc):
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def assertBlocked(self, proc, needle):
        self.assertEqual(proc.returncode, 2, "expected block, got allow")
        self.assertIn(needle, proc.stderr)

    # --- pass-through -------------------------------------------------------
    def test_unrelated_commands_pass(self):
        self.assertAllowed(self.run_gate("npm test"))
        self.assertAllowed(self.run_gate("grep -n resolveReviewThread AGENTS.md"))
        self.assertAllowed(self.run_gate("gh pr view 7 --json reviewThreads"))
        self.assertAllowed(self.run_gate(REPLY, tool="Edit"))

    def test_read_only_graphql_passes(self):
        self.assertAllowed(self.run_gate("gh api graphql -f query='{ repository(owner:\"a\",name:\"b\") { id } }'"))

    # --- missing record / id -------------------------------------------------
    def test_reply_without_record_blocks(self):
        self.assertBlocked(self.run_gate(REPLY), "no ledger record")

    def test_mutation_without_thread_id_blocks(self):
        cmd = "gh api graphql -f query='mutation($t:ID!){ resolveReviewThread(input:{threadId:$t}){ thread{id} } }' -F t=$T"
        self.assertBlocked(self.run_gate(cmd), "could not find a `PRRT_")

    def test_rest_reply_route_blocks(self):
        cmd = "gh api repos/acme/app/pulls/7/comments/123/replies -f body='Fixed'"
        self.assertBlocked(self.run_gate(cmd), "addPullRequestReviewThreadReply")

    def test_rest_read_of_comments_passes(self):
        self.assertAllowed(self.run_gate("gh api repos/acme/app/pulls/comments/123/replies"))

    # --- evidence rules --------------------------------------------------------
    def test_complete_introduced_record_allows_reply_and_resolve(self):
        self.write_ledger(INTRODUCED)
        self.assertAllowed(self.run_gate(REPLY))
        self.assertAllowed(self.run_gate(RESOLVE))

    def test_bold_field_style_is_parsed(self):
        self.write_ledger(INTRODUCED.replace("- Claim:", "**Claim:**").replace("- Verdict:", "**Verdict:**"))
        self.assertAllowed(self.run_gate(RESOLVE))

    def test_placeholder_evidence_blocks(self):
        self.write_ledger(INTRODUCED.replace("same test → PASS", "TODO"))
        self.assertBlocked(self.run_gate(REPLY), "missing `Verify (after)`")

    def test_missing_disprove_probe_blocks(self):
        self.write_ledger(INTRODUCED.replace("- Probe (disprove):", "- Notes:"))
        self.assertBlocked(self.run_gate(REPLY), "missing `Probe (disprove)`")

    def test_fix_without_sha_blocks(self):
        self.write_ledger(INTRODUCED.replace("0123abcd guard", "guarded"))
        self.assertBlocked(self.run_gate(REPLY), "commit SHA")

    def test_missing_inverse_check_blocks(self):
        self.write_ledger(INTRODUCED.replace("- Inverse check: non-empty `items` test still PASS\n", ""))
        self.assertBlocked(self.run_gate(RESOLVE), "missing `Inverse check`")

    def test_real_without_base_check_blocks(self):
        self.write_ledger(INTRODUCED.replace("- Base check:", "- Notes:"))
        self.assertBlocked(self.run_gate(REPLY), "missing `Base check`")

    def test_unknown_verdict_blocks(self):
        self.write_ledger(INTRODUCED.replace("- Verdict: real", "- Verdict: probably"))
        self.assertBlocked(self.run_gate(REPLY), "`Verdict` must start with one of")

    def test_followup_needs_link(self):
        rec = BASE + "- Verdict: real\n- Base check: reproduces on main too\n- Scope: pre-existing-followup\n"
        self.write_ledger(rec + "- Follow-up: will file later\n")
        self.assertBlocked(self.run_gate(RESOLVE), "missing `Follow-up` link")
        self.write_ledger(rec + "- Follow-up: INT-912\n")
        self.assertAllowed(self.run_gate(RESOLVE))

    def test_pre_existing_required_needs_reason(self):
        rec = INTRODUCED.replace("Scope: introduced", "Scope: pre-existing-required")
        self.write_ledger(rec)
        self.assertBlocked(self.run_gate(REPLY), "missing `Required because`")
        self.write_ledger(rec + "- Required because: server rejects the PR's extracted HTML without it\n")
        self.assertAllowed(self.run_gate(REPLY))

    def test_reviewer_wrong_needs_only_base_fields(self):
        self.write_ledger(BASE + "- Verdict: reviewer-wrong — guard at bar.ts:12 covers path B\n")
        self.assertAllowed(self.run_gate(REPLY))

    def test_needs_discussion_allows_reply_blocks_resolve(self):
        self.write_ledger(BASE + "- Verdict: needs-discussion\n")
        self.assertAllowed(self.run_gate(REPLY))
        self.assertBlocked(self.run_gate(RESOLVE), "do not resolve")

    def test_query_read_from_file_is_checked(self):
        qfile = os.path.join(self.tmp.name, "q.graphql")
        with open(qfile, "w", encoding="utf-8") as fh:
            fh.write('mutation { resolveReviewThread(input: {threadId: "' + TID + '"}) { thread { id } } }')
        self.assertBlocked(self.run_gate("gh api graphql -F query=@q.graphql"), "no ledger record")
        self.write_ledger(INTRODUCED)
        self.assertAllowed(self.run_gate("gh api graphql -F query=@q.graphql"))

    def test_every_thread_in_a_batch_is_checked(self):
        self.write_ledger(INTRODUCED)
        cmd = RESOLVE + " && gh api graphql -f query='mutation { resolveReviewThread(input: {threadId: \"PRRT_other\"}) { thread { id } } }'"
        self.assertBlocked(self.run_gate(cmd), "PRRT_other")


if __name__ == "__main__":
    unittest.main()
