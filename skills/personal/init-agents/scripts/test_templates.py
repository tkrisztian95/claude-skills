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


class NoProjectSpecifics(unittest.TestCase):
    def test_banned_strings(self):
        for path in ASSETS.rglob("*.md"):
            text = path.read_text(encoding="utf-8")
            for word in BANNED:
                self.assertNotIn(word, text, f"{word} in {path}")


if __name__ == "__main__":
    unittest.main()
