#!/usr/bin/env python3
"""Tests for pr_quiz.py. Run: python3 -m unittest discover -s <this dir> -v

Each CLI test runs the script in a subprocess with HOME, the repo and the log
dir in temp dirs, and a fake `gh` first on PATH that prints canned PR JSON.
"""

import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "pr_quiz.py")
EXAMPLE = os.path.join(os.path.dirname(HERE), "assets", "pr-quiz.example.json")
sys.path.insert(0, HERE)
import pr_quiz  # noqa: E402

SHA1 = "a" * 40
SHA2 = "b" * 40
REPO = "octo/demo"

FAKE_GH = """#!/bin/sh
printf '%s\\n' "$*" >> "$FAKE_GH_CALLS"
if [ -n "$FAKE_GH_FAIL" ]; then echo "$FAKE_GH_FAIL" >&2; exit 1; fi
case "$*" in
  "api user")
    if [ -n "$FAKE_GH_NO_USER" ]; then echo "HTTP 401" >&2; exit 1; fi
    printf '{"login": "%s"}\\n' "${FAKE_GH_VIEWER:-me}"; exit 0 ;;
  *"--json author") printf '{"author": {"login": "%s"}}\\n' "${FAKE_GH_AUTHOR:-me}"; exit 0 ;;
esac
cat "$FAKE_GH_JSON"
"""


def facts(additions=10, deletions=5, files=("src/app.py",), labels=(), base="main", sha=SHA1, changed=None):
    """PR facts in the shape pr_quiz.pr_facts returns."""
    return {
        "additions": additions,
        "deletions": deletions,
        "changed_lines": additions + deletions,
        "changed_files": len(files) if changed is None else changed,
        "files": list(files),
        "labels": list(labels),
        "base": base,
        "head_sha": sha,
    }


class Rules(unittest.TestCase):
    def mode(self, rules, pr, base="soft"):
        return pr_quiz.resolve_mode({"mode": base, "rules": rules}, pr)

    def test_no_rules_keeps_base_mode(self):
        self.assertEqual(self.mode([], facts()), ("soft", []))

    def test_every_match_applies_and_the_last_match_wins(self):
        rules = [
            {"when": {"min_changed_lines": 1}, "mode": "hard"},
            {"when": {"max_changed_lines": 100}, "mode": "off"},
            {"when": {"min_changed_lines": 1000}, "mode": "hard"},
        ]
        mode, matched = self.mode(rules, facts(additions=10, deletions=5))
        self.assertEqual(mode, "off")
        self.assertEqual([m["index"] for m in matched], [0, 1])

    def test_when_keys_are_anded(self):
        rule = [{"when": {"min_changed_lines": 100, "labels": ["risk:high"]}, "mode": "hard"}]
        self.assertEqual(self.mode(rule, facts(additions=200))[0], "soft")
        self.assertEqual(self.mode(rule, facts(additions=5, labels=["risk:high"]))[0], "soft")
        self.assertEqual(self.mode(rule, facts(additions=200, labels=["risk:high"]))[0], "hard")

    def test_empty_when_matches_every_pr(self):
        self.assertEqual(self.mode([{"when": {}, "mode": "hard"}], facts())[0], "hard")

    def test_size_bounds_are_inclusive_and_use_additions_plus_deletions(self):
        self.assertEqual(
            self.mode([{"when": {"max_changed_lines": 20}, "mode": "off"}], facts(additions=15, deletions=5))[0], "off"
        )
        self.assertEqual(
            self.mode([{"when": {"max_changed_lines": 20}, "mode": "off"}], facts(additions=15, deletions=6))[0], "soft"
        )
        self.assertEqual(
            self.mode([{"when": {"min_changed_lines": 400}, "mode": "hard"}], facts(additions=300, deletions=100))[0],
            "hard",
        )

    def test_min_files_uses_the_changed_files_count(self):
        rule = [{"when": {"min_files": 150}, "mode": "hard"}]
        self.assertEqual(self.mode(rule, facts(changed=149))[0], "soft")
        self.assertEqual(self.mode(rule, facts(changed=150))[0], "hard")

    def test_paths_any_changed_file_matches_any_glob(self):
        rule = [{"when": {"paths": ["**/migrations/**", "**/auth/**"]}, "mode": "hard"}]
        self.assertEqual(self.mode(rule, facts(files=["README.md", "db/migrations/001.sql"]))[0], "hard")
        self.assertEqual(self.mode(rule, facts(files=["src/api/auth/login.py"]))[0], "hard")
        self.assertEqual(self.mode(rule, facts(files=["migrations/002.sql"]))[0], "hard")  # **/ matches root
        self.assertEqual(self.mode(rule, facts(files=["src/authors.py", "docs/migration.md"]))[0], "soft")

    def test_path_glob_is_case_sensitive_and_star_crosses_slashes(self):
        self.assertTrue(pr_quiz.path_matches("a/b/c.py", "*.py"))
        self.assertFalse(pr_quiz.path_matches("src/Auth/x.py", "**/auth/**"))

    def test_labels_match_any_label_case_insensitively(self):
        rule = [{"when": {"labels": ["risk:high", "security"]}, "mode": "hard"}]
        self.assertEqual(self.mode(rule, facts(labels=["docs", "Risk:High"]))[0], "hard")
        self.assertEqual(self.mode(rule, facts(labels=["docs"]))[0], "soft")
        self.assertEqual(self.mode(rule, facts(labels=[]))[0], "soft")

    def test_base_takes_a_name_or_a_list(self):
        self.assertEqual(self.mode([{"when": {"base": "release"}, "mode": "hard"}], facts(base="release"))[0], "hard")
        self.assertEqual(
            self.mode([{"when": {"base": ["main", "prod"]}, "mode": "hard"}], facts(base="prod"))[0], "hard"
        )
        self.assertEqual(self.mode([{"when": {"base": "release"}, "mode": "hard"}], facts())[0], "soft")

    def test_unknown_when_key_is_an_error_not_a_silent_match(self):
        with self.assertRaises(pr_quiz.Fail):
            self.mode([{"when": {"max_lines": 20}, "mode": "off"}], facts())

    def test_shipped_example_is_valid_and_resolves(self):
        with open(EXAMPLE) as fh:
            cfg = json.load(fh)
        pr_quiz.validate_layer(cfg, EXAMPLE)
        self.assertIs(cfg["allow_skip_in_hard"], False)
        self.assertEqual(pr_quiz.resolve_mode(cfg, facts(additions=3))[0], "off")
        self.assertEqual(pr_quiz.resolve_mode(cfg, facts(additions=50))[0], "soft")
        self.assertEqual(pr_quiz.resolve_mode(cfg, facts(additions=50, files=["app/auth/x.py"]))[0], "hard")
        # 3 lines but labelled risk:high: the later label rule overrides the size rule.
        self.assertEqual(pr_quiz.resolve_mode(cfg, facts(additions=3, labels=["risk:high"]))[0], "hard")


