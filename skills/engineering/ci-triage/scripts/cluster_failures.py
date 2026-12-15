#!/usr/bin/env python3
"""Group a red run's test failures by likely root cause, from structured result files.

Reads JUnit XML, a Playwright JSON report or a Jest JSON report (`--json`),
takes every failed test, cleans its error message (colour codes, numbers,
hex ids, UUIDs and absolute paths are replaced by placeholders, so "timeout
5012ms" and "timeout 5398ms" read the same), and groups failures whose cleaned
messages say much the same thing (TF-IDF cosine, see bm25.py). One group is one
investigation in the ci-triage skill.

Usage:
  cluster_failures.py RESULT_FILE... [--threshold 0.6] [--max-groups 30]

Prints one JSON object:
  files     one entry per input: format detected, failures found, or the error
  failures  failed tests in all files; flaky: tests that passed on a retry
            (Playwright marks them), listed apart and not grouped
  groups    biggest first: size, the cleaned signature (first line), the
            files involved, up to 10 tests, one raw example message, top words

Read-only. Standard library only. Result files come from CI artifacts, so they
are parsed as data: files over 50 MB are refused, and XML goes through the
standard parser (expat 2.4+ refuses entity-expansion bombs).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bm25  # noqa: E402  a copy of scripts/lib/bm25.py, kept identical by scripts/check-shared-files.sh

MAX_BYTES = 50 * 1024 * 1024
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
UUID = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I)
HEX = re.compile(r"\b(?:0x)?[0-9a-f]{8,}\b", re.I)
PATH = re.compile(r"(?:[A-Za-z]:)?(?:/[\w.@+-]+){2,}/([\w.@+-]+)")
NUMBER = re.compile(r"\d+(?:\.\d+)?")


def clean(message: str) -> str:
    """The message with run-specific details replaced, so the same failure reads the same."""
    text = ANSI.sub("", message or "")
    text = UUID.sub("<uuid>", text)
    text = HEX.sub("<hex>", text)
    text = PATH.sub(r"<path>/\1", text)
    text = NUMBER.sub("<n>", text)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    return "\n".join(lines[:5])


def junit(path: str) -> list[dict]:
    root = ET.parse(path).getroot()
    out = []
    for case in root.iter("testcase"):
        for kind in ("failure", "error"):
            el = case.find(kind)
            if el is None:
                continue
            msg = (el.get("message") or "") + "\n" + (el.text or "")
            out.append(
                dict(
                    file=case.get("file") or case.get("classname") or "",
                    name=case.get("name") or "",
                    kind=kind,
                    message=msg.strip(),
                )
            )
            break
    return out


def playwright(data: dict) -> tuple[list[dict], list[dict]]:
    failed, flaky = [], []

    def walk(suite, file=""):
        file = suite.get("file") or file
        for spec in suite.get("specs", []):
            for test in spec.get("tests", []):
                status = test.get("status")
                entry = dict(file=spec.get("file") or file, name=spec.get("title") or "")
                if status == "flaky":
                    flaky.append(entry)
                elif status == "unexpected":
                    errors = [
                        e.get("message") or e.get("stack") or ""
                        for r in test.get("results", [])
                        for e in (r.get("errors") or ([r["error"]] if r.get("error") else []))
                    ]
                    failed.append(dict(entry, kind="failure", message=(errors[-1] if errors else "").strip()))
        for child in suite.get("suites", []):
            walk(child, file)

    for suite in data.get("suites") or []:
        walk(suite)
    # Errors outside any test: globalSetup or teardown failures, config errors, "no tests found".
    for e in data.get("errors") or []:
        message = (e.get("message") or e.get("stack") or "") if isinstance(e, dict) else str(e)
        failed.append(dict(file="", name="(global)", kind="error", message=message.strip()))
    return failed, flaky


def jest(data: dict) -> list[dict]:
    out = []
    for result in data.get("testResults") or []:
        for a in result.get("assertionResults") or []:
            if a.get("status") == "failed":
                out.append(
                    dict(
                        file=result.get("name") or "",
                        name=a.get("fullName") or a.get("title") or "",
                        kind="failure",
                        message="\n".join(a.get("failureMessages") or []).strip(),
                    )
                )
        if result.get("status") == "failed" and not result.get("assertionResults") and result.get("message"):
            # the suite itself failed to run (syntax error, missing module)
            out.append(dict(file=result.get("name") or "", name="(suite)", kind="error", message=result["message"]))
    return out


def read(path: str) -> tuple[dict, list[dict], list[dict]]:
    """(file status, failures, flaky tests) for one result file. Never raises."""
    status = dict(path=path)
    try:
        if os.path.getsize(path) > MAX_BYTES:
            return dict(status, ok=False, error=f"over {MAX_BYTES // (1024 * 1024)} MB, not read"), [], []
        if path.lower().endswith(".xml"):
            failed, flaky, fmt = junit(path), [], "junit"
        else:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict) and "suites" in data and "config" in data:
                (failed, flaky), fmt = playwright(data), "playwright"
            elif isinstance(data, dict) and "testResults" in data:
                failed, flaky, fmt = jest(data), [], "jest"
            else:
                return dict(status, ok=False, error="not a JUnit XML, Playwright JSON or Jest JSON file"), [], []
    except (OSError, ET.ParseError, ValueError, TypeError, AttributeError, KeyError, RecursionError) as e:
        # a missing, broken or wrong-typed file (a null where a list belongs) is reported, never raised
        return dict(status, ok=False, error=f"{type(e).__name__}: {e}"), [], []
    return dict(status, ok=True, format=fmt, failures=len(failed), flaky=len(flaky)), failed, flaky


def group(failures: list[dict], threshold: float = 0.6) -> list[dict]:
    texts = [clean(f["message"]) or f"{f['kind']} with no message" for f in failures]
    vectors = bm25.tfidf(texts)
    groups = []
    clusters = bm25.cluster(texts, threshold=threshold, min_size=1)
    # cluster() leaves out texts with no [a-z0-9] word (non-Latin script, punctuation only):
    # each of those failures is a group of its own, so every failure is counted somewhere.
    seen = {i for idx in clusters for i in idx}
    clusters += [[i] for i in range(len(texts)) if i not in seen]
    for idx in clusters:
        weight = Counter()
        for i in idx:
            weight.update(vectors[i])
        groups.append(
            dict(
                size=len(idx),
                signature=texts[idx[0]].splitlines()[0][:300],
                files=sorted({failures[i]["file"] for i in idx}),
                tests=[dict(file=failures[i]["file"], name=failures[i]["name"]) for i in idx[:10]],
                example=failures[idx[0]]["message"][:600],
                words=[t for t, _ in weight.most_common(5)],
            )
        )
    return groups


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+")
    ap.add_argument("--threshold", type=float, default=0.6, help="cosine similarity a failure needs to join a group")
    ap.add_argument("--max-groups", type=int, default=30)
    a = ap.parse_args(argv)
    statuses, failures, flaky = [], [], []
    for path in a.files:
        st, fl, fk = read(path)
        statuses.append(st)
        failures += fl
        flaky += fk
    groups = group(failures, a.threshold)
    print(
        json.dumps(
            dict(
                files=statuses,
                failures=len(failures),
                flaky=flaky,
                groups=groups[: a.max_groups],
                groups_total=len(groups),
            ),
            ensure_ascii=False,
            indent=1,
        )
    )
    return 0 if all(s["ok"] for s in statuses) else 1


if __name__ == "__main__":
    sys.exit(main())
