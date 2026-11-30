"""Structural checks for the init-agents templates.

Run: python3 -m unittest discover -s skills/personal/init-agents/scripts -v
"""
import pathlib
import re
import unittest

ASSETS = pathlib.Path(__file__).resolve().parent.parent / "assets"
# Strings from the project these templates were generalised from.
BANNED = ["KNIME", "knime", "unit:", "operations.json", "openapi.json", "mvnw", "set-version.sh"]


def read(rel):
    return (ASSETS / rel).read_text(encoding="utf-8")


def h2(text):
    return re.findall(r"^## (.+)$", text, flags=re.M)


class Base(unittest.TestCase):
    def test_base_headings_in_order(self):
        self.assertEqual(h2(read("AGENTS.base.md")), [
            "Orient before acting", "Plan before changes", "Commit style",
            "Branches & identity", "PR & review etiquette", "Release",
            "When the workflow fails"])

    def test_base_has_no_openspec_or_issue_step(self):
        base = read("AGENTS.base.md").lower()
        for word in ["openspec", "opsx", "tracks #", "closes #", "gh issue"]:
            self.assertNotIn(word, base)

    def test_base_markers(self):
        base = read("AGENTS.base.md")
        self.assertEqual(base.count("<!-- PROCESS-LEVEL -->"), 1)
        self.assertEqual(base.count("<!-- MODULES -->"), 1)
        self.assertTrue(base.rstrip().endswith("<!-- MODULES -->"))

    def test_base_is_complete_without_modules(self):
        base = read("AGENTS.base.md")
        for phrase in ["approves", "what changes, where, in what order",
                       "how a failure would be noticed", "draft",
                       "one per logical step", "docs/charter.md"]:
            self.assertIn(phrase, base)


class Moved(unittest.TestCase):
    def test_openspec_module(self):
        m = read("modules/openspec-workflow.md")
        self.assertEqual(h2(m)[0], "OpenSpec workflow")
        for phrase in ["/opsx:propose", "/opsx:apply", "/opsx:archive",
                       "openspec validate", "is that plan"]:
            self.assertIn(phrase, m)

    def test_issue_first_module(self):
        m = read("modules/issue-first.md")
        self.assertEqual(h2(m)[0], "Issue first")
        for phrase in ["{{OWNER_REPO}}", "Tracks #", "Closes #"]:
            self.assertIn(phrase, m)


class Adr(unittest.TestCase):
    def test_module_headings(self):
        self.assertEqual(h2(read("modules/adr-workflow.md"))[:2],
                         ["Which workflow?", "ADR workflow"])

    def test_module_rules(self):
        m = read("modules/adr-workflow.md")
        for phrase in ["never self-accept", "Open questions", "docs/adr-NNNN-",
                       "docs(adr): propose ADR-NNNN", "status line",
                       "docs/diagrams/", "docs/charter.md", "approved plan"]:
            self.assertIn(phrase, m)

    def test_template_sections(self):
        self.assertEqual(h2(read("adr/template.md")), [
            "Context", "Decision", "Open questions",
            "Alternatives considered", "Consequences"])

    def test_adr_0001_is_accepted(self):
        a = read("adr/0001-record-architecture-decisions.md")
        self.assertIn("**Status:** Accepted", a)
        self.assertIn("{{DATE}}", a)

    def test_index_lists_only_0001(self):
        r = read("adr/README.md")
        self.assertEqual(len(re.findall(r"^\| \[\d{4}\]", r, flags=re.M)), 1)

    def test_workflow_diagram_is_mermaid(self):
        self.assertIn("```mermaid", read("diagrams/workflow.md"))


class AiUsage(unittest.TestCase):
    def test_module(self):
        m = read("modules/ai-usage-record.md")
        self.assertEqual(h2(m)[0], "AI usage record")
        for phrase in ["docs/ai-usage.md", "ai-logs/", "mv -n", "overrides"]:
            self.assertIn(phrase, m)

    def test_template_has_decisions_table(self):
        self.assertIn("| Topic | AI proposed | What I decided | Where |",
                      read("ai-usage.md"))


SKILL = ASSETS.parent / "SKILL.md"
ORDER = ["adr-workflow", "openspec-workflow", "issue-first", "review-skills",
         "gitnexus", "data-structure-sync", "playwright-visual", "ui-ux-pro-max",
         "ui-accessible-components", "ideas-inbox", "ai-usage-record"]


class Skill(unittest.TestCase):
    def test_every_module_file_is_named_in_skill(self):
        text = SKILL.read_text(encoding="utf-8")
        files = sorted(p.stem for p in (ASSETS / "modules").glob("*.md"))
        self.assertEqual(files, sorted(ORDER))
        for name in ORDER:
            self.assertIn(f"`{name}`", text)

    def test_order_line(self):
        flat = " ".join(SKILL.read_text(encoding="utf-8").split())
        self.assertIn(", ".join(ORDER), flat)

    def test_description_fits_cap(self):
        text = SKILL.read_text(encoding="utf-8")
        fm = text.split("---")[1]
        desc = re.search(r"description: >-\n((?:  .*\n)+)", fm).group(1)
        self.assertLessEqual(len(" ".join(desc.split())), 1536)

    def test_file_creation_and_refresh_rules(self):
        text = SKILL.read_text(encoding="utf-8")
        for phrase in ["never overwrite", "docs/adrs/", "docs/ai-usage.md",
                       "<!-- PROCESS-LEVEL -->", "Process level"]:
            self.assertIn(phrase, text)


class DryRunFindings(unittest.TestCase):
    """Defects found by following the skills in scratch repos."""

    def test_refresh_has_an_algorithm(self):
        text = " ".join(SKILL.read_text(encoding="utf-8").split())
        for phrase in ["template-owned", "OpenSpec lifecycle",
                       "carried over verbatim"]:
            self.assertIn(phrase, text)

    def test_refresh_reuses_the_repo_slug(self):
        text = " ".join(SKILL.read_text(encoding="utf-8").split())
        self.assertIn("reuse the slug the existing `AGENTS.md` already has", text)
        self.assertIn("`OWNER/REPO`", text)

    def test_owner_repo_replaced_after_modules(self):
        text = SKILL.read_text(encoding="utf-8")
        self.assertLess(text.index("Replace the `<!-- MODULES -->` marker"),
                        text.index("Replace `{{OWNER_REPO}}`"))

    def test_openspec_keeps_release_check_at_archive(self):
        self.assertIn("After archiving, assess", read("modules/openspec-workflow.md"))

    def test_openspec_squares_with_plan_first(self):
        m = " ".join(read("modules/openspec-workflow.md").split())
        self.assertIn("the proposal's own branch and files", m)
        self.assertIn("one logical step is one task section", m)

    def test_adr_module_works_without_a_charter(self):
        m = " ".join(read("modules/adr-workflow.md").split())
        self.assertIn("`docs/charter.md` when it exists", m)
        self.assertIn("straight to `main`", m)


class NoProjectSpecifics(unittest.TestCase):
    def test_banned_strings(self):
        for path in ASSETS.rglob("*.md"):
            text = path.read_text(encoding="utf-8")
            for word in BANNED:
                self.assertNotIn(word, text, f"{word} in {path}")


if __name__ == "__main__":
    unittest.main()
