#!/usr/bin/env python3
"""Tests for review-reply-gate.py. Run: python3 -m unittest discover -s <this dir>"""

import importlib.util
import json
import os
import re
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
RESOLVE = (
    "gh api graphql -f query='mutation { resolveReviewThread(input: {threadId: \"" + TID + "\"}) { thread { id } } }'"
)

BASE = f"""
## {TID} — copilot — src/foo.ts:42
- Claim: `items` can be undefined and `.map` throws
- Probe (confirm): `npm test -- foo.test.ts -t "undefined items"` → FAIL on branch (TypeError)
- Probe (disprove): caller bar.ts:88 guards path A only; path B unguarded, claim holds
"""

INTRODUCED = (
    BASE
    + """- Verdict: real
- Base check: passes on main @ 5c803beb, the new path B is added by this PR
- Scope: introduced
- Fix: 0123abcd guard `items ?? []`
- Verify (after): same test → PASS
- Inverse check: non-empty `items` test still PASS
"""
)

POSTED = '- Posted: 2026-11-10T14:03:00Z, reply + resolve, approved by "post and resolve 1, 3"\n'
NOT_POSTED = '- Not posted: not in the approved subset ("post 1, 3")\n'

TEMPLATE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "ledger-template.md")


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
        self.assertAllowed(self.run_gate('gh api graphql -f query=\'{ repository(owner:"a",name:"b") { id } }\''))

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

    # --- reused evidence ---------------------------------------------------------
    CONFIRM = '`npm test -- foo.test.ts -t "undefined items"` → FAIL on branch (TypeError)'

    def other_record(self, tid, confirm, file="pr-7.md"):
        body = (
            f"\n## {tid} — coderabbit — src/foo.ts:50\n- Claim: another claim\n"
            f"- Probe (confirm): {confirm}\n- Probe (disprove): looked at callers, nothing else\n"
            "- Verdict: reviewer-wrong — guarded\n"
        )
        with open(os.path.join(self.ledger, "acme", "app", file), "a", encoding="utf-8") as fh:
            fh.write(body)

    def test_word_for_word_copy_in_the_same_pr_blocks(self):
        self.write_ledger(INTRODUCED)
        self.other_record("PRRT_two", self.CONFIRM)
        self.assertBlocked(self.run_gate(REPLY), "repeats PRRT_two's `Probe (confirm)` word for word in this PR")

    def test_declared_reuse_passes_silently(self):
        self.write_ledger(INTRODUCED.replace("- Probe (confirm): ", "- Probe (confirm): Same probe as PRRT_two: "))
        self.other_record("PRRT_two", self.CONFIRM)
        proc = self.run_gate(REPLY)
        self.assertAllowed(proc)
        self.assertEqual(proc.stdout, "")

    def test_copy_from_another_pr_warns_but_allows(self):
        self.write_ledger(INTRODUCED)
        self.other_record("PRRT_old", self.CONFIRM, file="pr-3.md")
        proc = self.run_gate(REPLY)
        self.assertAllowed(proc)
        out = json.loads(proc.stdout)
        self.assertIn("repeats PRRT_old's `Probe (confirm)` word for word", out["systemMessage"])
        self.assertIn("pr-3.md", out["systemMessage"])
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "PreToolUse")
        self.assertEqual(out["hookSpecificOutput"]["additionalContext"], out["systemMessage"])

    def test_near_copy_warns_but_allows(self):
        self.write_ledger(INTRODUCED)
        self.other_record("PRRT_two", self.CONFIRM.replace("(TypeError)", "(TypeError again)"))
        proc = self.run_gate(REPLY)
        self.assertAllowed(proc)
        self.assertIn("nearly copies PRRT_two's `Probe (confirm)`", json.loads(proc.stdout)["systemMessage"])

    def test_short_and_unrelated_evidence_is_not_compared(self):
        self.write_ledger(INTRODUCED)
        self.other_record("PRRT_two", "same test → PASS")
        self.other_record("PRRT_three", "`npm run e2e -- checkout.spec.ts` → FAIL on branch (timeout 30s)")
        proc = self.run_gate(REPLY)
        self.assertAllowed(proc)
        self.assertEqual(proc.stdout, "")

    def test_without_bm25_copy_exact_copies_still_block(self):
        lone = os.path.join(self.tmp.name, "lone")
        os.makedirs(lone)
        script = os.path.join(lone, "review-reply-gate.py")
        with open(GATE, encoding="utf-8") as src, open(script, "w", encoding="utf-8") as dst:
            dst.write(src.read())
        self.write_ledger(INTRODUCED)
        self.other_record("PRRT_two", self.CONFIRM)
        payload = {"tool_name": "Bash", "tool_input": {"command": REPLY}, "cwd": self.tmp.name}
        env = dict(os.environ, CLAUDE_REVIEW_LEDGER_DIR=self.ledger)
        proc = subprocess.run(
            [sys.executable, script], input=json.dumps(payload), capture_output=True, text=True, env=env
        )
        self.assertBlocked(proc, "word for word")

    def test_a_record_is_never_compared_with_itself_whatever_its_heading(self):
        for heading in (f"## `{TID}` — copilot — src/foo.ts:42", f"## 1. {TID} — copilot", f"## {TID}: copilot"):
            with self.subTest(heading=heading):
                self.write_ledger(INTRODUCED.replace(f"## {TID} — copilot — src/foo.ts:42", heading))
                proc = self.run_gate(REPLY)
                self.assertAllowed(proc)
                self.assertEqual(proc.stdout, "")

    def test_a_section_without_a_thread_id_is_not_a_record(self):
        self.write_ledger(INTRODUCED)
        with open(os.path.join(self.ledger, "acme", "app", "pr-7.md"), "a", encoding="utf-8") as fh:
            fh.write(f"\n## Notes\n- Probe (confirm): {self.CONFIRM}\n")
        proc = self.run_gate(REPLY)
        self.assertAllowed(proc)
        self.assertEqual(proc.stdout, "")

    SUITE = "`python3 -m unittest discover -s scripts` -> 53 passed, 0 failed"

    def test_shared_verify_run_in_the_same_pr_warns_not_blocks(self):
        self.write_ledger(INTRODUCED.replace("same test → PASS", self.SUITE))
        with open(os.path.join(self.ledger, "acme", "app", "pr-7.md"), "a", encoding="utf-8") as fh:
            fh.write(f"\n## PRRT_two — x — src/b.ts:1\n- Claim: other\n- Verify (after): {self.SUITE}\n")
        proc = self.run_gate(REPLY)
        self.assertAllowed(proc)
        self.assertIn("repeats PRRT_two's `Verify (after)` word for word", json.loads(proc.stdout)["systemMessage"])

    def test_an_unrelated_thread_id_in_the_field_is_not_declared_reuse(self):
        self.write_ledger(INTRODUCED.replace(self.CONFIRM, self.CONFIRM + " (similar to acme/shop#12 PRRT_zzz999)"))
        self.other_record("PRRT_two", self.CONFIRM)
        self.assertBlocked(self.run_gate(REPLY), "repeats PRRT_two's `Probe (confirm)` word for word in this PR")

    def test_declared_reuse_must_name_the_thread_it_copies(self):
        named_wrong = INTRODUCED.replace("- Probe (confirm): ", "- Probe (confirm): Same probe as PRRT_three: ")
        self.write_ledger(named_wrong)
        self.other_record("PRRT_two", self.CONFIRM)
        self.assertBlocked(self.run_gate(REPLY), "repeats PRRT_two's")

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
        self.write_ledger(rec + "- Follow-up: ENG-912\n")
        self.assertAllowed(self.run_gate(RESOLVE))

    def test_introduced_followup_needs_link_and_reason_but_no_fix(self):
        rec = (
            BASE
            + "- Verdict: real\n- Base check: passes on main, path B is new in this PR\n- Scope: introduced-followup\n"
        )
        reason = "- Deferred because: needs a schema change; user agreed to ship without it\n"
        self.write_ledger(rec + reason + "- Follow-up: will file later\n")
        self.assertBlocked(self.run_gate(RESOLVE), "missing `Follow-up` link")
        self.write_ledger(rec + "- Follow-up: ENG-912\n")
        self.assertBlocked(self.run_gate(REPLY), "missing `Deferred because`")
        # No Fix / Verify (after) / Inverse check: the fix lands in the follow-up.
        self.write_ledger(rec + reason + "- Follow-up: ENG-912\n")
        self.assertAllowed(self.run_gate(REPLY))
        self.assertAllowed(self.run_gate(RESOLVE))

    def test_introduced_with_deferred_prose_points_to_introduced_followup(self):
        rec = BASE + "- Verdict: real\n- Base check: passes on main\n- Scope: introduced, deferred to a follow-up\n"
        self.write_ledger(rec + "- Follow-up: ENG-912\n")
        self.assertBlocked(self.run_gate(REPLY), "`Scope: introduced-followup`")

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

    # --- reply bodies kept in files -------------------------------------------
    # Thread ids can differ only by letter case (…UTCX / …UTCx). On a
    # case-insensitive disk (macOS, Windows) files named by them overwrite each
    # other, and one thread gets another thread's reply.
    @staticmethod
    def reply_from(body_arg):
        return (
            f"gh api graphql -f threadId={TID} {body_arg} -f query='mutation($threadId:ID!,$body:String!)"
            "{ addPullRequestReviewThreadReply(input:{pullRequestReviewThreadId:$threadId, body:$body})"
            "{ comment { url } } }'"
        )

    def test_body_file_named_by_thread_id_blocks(self):
        self.write_ledger(INTRODUCED)
        for body_arg in (
            f"-F body=@{TID}.md",
            f"-F body=@/tmp/replies/{TID}.md",
            f'-f body="$(cat replies/{TID}.txt)"',
            f"-F body=@replies/{TID}/body.md",
        ):
            with self.subTest(body_arg=body_arg):
                self.assertBlocked(self.run_gate(self.reply_from(body_arg)), "named by a thread id")

    def test_body_file_named_by_index_passes(self):
        self.write_ledger(INTRODUCED)
        for body_arg in (
            "-F body=@reply-6.md",
            '-f body="$(cat /tmp/replies/reply-6.md)"',
            f"-f body='Fixed in commit 0123abcd. See {TID}.'",
        ):
            with self.subTest(body_arg=body_arg):
                self.assertAllowed(self.run_gate(self.reply_from(body_arg)))

    def test_every_thread_in_a_batch_is_checked(self):
        self.write_ledger(INTRODUCED)
        cmd = (
            RESOLVE
            + " && gh api graphql -f query='mutation { resolveReviewThread(input: {threadId: \"PRRT_other\"}) { thread { id } } }'"
        )
        self.assertBlocked(self.run_gate(cmd), "PRRT_other")

    # --- thread ids that contain or end in "-" -----------------------------------
    # GitHub node ids are base64url, so "-" and "_" are id characters. A word
    # boundary (\b) is the wrong edge for them.
    def test_thread_id_ending_in_dash_finds_its_record(self):
        tid = "PRRT_kwDOAbc12-"
        self.write_ledger(INTRODUCED.replace(TID, tid))
        self.assertAllowed(self.run_gate(REPLY.replace(TID, tid)))
        self.assertAllowed(self.run_gate(RESOLVE.replace(TID, tid)))

    def test_thread_id_does_not_match_a_longer_id_in_a_heading(self):
        # Only PRRT_...123- and PRRT_...123-x have records. PRRT_...123 has none.
        self.write_ledger(INTRODUCED.replace(TID, TID + "-") + INTRODUCED.replace(TID, TID + "-x"))
        self.assertBlocked(self.run_gate(REPLY), f"{TID}: no ledger record")

    # --- consent lines (Posted / Not posted) -----------------------------------
    # The gate checks evidence, not consent: these lines must parse without
    # changing the outcome either way.
    def test_posted_line_keeps_complete_record_allowed(self):
        self.write_ledger(INTRODUCED + POSTED)
        self.assertAllowed(self.run_gate(REPLY))
        self.assertAllowed(self.run_gate(RESOLVE))

    def test_posted_line_does_not_stand_in_for_evidence(self):
        self.write_ledger(INTRODUCED.replace("- Inverse check: non-empty `items` test still PASS\n", "") + POSTED)
        self.assertBlocked(self.run_gate(REPLY), "missing `Inverse check`")

    def test_not_posted_line_keeps_record_allowed(self):
        self.write_ledger(BASE + "- Verdict: reviewer-wrong — guard at bar.ts:12 covers path B\n" + NOT_POSTED)
        self.assertAllowed(self.run_gate(REPLY))

    def test_consent_lines_do_not_lift_needs_discussion_resolve_block(self):
        self.write_ledger(BASE + "- Verdict: needs-discussion\n" + POSTED)
        self.assertBlocked(self.run_gate(RESOLVE), "do not resolve")


