"""Structural checks for the kickoff skill.

Run: python3 -m unittest discover -s skills/engineering/kickoff/scripts -v
"""

import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SKILL = (ROOT / "SKILL.md").read_text(encoding="utf-8") if (ROOT / "SKILL.md").exists() else ""
STAGES = [
    "Detect",
    "Brief",
    "Charter",
    "Guidance",
    "Foundation ADRs",
    "Scaffold",
    "First vertical slice",
    "Feature track",
    "Hand over",
]


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


class Kickoff(unittest.TestCase):
    def test_frontmatter(self):
        self.assertTrue(SKILL.startswith("---\nname: kickoff\n"))

    def test_stage_headings_in_order(self):
        found = re.findall(r"^## Stage (\d)\. (.+)$", SKILL, flags=re.M)
        self.assertEqual(found, [(str(i), s) for i, s in enumerate(STAGES)])

    def test_every_stage_but_first_and_last_has_a_gate(self):
        parts = re.split(r"^## Stage \d\. .+$", SKILL, flags=re.M)[1:]
        self.assertEqual(len(parts), 9)
        for body in parts[1:8]:
            self.assertIn("**Gate:**", body.split("\n## ")[0])

    def test_guardrails(self):
        for phrase in [
            "Never self-accept",
            "one gate per turn",
            "never overwrite",
            "git config user.email",
            "accepted ADR",
            "docs/charter.md",
            ".github/CODEOWNERS",
        ]:
            self.assertIn(phrase, SKILL)

    def test_skill_states_init_agents_dependency(self):
        self.assertRegex(SKILL, r"`init-agents`[^\n]*not installed|not installed[^\n]*`init-agents`")

    def test_charter_sections(self):
        self.assertEqual(
            re.findall(r"^## (.+)$", read("assets/charter.md"), flags=re.M),
            ["Purpose", "Goals", "Non-goals", "Success criteria", "Constraints", "Owners", "Process level", "Source"],
        )

    def test_pr_template_sections(self):
        self.assertEqual(
            re.findall(r"^## (.+)$", read("assets/pull_request_template.md"), flags=re.M),
            ["Summary", "Changes", "Screenshot", "Test plan"],
        )

    def test_no_project_specifics(self):
        for p in ROOT.rglob("*.md"):
            for w in ["KNIME", "knime", "unit:", "mvnw"]:
                self.assertNotIn(w, p.read_text(encoding="utf-8"), f"{w} in {p}")


class Playbook(unittest.TestCase):
    def test_sections(self):
        p = read("references/playbook.md")
        self.assertEqual(
            re.findall(r"^## (.+)$", p, flags=re.M),
            [
                "Starting a project",
                "Two tracks and the router",
                "ADR rules",
                "Git and pull requests",
                "Working with an AI",
                "When the process fails, it becomes a rule",
                "What to scale down",
            ],
        )
        self.assertEqual(p.count("```mermaid"), 1)
        for stage in STAGES[1:8]:
            self.assertIn(stage, p)


class DryRunFindings(unittest.TestCase):
    """Defects found by following the skill in a scratch repo."""

    def test_state_is_recorded_in_the_repo(self):
        flat = " ".join(SKILL.split())
        for phrase in ["docs/kickoff.md", "skipped", "declined"]:
            self.assertIn(phrase, flat)

    def test_kickoff_git_rule_overrides_agents_md(self):
        self.assertIn("overrides the branch rule in `AGENTS.md`", " ".join(SKILL.split()))

    def test_old_init_agents_is_caught(self):
        self.assertIn("`assets/modules/adr-workflow.md`", SKILL)

    def test_stage_2_commit_contents(self):
        self.assertIn("every file stages 1 and 2 created", " ".join(SKILL.split()))

    def test_status_template(self):
        k = read("assets/kickoff.md")
        for stage in STAGES[1:8]:
            self.assertIn(stage, k)


class FinalReview(unittest.TestCase):
    """Findings from the whole-branch review."""

    def setUp(self):
        self.flat = " ".join(SKILL.split())
        self.stage = dict(zip(range(9), re.split(r"^## Stage \d\. .+$", SKILL, flags=re.M)[1:]))

    def test_open_stage_resumes_at_first_unfinished_step(self):
        self.assertIn("first unfinished step", self.flat)
        self.assertIn("## Foundation decisions", read("assets/kickoff.md"))
        self.assertIn("Foundation decisions", " ".join(self.stage[4].split()))
        self.assertIn("already accepted", " ".join(self.stage[7].split()))

    def test_stage_3_needs_the_adr_workflow_not_just_agents_md(self):
        self.assertIn("`## ADR workflow`", self.stage[0])

    def test_stage_0_checks_open_branches(self):
        self.assertIn("open branches and pull requests", " ".join(self.stage[0].split()))

    def test_rows_name_a_commit_subject(self):
        self.assertIn("commit subject", " ".join(self.stage[0].split()))

    def test_scaffold_gets_a_plan_first(self):
        self.assertIn("Give the plan first", self.stage[5])
        self.assertIn("Give the plan first", self.stage[6])

    def test_stage_plans_go_in_an_approval_dialog(self):
        for n in (5, 6):
            self.assertIn("approval dialog", " ".join(self.stage[n].split()))

    def test_feature_track_offers_openspecui(self):
        self.assertIn("OpenSpecUI", self.stage[7])

    def test_first_pr_needs_the_user_to_name_it(self):
        self.assertIn("ask the user to name the push", " ".join(self.stage[6].split()))


if __name__ == "__main__":
    unittest.main()
