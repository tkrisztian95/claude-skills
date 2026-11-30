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

    def test_target_outside_root_is_rejected(self):
        self.rule("api.md", API_RULE)
        base = self.root / "repo"
        base.mkdir()
        (base / ".claude/rules").mkdir(parents=True)
        (base / ".claude/rules/api.md").write_text(API_RULE, encoding="utf-8")
        (base / ".claude/rules/rules-map.json").write_text(
            json.dumps({"../escaped/AGENTS.md": [".claude/rules/api.md"]}),
            encoding="utf-8")
        for flag in (["--write"], []):
            r = subprocess.run(
                [sys.executable, str(SCRIPT), "--root", str(base), *flag],
                capture_output=True, text=True)
            self.assertEqual(r.returncode, 2)
            self.assertIn("../escaped/AGENTS.md", r.stderr)
        self.assertFalse((self.root / "escaped").exists())

    def test_absolute_target_is_rejected(self):
        self.rule("api.md", API_RULE)
        with tempfile.TemporaryDirectory() as other:
            target = str(pathlib.Path(other) / "AGENTS.md")
            self.write_map({target: [".claude/rules/api.md"]})
            r = self.run_script("--write")
            self.assertEqual(r.returncode, 2)
            self.assertIn(target, r.stderr)
            self.assertFalse(pathlib.Path(target).exists())

    def test_rule_outside_root_is_rejected(self):
        base = self.root / "repo"
        (base / ".claude/rules").mkdir(parents=True)
        (self.root / "secret.md").write_text("secret", encoding="utf-8")
        (base / ".claude/rules/rules-map.json").write_text(
            json.dumps({"AGENTS.md": ["../secret.md"]}), encoding="utf-8")
        r = subprocess.run(
            [sys.executable, str(SCRIPT), "--root", str(base), "--write"],
            capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)
        self.assertIn("../secret.md", r.stderr)
        self.assertFalse((base / "AGENTS.md").exists())

    def test_non_utf8_rule_exits_2_naming_file(self):
        (self.root / ".claude/rules/bad.md").write_bytes(b"\xff\xfe\x00bad")
        self.write_map({"AGENTS.md": [".claude/rules/bad.md"]})
        r = self.run_script()
        self.assertEqual(r.returncode, 2)
        self.assertIn(".claude/rules/bad.md", r.stderr)
        self.assertNotIn("Traceback", r.stderr)

    def test_target_that_is_a_directory_exits_2(self):
        self.rule("web.md", WEB_RULE)
        (self.root / "AGENTS.md").mkdir()
        self.write_map({"AGENTS.md": [".claude/rules/web.md"]})
        for flag in (["--write"], []):
            r = self.run_script(*flag)
            self.assertEqual(r.returncode, 2)
            self.assertIn("AGENTS.md", r.stderr)
            self.assertNotIn("Traceback", r.stderr)

    def test_empty_rule_list_exits_2_naming_target(self):
        self.write_map({"src/AGENTS.md": []})
        r = self.run_script("--write")
        self.assertEqual(r.returncode, 2)
        self.assertIn("src/AGENTS.md", r.stderr)
        self.assertFalse((self.root / "src").exists())

    def test_invalid_json_map_exits_2(self):
        (self.root / ".claude/rules/rules-map.json").write_text("{nope", encoding="utf-8")
        r = self.run_script()
        self.assertEqual(r.returncode, 2)
        self.assertIn("rules-map.json", r.stderr)

    def test_map_that_is_not_an_object_exits_2(self):
        self.write_map([".claude/rules/web.md"])
        r = self.run_script()
        self.assertEqual(r.returncode, 2)
        self.assertIn("rules-map.json", r.stderr)

    def test_crlf_rule_passes_check_after_write(self):
        (self.root / ".claude/rules/web.md").write_bytes(
            b"---\r\npaths:\r\n  - x\r\n---\r\n# Web\r\n\r\nBody.\r\n")
        self.write_map({"AGENTS.md": [".claude/rules/web.md"]})
        self.assertEqual(self.run_script("--write").returncode, 0)
        self.assertNotIn("paths:", self.target("AGENTS.md"))
        self.assertEqual(self.run_script().returncode, 0)


if __name__ == "__main__":
    unittest.main()
