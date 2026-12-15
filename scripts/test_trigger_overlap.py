"""Unit tests for scripts/trigger_overlap.py. Run: python3 -m unittest discover -s scripts -p 'test_*.py' -v"""

import contextlib
import io
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import trigger_overlap  # noqa: E402


class Overlap(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def skill(self, bucket, name, description, folded=True):
        d = os.path.join(self.root, "skills", bucket, name)
        os.makedirs(d)
        desc = f"description: >-\n  {description}\n" if folded else f'description: "{description}"\n'
        with open(os.path.join(d, "SKILL.md"), "w") as f:
            f.write(f"---\nname: {name}\n{desc}allowed-tools: Bash\n---\n\n# {name}\n")

    def run_main(self, *argv, ci=False):
        # Set GITHUB_ACTIONS either way: CI itself sets it to "true" for every step.
        buf = io.StringIO()
        env = {"GITHUB_ACTIONS": "true" if ci else "false"}
        with mock.patch.dict(os.environ, env, clear=False), contextlib.redirect_stdout(buf):
            code = trigger_overlap.main(["--root", self.root, *argv])
        return code, buf.getvalue()

    def test_reads_folded_and_quoted_descriptions(self):
        self.skill("productivity", "alpha", 'Use when the user says \\"ship the invoice batch\\".', folded=False)
        self.skill("productivity", "beta", 'Use when the user says "close the books".')
        got = {n: d for n, _, d in trigger_overlap.load(self.root, None)}
        self.assertEqual(got["alpha"], 'Use when the user says "ship the invoice batch".')
        self.assertIn('"close the books"', got["beta"])

    def test_warns_when_a_phrase_ranks_another_skill_first(self):
        self.skill("productivity", "billing", 'Send invoices. Use when the user says "export refund report".')
        self.skill("productivity", "refunds", "Refund report export: build the refund report and export refunds.")
        found = trigger_overlap.overlaps(trigger_overlap.load(self.root, None))
        self.assertEqual([(r["skill"], r["other"]) for r in found], [("billing", "refunds")])

    def test_no_warning_when_own_skill_wins_or_phrase_is_one_word(self):
        self.skill(
            "productivity", "billing", 'Invoices and billing. Use when the user says "send the invoices" or "post".'
        )
        self.skill("productivity", "post-merge", "After a merge: post, post, post.")
        self.assertEqual(trigger_overlap.overlaps(trigger_overlap.load(self.root, None)), [])

    def test_unshipped_buckets_only_with_all(self):
        self.skill("productivity", "billing", 'Use when the user says "export refund report".')
        self.skill("personal", "refunds", "Refund report export: build the refund report and export refunds.")
        self.assertEqual([n for n, _, _ in trigger_overlap.load(self.root, trigger_overlap.SHIPPED)], ["billing"])
        self.assertEqual(len(trigger_overlap.load(self.root, None)), 2)

    def test_exit_code_and_annotations(self):
        self.skill("productivity", "billing", 'Send invoices. Use when the user says "export refund report".')
        self.skill("productivity", "refunds", "Refund report export: build the refund report and export refunds.")
        code, out = self.run_main()
        self.assertEqual(code, 0)
        self.assertIn('warn billing: trigger "export refund report" ranks refunds first', out)
        code, out = self.run_main("--strict", ci=True)
        self.assertEqual(code, 1)
        self.assertIn("::warning file=skills/productivity/billing/SKILL.md::billing:", out)


if __name__ == "__main__":
    unittest.main()
