"""Unit tests for skill_scorecard.py. Run: python3 -m unittest discover -s <this dir> -v"""

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import skill_scorecard as sc  # noqa: E402

T0 = datetime.now(timezone.utc) - timedelta(days=1)


def ts(minute):
    return (T0 + timedelta(minutes=minute)).isoformat().replace("+00:00", "Z")


def human(m, text) -> dict:
    return dict(type="user", timestamp=ts(m), origin=dict(kind="human"), message=dict(role="user", content=text))


def slash(m, name, args=""):
    text = f"<command-name>{name}</command-name><command-args>{args}</command-args>"
    return human(m, text)


def say(m, text="", skill=None, tool_id="t1"):
    content = [dict(type="text", text=text)] if text else []
    if skill:
        content.append(dict(type="tool_use", id=tool_id, name="Skill", input=dict(skill=skill)))
    return dict(type="assistant", timestamp=ts(m), message=dict(content=content))


def result(m, tool_id, body, is_error=False):
    c = dict(type="tool_result", tool_use_id=tool_id, content=body, is_error=is_error)
    return dict(type="user", timestamp=ts(m), message=dict(content=[c]))


def interrupt(m):
    return dict(
        type="user", timestamp=ts(m), message=dict(content=[dict(type="text", text="[Request interrupted by user]")])
    )


def write_skill(folder, name, description):
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "SKILL.md"), "w") as fh:
        fh.write(f"---\nname: {name}\ndescription: >-\n  {description}\n---\n\n# {name}\n")


