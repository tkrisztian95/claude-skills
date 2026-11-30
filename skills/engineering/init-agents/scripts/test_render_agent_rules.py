"""Tests for assets/path-rules/render-agent-rules.py.

Run: python3 -m unittest discover -s skills/engineering/init-agents/scripts -v
"""
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

SCRIPT = (pathlib.Path(__file__).resolve().parent.parent
          / "assets" / "path-rules" / "render-agent-rules.py")

API_RULE = """---
paths:
  - "src/api/**"
---
# API rules

Never change a response shape without a version bump.
"""
WEB_RULE = "# Web rules\n\nKeep components small.\n"


class RenderTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = pathlib.Path(self._tmp.name)
        (self.root / ".claude/rules").mkdir(parents=True)

    def rule(self, name, text):
        (self.root / ".claude/rules" / name).write_text(text, encoding="utf-8")

    def write_map(self, mapping):
        (self.root / ".claude/rules/rules-map.json").write_text(
            json.dumps(mapping), encoding="utf-8")

    def run_script(self, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--root", str(self.root), *args],
            capture_output=True, text=True)

    def target(self, rel):
        return (self.root / rel).read_text(encoding="utf-8")

    def test_renders_one_rule(self):
        self.rule("api.md", API_RULE)
        self.write_map({"src/api/AGENTS.md": [".claude/rules/api.md"]})
        r = self.run_script("--write")
        self.assertEqual(r.returncode, 0, r.stderr)
        out = self.target("src/api/AGENTS.md")
        self.assertIn("Never change a response shape", out)
        self.assertIn("Generated", out)
        self.assertIn(".claude/rules/api.md", out)

    def test_concatenates_in_map_order(self):
        self.rule("api.md", API_RULE)
        self.rule("web.md", WEB_RULE)
        self.write_map({"AGENTS.md": [".claude/rules/web.md", ".claude/rules/api.md"]})
        self.assertEqual(self.run_script("--write").returncode, 0)
        out = self.target("AGENTS.md")
        self.assertLess(out.index("Web rules"), out.index("API rules"))

    def test_frontmatter_stripped(self):
        self.rule("api.md", API_RULE)
        self.write_map({"AGENTS.md": [".claude/rules/api.md"]})
        self.run_script("--write")
        out = self.target("AGENTS.md")
        self.assertNotIn("paths:", out)
        self.assertNotIn('"src/api/**"', out)

    def test_rule_without_frontmatter_used_whole(self):
        self.rule("web.md", WEB_RULE)
        self.write_map({"AGENTS.md": [".claude/rules/web.md"]})
        self.run_script("--write")
        self.assertIn("# Web rules\n\nKeep components small.", self.target("AGENTS.md"))

    def test_check_passes_after_write(self):
        self.rule("api.md", API_RULE)
        self.write_map({"src/api/AGENTS.md": [".claude/rules/api.md"]})
        self.run_script("--write")
        r = self.run_script()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_check_fails_and_names_target_after_rule_change(self):
        self.rule("api.md", API_RULE)
        self.write_map({"src/api/AGENTS.md": [".claude/rules/api.md"]})
        self.run_script("--write")
        self.rule("api.md", API_RULE + "\nNew gotcha.\n")
        r = self.run_script()
        self.assertEqual(r.returncode, 1)
        self.assertIn("src/api/AGENTS.md", r.stdout)

    def test_check_fails_for_missing_target(self):
        self.rule("api.md", API_RULE)
        self.write_map({"src/api/AGENTS.md": [".claude/rules/api.md"]})
        r = self.run_script()
        self.assertEqual(r.returncode, 1)
        self.assertIn("src/api/AGENTS.md", r.stdout)

    def test_missing_rule_file_is_an_error_naming_the_file(self):
        self.write_map({"AGENTS.md": [".claude/rules/nope.md"]})
        r = self.run_script("--write")
        self.assertEqual(r.returncode, 2)
        self.assertIn(".claude/rules/nope.md", r.stderr)
        self.assertFalse((self.root / "AGENTS.md").exists())

    def test_absent_map_exits_zero_with_message(self):
        r = self.run_script()
        self.assertEqual(r.returncode, 0)
        self.assertIn("rules-map.json", r.stdout)

    def test_empty_map_exits_zero_with_message(self):
        self.write_map({})
        r = self.run_script()
        self.assertEqual(r.returncode, 0)
        self.assertIn("nothing to render", r.stdout)


if __name__ == "__main__":
    unittest.main()
