"""Unit tests for scripts/gate_misses.py. Run: python3 -m unittest discover -s scripts -p 'test_*.py' -v"""

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gate_misses  # noqa: E402

SAVE = "mcp__tracker__save_issue"
PR = {"command": "gh pr create --draft --title t --body b"}


def block_text(tool, said, wording="latest message or dialog answer"):
    return (
        f"PreToolUse hook error: consent gate: blocked `{tool}`. It acts under the user's name outside this "
        f'machine, and the user\'s {wording} ("{said}") does not name it with an explicit verb, nor answer yes '
        "to a question of yours that named it.\nShow the user the exact draft..."
    )


class Transcript:
    def __init__(self):
        self.lines, self.n = [], 0

    def typed(self, text):
        self.lines.append(
            {"type": "user", "message": {"role": "user", "content": text}, "timestamp": "2026-12-15T10:00:00Z"}
        )
        return self

    def call(self, tool, inp, result, error=False):
        self.n += 1
        tid = f"t{self.n}"
        self.lines.append(
            {
                "type": "assistant",
                "timestamp": "2026-12-15T10:00:01Z",
                "message": {
                    "role": "assistant",
                    "content": [{"type": "tool_use", "id": tid, "name": tool, "input": inp}],
                },
            }
        )
        self.lines.append(
            {
                "type": "user",
                "timestamp": "2026-12-15T10:00:02Z",
                "message": {
                    "role": "user",
                    "content": [{"type": "tool_result", "tool_use_id": tid, "content": result, "is_error": error}],
                },
            }
        )
        return self

    def blocked(self, tool, inp, said, **kw):
        return self.call(tool, inp, block_text(tool, said, **kw), error=True)


class Misses(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.tmp.name, "projects")

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, t):
        d = os.path.join(self.root, "-w-repo")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, name + ".jsonl"), "w") as fh:
            fh.write("\n".join(json.dumps(x) for x in t.lines) + "\n")

    def run_main(self, *argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(gate_misses.main(["--projects-root", self.root, "--days", "0", *argv]), 0)
        return json.loads(buf.getvalue())

    def test_approved_block_proposes_the_missed_verb(self):
        t = Transcript().typed("file the ticket")
        t.blocked(SAVE, {"title": "x"}, "file the ticket").typed("yes, save it").call(SAVE, {"title": "x"}, "ok")
        self.write("aaaa1111", t)
        out = self.run_main()
        self.assertEqual((out["blocks"], out["approved_later"]), (1, 1))
        self.assertEqual([(p["action"], p["word"], p["count"]) for p in out["proposals"]], [("mcp save", "file", 1)])
        self.assertEqual(out["proposals"][0]["examples"][0]["said"], "file the ticket")

    def test_older_wording_is_read(self):
        t = Transcript().typed("attach it").blocked(SAVE, {}, "attach it", wording="latest message").typed("yes save")
        self.write("bbbb2222", t.call(SAVE, {}, "ok"))
        self.assertEqual([p["word"] for p in self.run_main()["proposals"]], ["attach"])

    def test_never_approved_or_late_success_proposes_nothing(self):
        t = Transcript().typed("open it").blocked("Bash", PR, "open it")
        self.write("cccc3333", t)
        t2 = Transcript().typed("open it").blocked("Bash", PR, "open it")
        for i in range(4):
            t2.typed(f"something else {i}")
        self.write("dddd4444", t2.call("Bash", PR, "https://github.com/o/r/pull/1"))
        out = self.run_main()
        self.assertEqual((out["blocks"], out["approved_later"], out["proposals"]), (2, 0, []))
        self.assertEqual(out["blocks_by_action"], {"gh pr create": 2})

    def test_a_different_tool_succeeding_does_not_count(self):
        t = Transcript().typed("file it").blocked(SAVE, {}, "file it").typed("yes")
        self.write("eeee5555", t.call("mcp__tracker__save_comment", {}, "ok"))
        self.assertEqual(self.run_main()["approved_later"], 0)

    def test_verbs_already_listed_nouns_and_bulk_blocks_are_left_out(self):
        t = Transcript().typed("update the ticket status").blocked(SAVE, {}, "update the ticket status").typed("y")
        t.call(SAVE, {}, "ok")
        bulk = "consent gate: blocked `x`. It changes a ticket's status, and the user's message (\"x\") asks for a bulk status change"
        t.call(SAVE, {}, bulk, error=True)
        self.write("ffff6666", t)
        out = self.run_main()
        self.assertEqual((out["blocks"], out["proposals"]), (1, []))
        nouns = self.run_main("--all-words")["proposals"]
        self.assertEqual(sorted(p["word"] for p in nouns), ["status", "ticket"])

    def test_min_count_hides_rare_words(self):
        t = Transcript().typed("file it").blocked(SAVE, {}, "file it").typed("y").call(SAVE, {}, "ok")
        self.write("abab7777", t)
        self.assertEqual(self.run_main("--min-count", "2")["proposals"], [])


if __name__ == "__main__":
    unittest.main()
