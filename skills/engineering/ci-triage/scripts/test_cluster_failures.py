"""Unit tests for cluster_failures.py. Run: python3 -m unittest discover -s <this dir> -v"""

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cluster_failures as cf  # noqa: E402

JUNIT = """<?xml version="1.0"?>
<testsuites>
  <testsuite name="checkout">
    <testcase classname="checkout.spec" name="pays by card" time="5.1">
      <failure message="TimeoutError: waiting for selector #pay-button failed after 5012ms">stack a</failure>
    </testcase>
    <testcase classname="checkout.spec" name="pays by invoice" time="5.4">
      <failure message="TimeoutError: waiting for selector #pay-button failed after 5398ms">stack b</failure>
    </testcase>
    <testcase classname="cart.spec" name="shows total">
      <failure message="AssertionError: expected 42 to equal 40">stack c</failure>
    </testcase>
    <testcase classname="cart.spec" name="setup">
      <error message="ECONNREFUSED 127.0.0.1:5432 connect to database"/>
    </testcase>
    <testcase classname="cart.spec" name="passes"/>
  </testsuite>
</testsuites>
"""

PLAYWRIGHT = {
    "config": {},
    "suites": [
        {
            "file": "login.spec.ts",
            "specs": [
                {
                    "title": "logs in",
                    "file": "login.spec.ts",
                    "tests": [
                        {
                            "status": "unexpected",
                            "results": [
                                {
                                    "errors": [
                                        {"message": "\x1b[31mError: locator.click: Timeout 30000ms exceeded\x1b[0m"}
                                    ]
                                }
                            ],
                        }
                    ],
                },
                {"title": "logs out", "file": "login.spec.ts", "tests": [{"status": "flaky", "results": []}]},
            ],
            "suites": [
                {
                    "title": "nested",
                    "specs": [
                        {
                            "title": "resets password",
                            "tests": [
                                {
                                    "status": "unexpected",
                                    "results": [
                                        {"error": {"message": "Error: locator.click: Timeout 15000ms exceeded"}}
                                    ],
                                }
                            ],
                        },
                        {"title": "passes", "tests": [{"status": "expected", "results": []}]},
                    ],
                }
            ],
        }
    ],
}

JEST = {
    "testResults": [
        {
            "name": "/home/runner/work/app/src/price.test.ts",
            "status": "failed",
            "assertionResults": [
                {"fullName": "price rounds", "status": "failed", "failureMessages": ["Expected: 10\nReceived: 9.99"]},
                {"fullName": "price adds", "status": "passed", "failureMessages": []},
            ],
        },
        {
            "name": "/home/runner/work/app/src/broken.test.ts",
            "status": "failed",
            "assertionResults": [],
            "message": "Cannot find module './missing' from 'broken.test.ts'",
        },
    ]
}


class Files(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, content):
        path = os.path.join(self.tmp.name, name)
        with open(path, "w") as fh:
            fh.write(content if isinstance(content, str) else json.dumps(content))
        return path

    def run_main(self, *paths):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = cf.main([*paths])
        return code, json.loads(buf.getvalue())

    def test_junit_groups_the_same_timeout_and_keeps_others_apart(self):
        code, out = self.run_main(self.write("r.xml", JUNIT))
        self.assertEqual(code, 0)
        self.assertEqual(out["files"][0]["format"], "junit")
        self.assertEqual(out["failures"], 4)
        self.assertEqual([g["size"] for g in out["groups"]], [2, 1, 1])
        top = out["groups"][0]
        self.assertEqual({t["name"] for t in top["tests"]}, {"pays by card", "pays by invoice"})
        self.assertIn("<n>ms", top["signature"])
        self.assertEqual(top["files"], ["checkout.spec"])

    def test_playwright_reads_nested_suites_and_lists_flaky_apart(self):
        _, out = self.run_main(self.write("pw.json", PLAYWRIGHT))
        self.assertEqual(out["files"][0]["format"], "playwright")
        self.assertEqual(out["failures"], 2)
        self.assertEqual(out["flaky"], [{"file": "login.spec.ts", "name": "logs out"}])
        self.assertEqual([g["size"] for g in out["groups"]], [2])
        self.assertNotIn("\x1b", out["groups"][0]["signature"])

    def test_jest_reads_failed_assertions_and_suite_errors(self):
        _, out = self.run_main(self.write("jest.json", JEST))
        self.assertEqual(out["files"][0]["format"], "jest")
        self.assertEqual(out["failures"], 2)
        names = {t["name"] for g in out["groups"] for t in g["tests"]}
        self.assertEqual(names, {"price rounds", "(suite)"})

    def test_unknown_and_broken_files_are_reported_not_raised(self):
        code, out = self.run_main(
            self.write("other.json", {"hello": 1}),
            self.write("bad.xml", "<testsuite><testcase>"),
            self.write("r.xml", JUNIT),
        )
        self.assertEqual(code, 1)
        self.assertEqual([f["ok"] for f in out["files"]], [False, False, True])
        self.assertIn("not a JUnit XML", out["files"][0]["error"])
        self.assertIn("ParseError", out["files"][1]["error"])
        self.assertEqual(out["failures"], 4)

    def test_wrong_typed_fields_are_reported_and_other_files_still_count(self):
        # A null list reads as empty; an entry of the wrong type is reported, not raised.
        files = [
            {"config": {}, "suites": None},
            {"testResults": None},
            {"testResults": [{"name": "a", "assertionResults": None}]},
            {"config": {}, "suites": [None]},
            {"testResults": [None]},
        ]
        paths = [self.write(f"f{i}.json", b) for i, b in enumerate(files)] + [self.write("r.xml", JUNIT)]
        code, out = self.run_main(*paths)
        self.assertEqual(code, 1)
        self.assertEqual([f["ok"] for f in out["files"]], [True, True, True, False, False, True])
        self.assertIn("AttributeError", out["files"][3]["error"])
        self.assertEqual(out["failures"], 4)

    def test_every_failure_lands_in_a_group(self):
        junit = (
            '<testsuite><testcase name="a"><failure message="Ошибка соединения"/></testcase>'
            '<testcase name="b"><failure message="タイムアウトしました"/></testcase>'
            '<testcase name="c"><failure message="!!!"/></testcase>'
            '<testcase name="d"><failure message="timeout 5000ms"/></testcase></testsuite>'
        )
        _, out = self.run_main(self.write("u.xml", junit))
        self.assertEqual(out["failures"], 4)
        self.assertEqual(sum(g["size"] for g in out["groups"]), 4)

    def test_playwright_top_level_errors_are_failures(self):
        report = {"config": {}, "suites": [], "errors": [{"message": "Error: globalSetup failed"}]}
        _, out = self.run_main(self.write("pw.json", report))
        self.assertEqual(out["failures"], 1)
        self.assertEqual(out["groups"][0]["tests"], [{"file": "", "name": "(global)"}])


class Clean(unittest.TestCase):
    def test_replaces_run_specific_details(self):
        msg = "\x1b[31mTimeout 5012ms\x1b[0m at /home/runner/work/app/src/login.ts:42 id 3f2a9c1e-5b7d-4e8a-9c21-7d4e5f6a8b90 sha deadbeefcafe12"
        self.assertEqual(cf.clean(msg), "Timeout <n>ms at <path>/login.ts:<n> id <uuid> sha <hex>")

    def test_keeps_the_first_five_lines(self):
        self.assertEqual(cf.clean("\n".join(f"line {i}" for i in range(9))).count("\n"), 4)


if __name__ == "__main__":
    unittest.main()