def load_gate_module():
    spec = importlib.util.spec_from_file_location("review_reply_gate", GATE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ReuseFailsOpenTest(unittest.TestCase):
    def test_an_error_in_the_reuse_check_lets_a_complete_record_through(self):
        import contextlib
        import io
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            ledger = os.path.join(tmp, "ledger")
            os.makedirs(os.path.join(ledger, "acme", "app"))
            with open(os.path.join(ledger, "acme", "app", "pr-7.md"), "w", encoding="utf-8") as fh:
                fh.write("# acme/app PR 7\n" + textwrap.dedent(INTRODUCED))
            gate = load_gate_module()
            payload = {"tool_name": "Bash", "tool_input": {"command": REPLY}, "cwd": tmp}
            out = io.StringIO()
            with contextlib.ExitStack() as stack:
                stack.enter_context(mock.patch.dict(os.environ, {"CLAUDE_REVIEW_LEDGER_DIR": ledger}))
                stack.enter_context(mock.patch.object(gate, "all_records", side_effect=RuntimeError("disk gone")))
                stack.enter_context(mock.patch("sys.stdin", io.StringIO(json.dumps(payload))))
                stack.enter_context(contextlib.redirect_stdout(out))
                self.assertEqual(gate.main(), 0)
            self.assertEqual(out.getvalue(), "")


class ParseFieldsTest(unittest.TestCase):
    def setUp(self):
        self.gate = load_gate_module()

    def test_consent_lines_parse_with_colons_in_the_time(self):
        fields = self.gate.parse_fields(INTRODUCED + POSTED + NOT_POSTED)
        self.assertEqual(fields["posted"], '2026-11-10T14:03:00Z, reply + resolve, approved by "post and resolve 1, 3"')
        self.assertEqual(fields["not posted"], 'not in the approved subset ("post 1, 3")')
        # Evidence fields are unchanged by the consent lines.
        self.assertEqual(fields["verdict"], "real")
        self.assertTrue(self.gate.filled(fields, "Inverse check"))
        self.assertEqual(self.gate.check_record(fields, "resolve"), [])

    def test_template_record_names_every_field(self):
        with open(TEMPLATE, encoding="utf-8") as fh:
            record = fh.read().split("\n## ", 1)[1]
        names = set(self.gate.parse_fields(record))
        expected = {n.lower() for n in self.gate.BASE_FIELDS + self.gate.FIX_FIELDS}
        expected |= {
            "base check",
            "scope",
            "required because",
            "deferred because",
            "follow-up",
            "reply",
            "posted",
            "not posted",
        }
        self.assertLessEqual(expected, names)


SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL_MD = os.path.join(SKILL_DIR, "SKILL.md")


def skill_hook_command():
    """The PreToolUse command from SKILL.md frontmatter (kept on one single-quoted line)."""
    with open(SKILL_MD, encoding="utf-8") as fh:
        front = fh.read().split("\n---\n", 1)[0]
    m = re.search(r"^\s*command:\s*'(.*)'\s*$", front, re.M)
    assert m, "no single-quoted `command:` line in SKILL.md frontmatter"
    return m.group(1).replace("''", "'")


def settings_hook_command():
    """The command from the always-on settings.json snippet in SKILL.md."""
    with open(SKILL_MD, encoding="utf-8") as fh:
        text = fh.read()
    block = re.search(r"```json\n(\{\n  \"hooks\".*?)\n```", text, re.S)
    assert block, "no settings.json hooks snippet in SKILL.md"
    return json.loads(block.group(1))["hooks"]["PreToolUse"][0]["hooks"][0]["command"]


class HookCommandTest(unittest.TestCase):
    """Run the hook commands SKILL.md registers, as Claude Code would (`sh -c`), per install layout."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = os.path.join(self.tmp.name, "home")
        self.ledger = os.path.join(self.tmp.name, "empty-ledger")
        os.makedirs(self.home)
        os.makedirs(self.ledger)

    def tearDown(self):
        self.tmp.cleanup()

    def link_skill(self, *parts):
        """Symlink the real skill dir at <tmp>/<parts...>; return that path."""
        dest = os.path.join(self.tmp.name, *parts)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        os.symlink(SKILL_DIR, dest)
        return dest

    def run_hook(self, command, command_line=REPLY, **env_overrides):
        env = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_PLUGIN_ROOT", "CLAUDE_PROJECT_DIR")}
        env.update(HOME=self.home, CLAUDE_REVIEW_LEDGER_DIR=self.ledger, **env_overrides)
        payload = {"tool_name": "Bash", "tool_input": {"command": command_line}, "cwd": self.tmp.name}
        return subprocess.run(
            ["/bin/sh", "-c", command], input=json.dumps(payload), capture_output=True, text=True, env=env
        )

    def assertGateRan(self, proc):
        # REPLY has no ledger record, so a running gate blocks it.
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertIn("no ledger record", proc.stderr)

    # --- frontmatter (skill-scoped) hook --------------------------------------
    def test_skill_hook_plugin_install(self):
        root = os.path.join(self.tmp.name, "plugin")
        self.link_skill("plugin", "skills", "productivity", "address-review")
        self.assertGateRan(self.run_hook(skill_hook_command(), CLAUDE_PLUGIN_ROOT=root))

    def test_skill_hook_standalone_skill_dir(self):
        # Observed: for a non-plugin skill, Claude Code sets CLAUDE_PLUGIN_ROOT to the skill's own dir.
        self.assertGateRan(self.run_hook(skill_hook_command(), CLAUDE_PLUGIN_ROOT=SKILL_DIR))

    def test_skill_hook_project_skill(self):
        self.link_skill("proj", ".claude", "skills", "address-review")
        self.assertGateRan(self.run_hook(skill_hook_command(), CLAUDE_PROJECT_DIR=os.path.join(self.tmp.name, "proj")))

    def test_skill_hook_home_symlink(self):
        self.link_skill("home", ".claude", "skills", "address-review")
        self.assertGateRan(self.run_hook(skill_hook_command()))

    def test_skill_hook_allows_unrelated_commands(self):
        self.assertEqual(self.run_hook(skill_hook_command(), "npm test", CLAUDE_PLUGIN_ROOT=SKILL_DIR).returncode, 0)

    def test_skill_hook_fails_open_when_script_missing(self):
        proc = self.run_hook(skill_hook_command(), CLAUDE_PLUGIN_ROOT=os.path.join(self.tmp.name, "nowhere"))
        self.assertEqual(proc.returncode, 0, proc.stderr)

    # --- always-on settings.json variant --------------------------------------
    def test_settings_hook_home_symlink(self):
        self.link_skill("home", ".claude", "skills", "address-review")
        self.assertGateRan(self.run_hook(settings_hook_command()))

    def test_settings_hook_plugin_cache(self):
        self.link_skill(
            "home",
            ".claude",
            "plugins",
            "cache",
            "mkt",
            "tkrisztian95-skills",
            "1.0.0",
            "skills",
            "productivity",
            "address-review",
        )
        self.assertGateRan(self.run_hook(settings_hook_command()))

    def test_settings_hook_fails_open_when_script_missing(self):
        self.assertEqual(self.run_hook(settings_hook_command()).returncode, 0)


if __name__ == "__main__":
    unittest.main()