class Fixture(unittest.TestCase):
    """A temp home with one plugin (two skills, one unused), one user skill and a projects folder."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.tmp.name
        plugin = os.path.join(root, "cache", "mine", "1.0.0")
        os.makedirs(os.path.join(plugin, ".claude-plugin"))
        with open(os.path.join(plugin, ".claude-plugin", "plugin.json"), "w") as fh:
            json.dump({"name": "mine", "skills": ["./skills/eng/open-pr", "./skills/eng/post-merge"]}, fh)
        write_skill(
            os.path.join(plugin, "skills", "eng", "open-pr"), "open-pr", 'Open a PR. Use for "open a PR for this".'
        )
        write_skill(
            os.path.join(plugin, "skills", "eng", "post-merge"),
            "post-merge",
            'Clean up after merge. Use when "the PR is merged" or "x".',
        )
        # Not listed in the manifest: not shipped, so not in the catalog.
        write_skill(os.path.join(plugin, "skills", "draft", "wip"), "wip", "Draft.")
        self.plugins_file = os.path.join(root, "installed_plugins.json")
        with open(self.plugins_file, "w") as fh:
            json.dump({"plugins": {"mine@market": [{"scope": "user", "installPath": plugin}]}}, fh)
        self.skills_dir = os.path.join(root, "skills")
        write_skill(os.path.join(self.skills_dir, "notes"), "notes", 'Take notes. Use for "take a note".')
        self.projects = os.path.join(root, "projects")
        os.makedirs(os.path.join(self.projects, "-repo"))
        skills, self.warnings = sc.load_catalog(self.plugins_file, [self.skills_dir])
        self.catalog = sc.Catalog(skills)

    def tearDown(self):
        self.tmp.cleanup()

    def transcript(self, records, sid="s1"):
        path = os.path.join(self.projects, "-repo", f"{sid}.jsonl")
        with open(path, "w") as fh:
            for r in records:
                fh.write(json.dumps(r) + "\n")
        return path

    def scan(self, records) -> dict:
        s = sc.scan(self.transcript(records), T0 - timedelta(days=1), self.catalog)
        assert s is not None
        return s


class Catalog(Fixture):
    def test_plugin_skills_come_from_the_manifest_and_are_qualified(self):
        names = sorted(s["name"] for s in self.catalog.skills)
        self.assertEqual(names, ["mine:open-pr", "mine:post-merge", "notes"])
        self.assertEqual(self.warnings, [])

    def test_only_quoted_phrases_with_two_words_count(self):
        post = self.catalog.by_name["mine:post-merge"]
        self.assertEqual([p for p, _ in post["phrases"]], ["the PR is merged"])

    def test_a_missing_plugin_list_warns_and_keeps_user_skills(self):
        skills, warnings = sc.load_catalog(os.path.join(self.tmp.name, "nope.json"), [self.skills_dir])
        self.assertEqual([s["name"] for s in skills], ["notes"])
        self.assertIn("no plugin list", warnings[0])

    def test_resolve(self):
        c = self.catalog
        self.assertEqual(c.resolve("mine:open-pr"), "mine:open-pr")
        self.assertEqual(c.resolve("open-pr"), "mine:open-pr")
        self.assertEqual(c.resolve("/mine:open-pr", strict=True), "mine:open-pr")
        self.assertIsNone(c.resolve("/clear", strict=True))
        self.assertEqual(c.resolve("project-skill"), "project-skill")

    def test_matches_needs_every_word_of_a_phrase(self):
        self.assertEqual(self.catalog.matches("ok, open the PR for this one"), {"mine:open-pr": "open a PR for this"})
        self.assertEqual(self.catalog.matches("open it"), {})


class Scan(Fixture):
    def test_how_a_use_started(self):
        s = self.scan(
            [
                human(0, "ship it"),
                say(1, skill="mine:open-pr", tool_id="a"),
                say(2, skill="notes", tool_id="b"),
                human(3, "use the post-merge skill"),
                say(4, skill="mine:post-merge", tool_id="c"),
                slash(5, "/mine:open-pr"),
                slash(6, "/clear"),
            ]
        )
        self.assertEqual(
            [(u["skill"], u["via"]) for u in s["uses"]][:3],
            [
                ("mine:open-pr", "auto"),
                ("notes", "chained"),
                ("mine:post-merge", "named"),
            ],
        )
        self.assertEqual(s["uses"][3]["via"], "slash")
        self.assertEqual(len(s["uses"]), 4)
        self.assertEqual(s["unknown_cmds"], {"/clear": 1})

    def test_friction_inside_the_window_only(self):
        s = self.scan(
            [
                human(0, "open a PR for this"),
                say(1, "result: from before the skill loaded", skill="mine:open-pr", tool_id="a"),
                result(2, "a", "loaded"),
                say(2, "done\nresult: PR opened"),
                interrupt(3),
                result(4, "x", "The user doesn't want to proceed with this tool use."),
                result(5, "y", "Permission for this action was denied. Reason: policy"),
                human(6, "no, that's wrong"),
                human(7, "fine"),
                human(8, "why did you do that"),  # third reply: window closed
                interrupt(9),
            ]
        )
        u = s["uses"][0]
        self.assertEqual(u["interrupts"], 1)
        self.assertEqual(u["denials_user"], 1)
        self.assertEqual(u["denials_classifier"], 1)
        self.assertEqual(u["corrections"], ["no, that's wrong"])
        self.assertEqual(u["reaction"], "no, that's wrong")
        self.assertEqual(u["markers"], {"result": 1})
        self.assertTrue(sc.rough(u))

    def test_a_clean_use_and_a_failed_load(self):
        s = self.scan([human(0, "open a PR"), say(1, skill="mine:open-pr", tool_id="a"), result(2, "a", "x", True)])
        self.assertFalse(sc.rough(s["uses"][0]))
        self.assertTrue(s["uses"][0]["load_error"])

    def test_old_uses_are_outside_the_window(self):
        path = self.transcript([human(0, "open a PR"), say(1, skill="mine:open-pr")])
        self.assertIsNone(sc.scan(path, T0 + timedelta(days=1), self.catalog))


class Triggers(Fixture):
    def trig(self, records):
        return sc.triggers([self.scan(records)], self.catalog)

    def test_missed_hit_in_context_and_competed(self):
        t = self.trig(
            [
                human(0, "the PR is merged"),  # missed: nothing loaded
                human(1, "open a PR for this"),
                say(2, skill="mine:open-pr", tool_id="a"),  # hit
                human(3, "open a PR for this too"),  # already loaded: in context
                human(4, "the PR is merged, take a note"),
                say(5, skill="notes", tool_id="b"),  # post-merge competed with notes
            ]
        )
        self.assertEqual((t["mine:post-merge"]["missed"], t["mine:post-merge"]["competed"]), (1, 1))
        self.assertEqual(t["mine:post-merge"]["competed_with"], [("notes", 1)])
        self.assertEqual(t["mine:post-merge"]["examples"][0]["phrase"], "the PR is merged")
        self.assertEqual((t["mine:open-pr"]["hit_used"], t["mine:open-pr"]["in_context"]), (1, 1))
        self.assertEqual(t["mine:open-pr"]["recall_pct"], 100.0)

    def test_talk_about_skills_and_long_messages_are_left_out(self):
        long = "the PR is merged " + "word " * 100
        t = self.trig([human(0, "my post-merge skill should run when the PR is merged"), human(1, long)])
        self.assertNotIn("mine:post-merge", t)


class Outcomes(Fixture):
    def agg(self, records):
        return sc.aggregate([self.scan(records)], self.catalog, set(), 3)

    def test_clean_counts_each_use_on_its_own(self):
        recs = [human(0, "go")]
        for i in range(8):
            recs += [say(2 * i + 1, skill="mine:open-pr", tool_id=f"u{i}"), human(2 * i + 2, "ok")]
        recs += [say(40, skill="mine:open-pr", tool_id="f"), say(41, "failed: could not push")]
        out = self.agg(recs)["skills"][0]["outcomes"]
        self.assertEqual(out, {"rough": 0, "failed": 1, "clean": 8})

    def test_fix_steps_counts_failed_uses_not_failed_lines(self):
        recs = [human(0, "go")]
        for i in range(8):
            recs += [say(2 * i + 1, skill="mine:open-pr", tool_id=f"u{i}"), human(2 * i + 2, "ok")]
        recs += [say(40, skill="mine:open-pr", tool_id="f"), say(41, "failed: a\nfailed: b\nfailed: c")]
        rec = self.agg(recs)["skills"][0]
        self.assertEqual(rec["markers"]["failed"], 3)
        self.assertNotEqual(rec["verdict"], "fix steps")

    def test_a_denial_is_not_also_an_interrupt(self):
        s = self.scan(
            [
                human(0, "go"),
                say(1, skill="mine:open-pr", tool_id="a"),
                result(2, "x", "The user doesn't want to proceed with this tool use."),
                dict(
                    type="user",
                    timestamp=ts(3),
                    message=dict(content=[dict(type="text", text="[Request interrupted by user for tool use]")]),
                ),
            ]
        )
        self.assertEqual((s["uses"][0]["denials_user"], s["uses"][0]["interrupts"]), (1, 0))


class Contractions(unittest.TestCase):
    def test_a_contraction_adds_no_one_letter_word(self):
        found = dict(sc.phrases('Use for "it\'s merged" or "what\'s left open".'))
        self.assertNotIn("it's merged", found)  # one real word left: too weak to match on
        self.assertEqual(found["what's left open"], frozenset({"left", "open"}))

    def test_a_contraction_in_a_message_does_not_complete_a_phrase(self):
        cat = sc.Catalog([dict(name="w", short="w", plugin=None, description="", phrases=sc.phrases('"what\'s left"'))])
        self.assertEqual(cat.matches("let's see what is left"), {})


class Coverage(Fixture):
    def test_a_plugin_without_a_skills_list_uses_its_skills_folder(self):
        plugin = os.path.join(self.tmp.name, "cache", "other", "2.0")
        write_skill(os.path.join(plugin, "skills", "lint"), "lint", 'Lint. Use for "lint my code".')
        with open(self.plugins_file, "w") as fh:
            json.dump({"plugins": {"other@market": [{"installPath": plugin}]}}, fh)
        skills, _ = sc.load_catalog(self.plugins_file, [])
        self.assertEqual([s["name"] for s in skills], ["other:lint"])

    def test_a_broken_plugin_list_warns(self):
        with open(self.plugins_file, "w") as fh:
            fh.write("{not json")
        skills, warnings = sc.load_catalog(self.plugins_file, [self.skills_dir])
        self.assertEqual([s["name"] for s in skills], ["notes"])
        self.assertIn("could not read", warnings[0])

    def test_a_queued_message_counts_as_your_message(self):
        queued = dict(
            type="attachment",
            timestamp=ts(2),
            attachment=dict(type="queued_command", origin=dict(kind="human"), prompt="no, wrong branch"),
        )
        s = self.scan([human(0, "go"), say(1, skill="mine:open-pr", tool_id="a"), queued])
        self.assertEqual(s["uses"][0]["corrections"], ["no, wrong branch"])

    def test_repeats_and_unused_order(self):
        recs = [human(0, "the PR is merged"), human(1, "the PR is merged again")]
        recs += [human(2, "go"), say(3, skill="mine:open-pr", tool_id="a"), say(4, skill="mine:open-pr", tool_id="b")]
        d = sc.aggregate([self.scan(recs)], self.catalog, set(), 3)
        self.assertEqual(d["skills"][0]["repeats"], 1)
        self.assertEqual(
            [(r["skill"], r["verdict"]) for r in d["unused"]],
            [
                ("mine:post-merge", "fix description"),
                ("notes", "unused"),
            ],
        )


class Verdict(unittest.TestCase):
    def rec(self, uses, rough=0, started=None, missed=0, hit=0, failed=0):
        recall = round(100 * hit / (hit + missed), 1) if hit + missed else None
        return dict(
            uses=uses,
            friction_pct=round(100 * rough / uses, 1) if uses else None,
            outcomes=dict(rough=rough, failed=failed),
            markers={},
            started=started or {"auto": uses},
            triggers=dict(missed=missed, hit_used=hit, recall_pct=recall),
        )

    def test_rules(self):
        self.assertEqual(sc.verdict(self.rec(0))[0], "unused")
        self.assertEqual(sc.verdict(self.rec(0, missed=3))[0], "fix description")
        self.assertEqual(sc.verdict(self.rec(2))[0], "too few uses")
        self.assertEqual(sc.verdict(self.rec(5, rough=2))[0], "fix steps")
        self.assertEqual(sc.verdict(self.rec(8, failed=2))[0], "fix steps")
        self.assertEqual(sc.verdict(self.rec(5, started={"slash": 5}))[0], "check trigger")
        self.assertEqual(sc.verdict(self.rec(10, missed=2, hit=8))[0], "keep")
        self.assertEqual(sc.verdict(self.rec(10, missed=6, hit=4))[0], "fix description")

    def test_an_engine_skill_is_not_judged_on_triggers(self):
        v, why = sc.verdict(self.rec(10, started={"chained": 9, "auto": 1}, missed=5))
        self.assertEqual(v, "keep")
        self.assertIn("another skill", why)


class Main(Fixture):
    def run_main(self, *extra):
        out = os.path.join(self.tmp.name, "out", "skills.json")
        buf = io.StringIO()
        with redirect_stdout(buf):
            sc.main(
                [
                    "--projects-root",
                    self.projects,
                    "--plugins-file",
                    self.plugins_file,
                    "--skills-dir",
                    self.skills_dir,
                    "--out",
                    out,
                    *extra,
                ]
            )
        with open(out) as fh:
            return json.load(fh), buf.getvalue()

    def test_scorecard_lists_used_and_unused_skills(self):
        self.transcript([human(0, "open a PR for this"), say(1, skill="mine:open-pr", tool_id="a")])
        d, printed = self.run_main()
        self.assertEqual([r["skill"] for r in d["skills"]], ["mine:open-pr"])
        self.assertEqual(d["skills"][0]["verdict"], "too few uses")
        self.assertEqual(sorted(r["skill"] for r in d["unused"]), ["mine:post-merge", "notes"])
        self.assertEqual(d["plugins"], [{"plugin": "mine", "skills": 2, "used": 1, "uses": 1}])
        self.assertEqual(d["status"]["uses"], 1)
        self.assertIn("1 skill uses", printed)

    def test_no_use_in_typed_sessions_warns(self):
        self.transcript([human(0, "hello there")])
        d, printed = self.run_main()
        self.assertIn("transcript format may have changed", d["status"]["warnings"][0])
        self.assertIn("warning: no skill use found", printed)

    def test_since_sets_the_window(self):
        self.transcript([human(0, "open a PR for this"), say(1, skill="mine:open-pr", tool_id="a")])
        later = (T0 + timedelta(days=1)).strftime("%Y-%m-%d")
        d, _ = self.run_main("--since", later)
        self.assertEqual(d["status"]["uses"], 0)
        with self.assertRaises(SystemExit):
            self.run_main("--since", "not-a-date")

    def test_an_empty_catalog_warns(self):
        self.transcript([human(0, "go"), say(1, skill="mine:open-pr", tool_id="a")])
        out = os.path.join(self.tmp.name, "out", "e.json")
        buf = io.StringIO()
        with redirect_stdout(buf):
            sc.main(
                [
                    "--projects-root",
                    self.projects,
                    "--plugins-file",
                    os.path.join(self.tmp.name, "x.json"),
                    "--skills-dir",
                    os.path.join(self.tmp.name, "none"),
                    "--out",
                    out,
                ]
            )
        self.assertIn("the skill catalog is empty", buf.getvalue())

    def test_skip_session_and_plugin_filter(self):
        self.transcript([human(0, "x"), say(1, skill="notes")], sid="retro")
        self.transcript([human(0, "y"), say(1, skill="mine:open-pr")], sid="work")
        d, _ = self.run_main("--skip-session", "retro")
        self.assertEqual([r["skill"] for r in d["skills"]], ["mine:open-pr"])
        d, _ = self.run_main("--plugin", "mine")
        self.assertEqual([r["skill"] for r in d["skills"]], ["mine:open-pr"])
        self.assertNotIn("notes", [r["skill"] for r in d["unused"]])


if __name__ == "__main__":
    unittest.main()