class Reasons(unittest.TestCase):
    def test_rejects_missing_short_and_generic_reasons(self):
        for r in (
            None,
            "",
            "   ",
            "skip",
            "no time",
            "n/a",
            "later",
            "ok",
            "ok later!!",
            "no time now",
            "skip the quiz please",
            "short one",
        ):
            self.assertIsNotNone(pr_quiz.reason_problem(r), r)

    def test_accepts_a_reason_in_own_words(self):
        for r in ("I wrote this revert myself an hour ago", "docs-only typo fix in README"):
            self.assertIsNone(pr_quiz.reason_problem(r), r)


class Cli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = os.path.realpath(self.tmp.name)
        self.home = os.path.join(t, "home")
        self.repo = os.path.join(t, "repo")
        self.sub = os.path.join(self.repo, "pkg", "deep")
        self.bin = os.path.join(t, "bin")
        for d in (self.home, self.sub, self.bin, os.path.join(self.repo, ".git")):
            os.makedirs(d)
        gh = os.path.join(self.bin, "gh")
        with open(gh, "w") as fh:
            fh.write(FAKE_GH)
        os.chmod(gh, os.stat(gh).st_mode | stat.S_IEXEC)
        self.gh_json = os.path.join(t, "gh.json")
        self.calls = os.path.join(t, "gh-calls.txt")
        self.set_pr()

    def tearDown(self):
        self.tmp.cleanup()

    def set_pr(self, additions=10, deletions=5, files=("src/app.py",), labels=(), base="main", sha=SHA1):
        with open(self.gh_json, "w") as fh:
            json.dump(
                {
                    "additions": additions,
                    "deletions": deletions,
                    "changedFiles": len(files),
                    "files": [{"path": f, "additions": 1, "deletions": 0} for f in files],
                    "labels": [{"name": n} for n in labels],
                    "baseRefName": base,
                    "headRefOid": sha,
                },
                fh,
            )

    def env(self, **extra):
        e = {
            "HOME": self.home,
            "PATH": self.bin + os.pathsep + "/usr/bin:/bin",
            "FAKE_GH_JSON": self.gh_json,
            "FAKE_GH_CALLS": self.calls,
        }
        e.update({k: v for k, v in extra.items() if v is not None})
        return e

    def run_cli(self, *args, cwd=None, **env):
        p = subprocess.run(
            [sys.executable, SCRIPT, *args], capture_output=True, text=True, cwd=cwd or self.sub, env=self.env(**env)
        )
        return p.returncode, json.loads(p.stdout)

    def write(self, path, obj):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            json.dump(obj, fh) if not isinstance(obj, str) else fh.write(obj)

    @property
    def user_cfg(self):
        return os.path.join(self.home, ".claude", "pr-quiz.json")

    @property
    def project_cfg(self):
        return os.path.join(self.repo, ".claude", "pr-quiz.json")

    @property
    def log_file(self):
        return os.path.join(self.home, ".claude", "retros", "quiz.jsonl")

    def mode(self, **env):
        return self.run_cli("mode", "--repo", REPO, "--pr", "7", **env)

    def log(self, *extra, sha=SHA1, mode="soft", result="pass", **env):
        return self.run_cli(
            "log", "--repo", REPO, "--pr", "7", "--head-sha", sha, "--mode", mode, "--result", result, *extra, **env
        )

    def status(self, **env):
        return self.run_cli("status", "--repo", REPO, "--pr", "7", **env)

    def write_log(self, *rows):
        """Replace the log with (result, sha, hours ago) rows, in the given file order."""
        now = datetime.now(timezone.utc)
        lines = []
        for result, sha, ago in rows:
            ts = (now - timedelta(hours=ago)).strftime("%Y-%m-%dT%H:%M:%SZ")
            lines.append(
                json.dumps(
                    {
                        "ts": ts,
                        "repo": REPO,
                        "pr": 7,
                        "head_sha": sha,
                        "mode": "hard",
                        "kind": "author",
                        "result": result,
                        "rounds": 1,
                        "missed": ["behaviour"] if result == "fail" else [],
                        "reason": None,
                        "allow_skip_in_hard": True,
                    }
                )
            )
        self.write(self.log_file, "\n".join(lines) + "\n")

    def log_lines(self):
        with open(self.log_file) as fh:
            return [json.loads(x) for x in fh]

    # --- config merge -------------------------------------------------------

    def test_defaults_without_any_config(self):
        code, res = self.mode()
        self.assertEqual(code, 0)
        self.assertEqual((res["mode"], res["matched_rules"], res["rounds"]), ("soft", [], 1))
        self.assertEqual(res["pr"]["head_sha"], SHA1)
        with open(self.calls) as fh:
            self.assertIn(
                "pr view 7 --repo octo/demo --json "
                "additions,deletions,changedFiles,files,labels,baseRefName,headRefOid",
                fh.read(),
            )

    def test_merge_order_user_then_project_then_env(self):
        self.write(self.user_cfg, {"mode": "hard", "pass_valid_hours": 5, "rounds": {"hard": 4}})
        self.assertEqual(self.mode()[1]["mode"], "hard")
        self.write(self.project_cfg, {"mode": "off"})
        code, res = self.run_cli("config")
        self.assertEqual(code, 0)
        eff = res["effective"]
        self.assertEqual(eff["mode"], "off")  # project beats user
        self.assertEqual(eff["pass_valid_hours"], 5)  # user key survives
        self.assertEqual(eff["rounds"], {"soft": 1, "hard": 4})  # merged one level deep
        self.assertEqual(self.mode(PR_QUIZ_MODE="hard")[1]["mode"], "hard")  # env beats project

    def test_rules_append_user_then_project_and_the_last_match_wins(self):
        self.write(
            self.user_cfg,
            {
                "rules": [
                    {"when": {"min_changed_lines": 1}, "mode": "hard"},
                    {"when": {"labels": ["docs"]}, "mode": "off"},
                ]
            },
        )
        self.write(self.project_cfg, {"rules": [{"when": {"paths": ["**/auth/**"]}, "mode": "soft"}]})
        code, res = self.run_cli("config")
        self.assertEqual([r["mode"] for r in res["effective"]["rules"]], ["hard", "off", "soft"])
        self.assertEqual(self.mode()[1]["mode"], "hard")  # only the user rule matches
        self.set_pr(files=["src/auth/x.py"])
        code, res = self.mode()  # user and project rules match: the project rule is last
        self.assertEqual((res["mode"], [m["index"] for m in res["matched_rules"]]), ("soft", [0, 2]))
        self.set_pr(labels=["docs"])
        self.assertEqual(self.mode()[1]["mode"], "off")  # a user rule still applies with project rules present

    def test_env_overrides_base_mode_only_and_rules_still_apply(self):
        self.write(self.project_cfg, {"rules": [{"when": {"max_changed_lines": 20}, "mode": "off"}]})
        code, res = self.mode(PR_QUIZ_MODE="hard")
        self.assertEqual((res["base_mode"], res["mode"]), ("hard", "off"))
        self.set_pr(additions=500)
        self.assertEqual(self.mode(PR_QUIZ_MODE="hard")[1]["mode"], "hard")

    def test_invalid_env_is_ignored_with_a_warning(self):
        code, res = self.mode(PR_QUIZ_MODE="strict")
        self.assertEqual((code, res["mode"]), (0, "soft"))
        self.assertIn("PR_QUIZ_MODE", res["warnings"][0])

    def test_broken_config_is_a_json_error(self):
        self.write(self.project_cfg, "{not json")
        code, res = self.mode()
        self.assertEqual((code, res["error"]), (1, "bad_config"))
        self.write(self.project_cfg, {"mode": "loud"})
        self.assertEqual(self.mode()[1]["error"], "bad_config")

    def test_rules_paths_labels_size_through_the_cli(self):
        with open(EXAMPLE) as fh:
            self.write(self.project_cfg, json.load(fh))
        self.set_pr(additions=3, files=["README.md"])
        self.assertEqual(self.mode()[1]["mode"], "off")
        self.set_pr(additions=30, files=["db/migrations/0001.sql"])
        code, res = self.mode()
        self.assertEqual((res["mode"], [m["index"] for m in res["matched_rules"]], res["rounds"]), ("hard", [2], 3))
        self.set_pr(additions=3, labels=["risk:high"])
        self.assertEqual(self.mode()[1]["mode"], "hard")

    # --- gh errors ----------------------------------------------------------

    def test_gh_failure_is_a_json_error(self):
        code, res = self.mode(FAKE_GH_FAIL="GraphQL: Could not resolve to a PullRequest with the number of 7.")
        self.assertEqual((code, res["error"]), (1, "gh_failed"))
        self.assertIn("Could not resolve", res["message"])

    def test_missing_gh_is_a_json_error(self):
        os.remove(os.path.join(self.bin, "gh"))
        code, res = self.run_cli("status", "--repo", REPO, "--pr", "7", PATH=self.bin)
        self.assertEqual((code, res["error"]), (1, "gh_missing"))

    def test_bad_arguments_are_a_json_error(self):
        code, res = self.run_cli("mode", "--repo", REPO)
        self.assertEqual((code, res["error"]), (1, "bad_args"))

    # --- log and status -----------------------------------------------------

    def test_log_appends_one_line_per_result(self):
        code, res = self.log(
            "--rounds",
            "2",
            "--missed",
            "decisions,verification",
            "--answer-seconds",
            "40.6",
            result="fail",
            FAKE_GH_AUTHOR="teammate",
        )
        self.assertEqual(code, 0)
        self.log()
        lines = self.log_lines()
        self.assertEqual(len(lines), 2)
        e = lines[0]
        self.assertEqual(
            (e["repo"], e["pr"], e["head_sha"], e["mode"], e["kind"], e["result"], e["rounds"]),
            (REPO, 7, SHA1, "soft", "review", "fail", 2),
        )
        self.assertEqual((e["missed"], e["answer_seconds"], e["reason"]), (["decisions", "verification"], 41, None))
        self.assertIs(e["allow_skip_in_hard"], False)
        self.assertRegex(e["ts"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")

    def test_log_dir_follows_session_retro_dir(self):
        alt = os.path.join(self.tmp.name, "retros")
        code, res = self.log(SESSION_RETRO_DIR=alt)
        self.assertEqual(res["path"], os.path.join(alt, "quiz.jsonl"))
        self.assertTrue(os.path.isfile(os.path.join(alt, "quiz.jsonl")))

    def test_log_rejects_bad_sha_and_unknown_category(self):
        self.assertEqual(self.log(sha="abc123")[1]["error"], "bad_args")
        self.assertEqual(self.log("--missed", "style", result="fail")[1]["error"], "bad_args")
        self.assertFalse(os.path.exists(self.log_file))

    def test_pass_satisfies_until_a_new_push(self):
        self.write(self.project_cfg, {"mode": "hard"})
        code, res = self.status()
        self.assertEqual((res["mode"], res["passed"], res["satisfied"], res["via"]), ("hard", False, False, None))
        self.log(mode="hard")
        code, res = self.status()
        self.assertEqual((res["passed"], res["satisfied"], res["via"], res["head_sha"]), (True, True, "pass", SHA1))
        self.assertEqual(res["pass"]["head_sha"], SHA1)
        self.set_pr(sha=SHA2)  # new push
        code, res = self.status()
        self.assertEqual((res["passed"], res["satisfied"], res["pass"]), (False, False, None))
        self.assertIn("older head SHA", res["note"])

    def test_pass_expires_after_pass_valid_hours(self):
        self.write(self.project_cfg, {"mode": "hard", "pass_valid_hours": 2})
        old = (datetime.now(timezone.utc) - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.write(
            self.log_file,
            json.dumps(
                {
                    "ts": old,
                    "repo": REPO,
                    "pr": 7,
                    "head_sha": SHA1,
                    "mode": "hard",
                    "kind": "author",
                    "result": "pass",
                    "rounds": 1,
                }
            )
            + "\n",
        )
        code, res = self.status()
        self.assertEqual((res["passed"], res["satisfied"]), (False, False))
        self.assertIn("older than 2", res["note"])
        recent = (datetime.now(timezone.utc) - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        with open(self.log_file, "a") as fh:
            fh.write("not json\n")
            fh.write(
                json.dumps(
                    {"ts": recent, "repo": "Octo/Demo", "pr": 7, "head_sha": SHA1, "mode": "hard", "result": "pass"}
                )
                + "\n"
            )
        self.assertEqual(self.status()[1]["passed"], True)

    def test_a_later_fail_cancels_an_earlier_pass(self):
        self.write(self.project_cfg, {"mode": "hard"})
        self.write_log(("pass", SHA1, 2), ("fail", SHA1, 1))
        code, res = self.status()
        self.assertEqual((res["passed"], res["satisfied"], res["via"]), (False, False, None))
        self.assertIn("newest result for this head SHA is a fail", res["note"])

    def test_a_later_pass_after_a_fail_satisfies_again(self):
        self.write(self.project_cfg, {"mode": "hard"})
        self.write_log(("fail", SHA1, 2), ("pass", SHA1, 1))
        code, res = self.status()
        self.assertEqual((res["passed"], res["satisfied"], res["via"]), (True, True, "pass"))

    def test_a_fail_on_another_sha_leaves_this_sha_alone(self):
        self.write(self.project_cfg, {"mode": "hard"})
        self.write_log(("pass", SHA1, 2), ("fail", SHA2, 1))
        self.assertEqual(self.status()[1]["satisfied"], True)
        self.set_pr(sha=SHA2)
        self.assertEqual(self.status()[1]["satisfied"], False)

    def test_a_later_fail_cancels_a_hard_skip(self):
        self.write(self.project_cfg, {"mode": "hard", "allow_skip_in_hard": True})
        self.write_log(("skip", SHA1, 2), ("fail", SHA1, 1))
        self.assertEqual(self.status()[1]["satisfied"], False)

    def test_expiry_applies_to_the_newest_result(self):
        self.write(self.project_cfg, {"mode": "hard", "pass_valid_hours": 2})
        self.write_log(("pass", SHA1, 1), ("pass", SHA1, 3))  # the file order is not the time order
        self.assertEqual(self.status()[1]["passed"], True)
        self.write_log(("fail", SHA1, 1.5), ("pass", SHA1, 3))
        self.assertEqual(self.status()[1]["passed"], False)

    def test_status_carries_the_flag_rules_and_pr_facts(self):
        self.write(
            self.project_cfg,
            {
                "mode": "soft",
                "allow_skip_in_hard": "never",
                "rules": [{"when": {"labels": ["risk:high"]}, "mode": "hard"}],
            },
        )
        self.set_pr(labels=["risk:high"])
        code, res = self.status()
        self.assertEqual((res["mode"], res["allow_skip_in_hard"]), ("hard", "never"))
        self.assertEqual(res["matched_rules"], [{"index": 0, "when": {"labels": ["risk:high"]}, "mode": "hard"}])
        self.assertEqual((res["pr"]["head_sha"], res["pr"]["labels"]), (SHA1, ["risk:high"]))
        self.assertIs(res["satisfied"], False)
        for key in ("passed", "pass", "head_sha", "via", "reason"):
            self.assertIn(key, res)

    def test_a_fail_or_another_pr_does_not_pass(self):
        self.log(result="fail", mode="hard")
        self.run_cli("log", "--repo", REPO, "--pr", "8", "--head-sha", SHA1, "--mode", "hard", "--result", "pass")
        self.run_cli(
            "log", "--repo", "octo/other", "--pr", "7", "--head-sha", SHA1, "--mode", "hard", "--result", "pass"
        )
        self.assertEqual(self.status()[1]["passed"], False)

    def test_soft_and_off_are_satisfied_without_a_pass(self):
        code, res = self.status()
        self.assertEqual((res["mode"], res["passed"], res["satisfied"], res["via"]), ("soft", False, True, None))
        self.assertEqual(self.status(PR_QUIZ_MODE="off")[1]["satisfied"], True)

    def test_soft_skip_without_a_reason_is_rejected_and_names_the_fallback(self):
        code, res = self.log(result="skip")
        self.assertEqual((code, res["error"]), (1, "reason_missing"))
        self.assertIn('"none given"', res["message"])
        self.assertFalse(os.path.exists(self.log_file))

    def test_soft_skip_logs_any_short_reason_or_none_given(self):
        for reason in ("docs only", "none given"):
            code, res = self.log("--reason", reason, result="skip")
            self.assertEqual((code, res["logged"]["reason"]), (0, reason))
        self.assertEqual([e["reason"] for e in self.log_lines()], ["docs only", "none given"])

    def test_none_given_never_opens_a_hard_gate(self):
        self.write(self.project_cfg, {"mode": "hard"})
        code, res = self.log("--reason", "none given", mode="hard", result="skip")
        self.assertEqual((code, res["error"]), (1, "reason_required"))

    # --- kind: author or review, from gh -----------------------------------

    def test_kind_is_author_when_the_pr_author_is_the_signed_in_user(self):
        code, res = self.log(FAKE_GH_AUTHOR="Me", FAKE_GH_VIEWER="me")
        self.assertEqual((res["logged"]["kind"], res["logged"]["kind_source"]), ("author", "gh"))
        with open(self.calls) as fh:
            calls = fh.read()
        self.assertIn("pr view 7 --repo octo/demo --json author", calls)
        self.assertIn("api user", calls)

    def test_kind_is_review_on_someone_elses_pr(self):
        code, res = self.log(FAKE_GH_AUTHOR="teammate", FAKE_GH_VIEWER="me")
        self.assertEqual((code, res["logged"]["kind"]), (0, "review"))
        self.assertNotIn("warnings", res)

    def test_detected_kind_wins_over_a_wrong_flag(self):
        # The bug: approving someone else's PR was logged as kind=author.
        code, res = self.log("--kind", "author", FAKE_GH_AUTHOR="teammate", FAKE_GH_VIEWER="me")
        self.assertEqual((code, res["logged"]["kind"], res["logged"]["kind_source"]), (0, "review", "gh"))
        self.assertIn("--kind author ignored", res["warnings"][0])
        code, res = self.log("--kind", "review", FAKE_GH_AUTHOR="me", FAKE_GH_VIEWER="me")
        self.assertEqual(res["logged"]["kind"], "author")

    def test_flag_is_used_only_when_gh_cannot_tell(self):
        code, res = self.log("--kind", "review", FAKE_GH_NO_USER="1")
        self.assertEqual((code, res["logged"]["kind"], res["logged"]["kind_source"]), (0, "review", "flag"))
        self.assertIn("gh api user", res["warnings"][0])
        code, res = self.log(FAKE_GH_NO_USER="1")
        self.assertEqual((code, res["error"]), (1, "kind_unknown"))

    # --- hard-mode skip, allow_skip_in_hard false (default) ------------------

    def test_hard_skip_without_a_valid_reason_is_rejected(self):
        for extra in ((), ("--reason", "no time"), ("--reason", "skip"), ("--reason", "brb soon")):
            code, res = self.log(*extra, mode="hard", result="skip")
            self.assertEqual((code, res["error"]), (1, "reason_required"), extra)
        self.assertFalse(os.path.exists(self.log_file))

    def test_hard_skip_with_a_reason_satisfies_the_gate(self):
        self.write(self.project_cfg, {"mode": "hard"})
        reason = "I paired on this diff with the author line by line"
        code, res = self.log("--reason", reason, mode="hard", result="skip")
        self.assertEqual(code, 0)
        self.assertEqual(self.log_lines()[0]["reason"], reason)
        code, res = self.status()
        self.assertEqual((res["passed"], res["satisfied"], res["via"], res["reason"]), (False, True, "skip", reason))
        self.set_pr(sha=SHA2)
        self.assertEqual(self.status()[1]["satisfied"], False)  # a skip is per head SHA too

    def test_hand_edited_skip_without_reason_is_not_trusted(self):
        self.write(self.project_cfg, {"mode": "hard"})
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.write(
            self.log_file,
            json.dumps(
                {
                    "ts": now,
                    "repo": REPO,
                    "pr": 7,
                    "head_sha": SHA1,
                    "mode": "hard",
                    "result": "skip",
                    "reason": "ok",
                    "allow_skip_in_hard": False,
                }
            )
            + "\n",
        )
        self.assertEqual(self.status()[1]["satisfied"], False)

    # --- hard-mode skip, allow_skip_in_hard true -----------------------------

    def test_flag_true_allows_a_hard_skip_without_reason_and_records_the_flag(self):
        self.write(self.project_cfg, {"mode": "hard", "allow_skip_in_hard": True})
        code, res = self.log(mode="hard", result="skip")
        self.assertEqual(code, 0)
        e = self.log_lines()[0]
        self.assertEqual((e["reason"], e["allow_skip_in_hard"]), (None, True))
        code, res = self.status()
        self.assertEqual((res["satisfied"], res["via"], res["reason"]), (True, "skip", None))

    def test_flag_true_still_logs_a_given_reason(self):
        self.write(self.user_cfg, {"allow_skip_in_hard": True})
        self.log("--reason", "ok", mode="hard", result="skip")
        self.assertEqual(self.log_lines()[0]["reason"], "ok")

    def test_old_skip_is_not_judged_again_after_the_flag_turns_off(self):
        self.write(self.project_cfg, {"mode": "hard", "allow_skip_in_hard": True})
        self.log(mode="hard", result="skip")
        self.write(self.project_cfg, {"mode": "hard", "allow_skip_in_hard": False})
        self.assertEqual(self.status()[1]["satisfied"], True)
        self.assertEqual(self.log(mode="hard", result="skip")[1]["error"], "reason_required")

    # --- hard-mode skip, allow_skip_in_hard "never" --------------------------

    def test_never_rejects_every_hard_skip(self):
        self.write(self.project_cfg, {"mode": "hard", "allow_skip_in_hard": "never"})
        reason = "I paired on this diff with the author line by line"
        code, res = self.log("--reason", reason, mode="hard", result="skip")
        self.assertEqual((code, res["error"]), (1, "skip_not_allowed"))
        self.assertIn("allow_skip_in_hard is never", res["message"])
        self.assertFalse(os.path.exists(self.log_file))
        self.assertEqual(
            self.log("--reason", "none given", mode="soft", result="skip")[0], 0
        )  # soft skips stay allowed

    def test_never_ignores_old_skips_and_only_a_pass_satisfies(self):
        self.write(self.project_cfg, {"mode": "hard", "allow_skip_in_hard": True})
        self.log(mode="hard", result="skip")
        self.log("--reason", "I paired on this diff with the author line by line", mode="hard", result="skip")
        self.assertEqual(self.status()[1]["satisfied"], True)
        self.write(self.project_cfg, {"mode": "hard", "allow_skip_in_hard": "never"})
        code, res = self.status()
        self.assertEqual((res["satisfied"], res["via"], res["reason"]), (False, None, None))
        self.log(mode="hard")
        code, res = self.status()
        self.assertEqual((res["satisfied"], res["via"], res["passed"]), (True, "pass", True))

    def test_invalid_flag_is_treated_as_false_and_reported(self):
        self.write(self.project_cfg, {"mode": "hard", "allow_skip_in_hard": "yes"})
        code, res = self.run_cli("config")
        self.assertEqual(code, 0)
        self.assertIs(res["effective"]["allow_skip_in_hard"], False)
        self.assertEqual(res["invalid"], {"allow_skip_in_hard": "yes"})
        self.assertIn("allow_skip_in_hard", res["warnings"][0])
        self.assertEqual(self.log(mode="hard", result="skip")[1]["error"], "reason_required")
        self.assertEqual(self.mode()[1]["mode"], "hard")

    # --- config --set-mode --------------------------------------------------

    def test_set_mode_writes_only_the_target_scope(self):
        self.write(self.user_cfg, {"mode": "soft", "pass_valid_hours": 8})
        self.write(self.project_cfg, {"rules": [{"when": {"labels": ["x"]}, "mode": "hard"}]})
        with open(self.user_cfg) as fh:
            user_before = fh.read()
        code, res = self.run_cli("config", "--scope", "project", "--set-mode", "hard")
        self.assertEqual((code, res["written"], res["path"]), (0, True, self.project_cfg))
        with open(self.project_cfg) as fh:
            self.assertEqual(json.load(fh), {"rules": [{"when": {"labels": ["x"]}, "mode": "hard"}], "mode": "hard"})
        with open(self.user_cfg) as fh:
            self.assertEqual(fh.read(), user_before)
        self.assertEqual(res["effective"]["mode"], "hard")
        self.assertEqual(res["effective"]["pass_valid_hours"], 8)

    def test_set_mode_user_scope_creates_the_file_and_leaves_project_alone(self):
        code, res = self.run_cli("config", "--scope", "user", "--set-mode", "off")
        self.assertEqual(code, 0)
        with open(self.user_cfg) as fh:
            self.assertEqual(json.load(fh), {"mode": "off"})
        self.assertFalse(os.path.exists(self.project_cfg))

    def test_set_mode_dry_run_writes_nothing(self):
        code, res = self.run_cli("config", "--scope", "project", "--set-mode", "hard", "--dry-run")
        self.assertEqual((code, res["written"], res["before"], res["after"]), (0, False, None, {"mode": "hard"}))
        self.assertFalse(os.path.exists(self.project_cfg))

    def test_set_mode_needs_a_scope_and_a_repo_for_project(self):
        self.assertEqual(self.run_cli("config", "--set-mode", "hard")[1]["error"], "bad_args")
        code, res = self.run_cli("config", "--scope", "project", "--set-mode", "hard", cwd=self.home)
        self.assertEqual(res["error"], "no_repo")


def draft(categories=("behaviour", "scope-risk", "decisions", "verification")):
    return {
        "focus": "src/app.py › handler() retry change",
        "slots": [
            {
                "category": c,
                "where": f"src/app.py › handler_{i}()",
                "truth": {"text": f"truth {i}", "evidence": f"src/app.py:{i}", "why": f"why truth {i}"},
                "lie": {
                    "text": f"lie {i}",
                    "evidence": f"src/app.py:{i + 10}",
                    "actual": f"actual {i}",
                    "why": f"why lie {i}",
                },
            }
            for i, c in enumerate(categories)
        ],
    }


class Sealed(unittest.TestCase):
    """seal / check / reveal keep the lie's position out of the asking agent's output."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.work = os.path.realpath(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args):
        p = subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True)
        return p.returncode, json.loads(p.stdout), p.stdout

    def seal(self, rnd="1", d=None):
        with open(os.path.join(self.work, f"round-{rnd}.draft.json"), "w") as fh:
            json.dump(draft() if d is None else d, fh)
        return self.run_cli("seal", "--work", self.work, "--round", rnd)

    def key(self, rnd="1"):
        with open(os.path.join(self.work, f"round-{rnd}.key.json")) as fh:
            return json.load(fh)

    def verdict(self, lines, rnd="1"):
        with open(os.path.join(self.work, f"round-{rnd}.verdict.txt"), "w") as fh:
            fh.write("\n".join(lines) + "\n")

    def honest_verdict(self, rnd="1"):
        lie = self.key(rnd)["lie"]
        self.verdict([f"{lab}: {'false' if lab == lie else 'true'} — src/app.py:1 — reason" for lab in "ABCD"], rnd)

    def test_seal_output_never_says_which_statement_is_the_lie(self):
        code, res, raw = self.seal()
        self.assertEqual(code, 0)
        self.assertEqual([s["label"] for s in res["statements"]], list("ABCD"))
        self.assertEqual(set(res["statements"][0]), {"label", "category", "text", "where"})
        self.assertEqual(res["statements"][2]["where"], "src/app.py › handler_2()")
        self.assertEqual(res["focus"], "src/app.py › handler() retry change")
        for word in ('"lie"', '"true"', "evidence", "actual", '"why"', "why truth", "why lie"):
            self.assertNotIn(word, raw)

    def test_seal_puts_the_lie_text_in_the_drawn_slot_and_truths_elsewhere(self):
        _, res, _ = self.seal()
        lie = "ABCD".index(self.key()["lie"])
        for i, st in enumerate(res["statements"]):
            self.assertEqual(st["text"], f"{'lie' if i == lie else 'truth'} {i}")

    def test_key_file_is_private(self):
        self.seal()
        mode = os.stat(os.path.join(self.work, "round-1.key.json")).st_mode & 0o777
        self.assertEqual(mode, 0o600)

    def test_every_position_gets_drawn(self):
        seen = set()
        for i in range(60):
            self.seal(rnd=str(i))
            seen.add(self.key(str(i))["lie"])
        self.assertEqual(seen, set("ABCD"))

    def test_bad_drafts_are_rejected(self):
        self.assertEqual(self.seal(d={"slots": draft()["slots"][:3]})[1]["error"], "bad_draft")
        d = draft()
        d["slots"][1]["category"] = "style"
        self.assertEqual(self.seal(d=d)[1]["error"], "bad_draft")
        d = draft()
        d["slots"][0]["where"] = "  "
        self.assertEqual(self.seal(d=d)[1]["error"], "bad_draft")
        d = draft()
        del d["slots"][2]["lie"]["actual"]
        self.assertEqual(self.seal(d=d)[1]["error"], "bad_draft")
        d = draft()
        d["slots"][3]["lie"]["text"] = d["slots"][3]["truth"]["text"]
        self.assertEqual(self.seal(d=d)[1]["error"], "bad_draft")
        d = draft()
        del d["focus"]
        self.assertEqual(self.seal(d=d)[1]["error"], "bad_draft")
        for side in ("truth", "lie"):
            d = draft()
            d["slots"][1][side]["why"] = " "
            self.assertEqual(self.seal(d=d)[1]["error"], "bad_draft")
        self.assertEqual(self.run_cli("seal", "--work", self.work, "--round", "../x")[1]["error"], "bad_args")

    def test_check_matches_an_agreeing_verifier_and_prints_no_labels(self):
        self.seal()
        self.honest_verdict()
        code, res, _ = self.run_cli("check", "--work", self.work, "--round", "1")
        self.assertEqual((code, res), (0, {"round": "1", "match": True}))

    def test_check_reports_disagreements(self):
        self.seal()
        self.verdict([f"{lab}: true — x — y" for lab in "ABCD"])  # finds no lie
        _, res, _ = self.run_cli("check", "--work", self.work, "--round", "1")
        self.assertFalse(res["match"])
        self.assertEqual([d["label"] for d in res["disagree"]], [self.key()["lie"]])

    def test_check_accepts_markdown_decoration_and_needs_all_four(self):
        self.seal()
        lie = self.key()["lie"]
        self.verdict([f"- **{lab}**: {'FALSE' if lab == lie else 'True'} — x" for lab in "ABCD"])
        self.assertTrue(self.run_cli("check", "--work", self.work, "--round", "1")[1]["match"])
        self.verdict(["A: true — x"])
        self.assertEqual(self.run_cli("check", "--work", self.work, "--round", "1")[1]["error"], "bad_verdict")

    def test_reseal_drops_the_old_verdict(self):
        self.seal()
        self.honest_verdict()
        self.seal()
        self.assertEqual(self.run_cli("check", "--work", self.work, "--round", "1")[1]["error"], "no_verdict")

    def test_reveal_right_and_wrong_pick(self):
        self.seal(d=draft(("decisions",) * 4))
        lie = self.key()["lie"]
        _, res, _ = self.run_cli("reveal", "--work", self.work, "--round", "1", "--pick", lie.lower())
        self.assertTrue(res["correct"])
        self.assertNotIn("missed_category", res)
        self.assertEqual(sum(not s["true"] for s in res["statements"]), 1)
        wrong = next(lab for lab in "ABCD" if lab != lie)
        _, res, _ = self.run_cli("reveal", "--work", self.work, "--round", "1", "--pick", wrong)
        self.assertEqual((res["correct"], res["lie"], res["missed_category"]), (False, lie, "decisions"))

    def test_reveal_teaches_with_focus_and_why(self):
        self.seal()
        lie = self.key()["lie"]
        _, res, _ = self.run_cli("reveal", "--work", self.work, "--round", "1", "--pick", lie)
        self.assertEqual(res["focus"], "src/app.py › handler() retry change")
        for i, st in enumerate(res["statements"]):
            self.assertEqual(st["why"], f"why {'lie' if st['label'] == lie else 'truth'} {i}")

    def test_reveal_feedback_speaks_to_the_user_who_picked(self):
        self.seal()
        lie = self.key()["lie"]
        _, res, _ = self.run_cli("reveal", "--work", self.work, "--round", "1", "--pick", lie)
        self.assertEqual(res["picked_by"], "user")
        self.assertEqual(res["feedback"], f"You picked {lie}, and {lie} is the lie. You got this round right.")
        wrong = next(lab for lab in "ABCD" if lab != lie)
        _, res, _ = self.run_cli("reveal", "--work", self.work, "--round", "1", "--pick", wrong)
        self.assertTrue(res["feedback"].startswith(f"You picked {wrong}, but {wrong} is true. The lie was {lie}"))
        for first_person in ("I ", "I'", " me", " my ", "We ", " we "):
            self.assertNotIn(first_person, res["feedback"])

    def test_a_missed_follow_up_promises_no_further_round(self):
        self.seal(rnd="1f")
        lie = self.key("1f")["lie"]
        wrong = next(lab for lab in "ABCD" if lab != lie)
        _, res, _ = self.run_cli("reveal", "--work", self.work, "--round", "1f", "--pick", wrong)
        self.assertNotIn("follow-up on the same focus", res["feedback"])
        self.assertIn("follow-up round", res["feedback"])

    def test_reveal_before_seal_is_an_error(self):
        code, res, _ = self.run_cli("reveal", "--work", self.work, "--round", "9", "--pick", "A")
        self.assertEqual((code, res["error"]), (1, "not_sealed"))


if __name__ == "__main__":
    unittest.main()
