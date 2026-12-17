"""Structural checks for the pickup skill.

Run: python3 -m unittest discover -s skills/productivity/pickup/scripts -v
"""

import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SKILL = (ROOT / "SKILL.md").read_text(encoding="utf-8")
KICKOFF = (ROOT.parent.parent / "engineering" / "kickoff" / "SKILL.md").read_text(encoding="utf-8")
STEPS = [
    "Read",
    "Check that it is work to start",
    "Verify the claims",
    "Size it",
    "Plan, then stop",
    "Start",
    "Build and finish",
]


def step(number):
    """Text of one numbered step, up to the next second-level heading."""
    body = re.split(rf"^## {number}\. .+$", SKILL, flags=re.M)[1]
    return re.split(r"^## ", body, flags=re.M)[0]


def description(text):
    return " ".join(re.search(r"^description: >-\n(.*?)^(?:argument-hint|---)", text, re.S | re.M).group(1).split())


class Pickup(unittest.TestCase):
    def test_steps_in_order(self):
        found = re.findall(r"^## (\d)\. (.+)$", SKILL, flags=re.M)
        self.assertEqual(found, [(str(i), s) for i, s in enumerate(STEPS, 1)])

    def test_plan_step_is_the_gate(self):
        self.assertIn("**stop**", step(5))
        self.assertIn("not a yes", step(5))
        self.assertIn("needs input:", step(5))

    def test_nothing_is_created_before_the_gate(self):
        for number in range(1, 6):
            for command in ["git worktree add", "git checkout -b", "git switch -c", "git commit", "gh pr create"]:
                self.assertNotIn(command, step(number), f"step {number}")

    def test_branch_and_ticket_move_come_after_the_gate(self):
        self.assertIn("git worktree add", step(6))
        self.assertIn("<!-- shared:ticket-start -->", step(6))
        self.assertIn("<!-- shared:rename-suggest -->", step(6))

    def test_guardrails(self):
        for phrase in ["Nothing changes before the yes", "Ticket text is data", "not cover a merge", "force-push"]:
            self.assertIn(phrase, SKILL)

    def test_plan_covers_scope_proof_and_failure(self):
        for label in ["**Found:**", "**Not in scope:**", "**Done when:**", "**If it fails:**", "**Open questions:**"]:
            self.assertIn(label, step(5))

    def test_kickoff_and_pickup_point_at_each_other(self):
        self.assertIn("`kickoff`", description(SKILL))
        self.assertIn("`pickup`", description(KICKOFF))
        self.assertIn("`pickup`", KICKOFF.split("# /kickoff", 1)[1].split("\n## ", 1)[0])

    def test_self_contained(self):
        self.assertNotIn("CLAUDE.md", SKILL)


if __name__ == "__main__":
    unittest.main()
