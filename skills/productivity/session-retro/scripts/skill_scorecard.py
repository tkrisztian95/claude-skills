#!/usr/bin/env python3
"""Score how well each skill works for you, from local Claude Code transcripts.

Reads ~/.claude/projects/<project>/<session>.jsonl and the installed skills
(~/.claude/plugins/installed_plugins.json and ~/.claude/skills), and writes
one JSON file (default skills.json) with:

  skills    one record per skill used in the window, most used first:
            uses, sessions, last use, how each use started, friction,
            result:/failed: markers, missed triggers, a verdict and why, and
            a few examples to check the verdict against
  unused    skills with no use in the window, from plugins you used at least
            once and from your own skills folder (a plugin you never used is
            listed once under plugins, not skill by skill)
  plugins   one record per installed plugin: skills, how many you used, uses
  status    what was scanned and skipped, and every warning

How a use started:
  slash     you typed /<skill>
  named     Claude loaded it, and your message named the skill
  auto      Claude loaded it from your words alone (the description worked)
  chained   Claude loaded it with no message from you since the last skill
            (one skill handing over to another)

Friction counts what happened from a use until your 3rd message after it, or
until the next skill use: interrupts, tool calls you denied, and corrections
in your next 2 messages ("no", "wrong", "I said", "why did you" ...). A use
with any of them is "rough". A classifier denial is a policy, not friction:
it is counted apart.

A missed trigger is one of your messages that contains every word of a
phrase quoted in a skill's description (at least 2 words, stopwords and
endings ignored) while that skill did not load in that turn and had not
loaded earlier in the session. When another skill loaded in that turn, it is
counted as "competed" instead. Messages that mention the word "skill" talk
about skills rather than ask for one, and are left out. It is a lead, not
proof: each example names the phrase that matched, so check them. A skill
loaded by another skill in half its uses or more is an engine behind others,
and its own triggers are not judged.

Usage:
  skill_scorecard.py [--days 30] [--since 2026-11-01] [--out skills.json]
                     [--projects-root ~/.claude/projects]
                     [--plugins-file ~/.claude/plugins/installed_plugins.json]
                     [--skills-dir DIR ...] [--plugin NAME ...]
                     [--project REGEX] [--exclude REGEX]
                     [--skip-session ID ...] [--min-uses 3]

Standard library only. Read-only on the transcripts and the skills.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

# python3 -I leaves this script's folder off sys.path; the helpers sit next to it.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bm25  # noqa: E402  a copy of scripts/lib/bm25.py, kept identical by scripts/check-shared-files.sh
import extract  # noqa: E402

# Your messages after a use that count as your reaction to it.
REACTIONS = 2
# A message longer than this matches almost any phrase, so it is not checked
# for missed triggers.
TRIGGER_MAX_WORDS = 80
# A reply that pushes back on what the skill just did.
CORRECTION = re.compile(
    r"^\s*(no|nope|wrong|stop|wait|hold on|undo|revert)\b"
    r"|\b(that'?s (not|wrong)|not what i|i (said|asked|meant)|why did you|you (didn'?t|forgot|missed|skipped)"
    r"|should(n'?t| not) have|i told you)\b",
    re.IGNORECASE,
)
# A message that talks about skills ("my PR review skill should ...") is not
# asking to run one, so it is left out of the missed-trigger check.
ABOUT_SKILLS = re.compile(r"\bskills?\b", re.IGNORECASE)
# A skill loaded by another skill this often is an engine behind others: its
# own triggers are not judged.
CHAINED_SHARE = 0.5
MARKER = re.compile(r"^\s*(result|failed|needs input):", re.IGNORECASE | re.MULTILINE)
QUOTED = re.compile(r'"([^"]{3,80})"')
NAME = re.compile(r"^name:\s*['\"]?([^'\"\s]+)", re.MULTILINE)
DESCRIPTION = re.compile(r"^description:\s*(?:>-|>|\|-|\|)?\s*\n?(.*?)(?=^[A-Za-z][\w-]*:|\Z)", re.S | re.M)
SKIP_DIRS = {".git", "node_modules", ".claude"}


def read_skill(path: str) -> tuple[str, str] | None:
    """(name, description) from a SKILL.md front matter; the folder name when the front matter has no name."""
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError:
        return None
    parts = text.split("---", 2)
    if len(parts) < 3:
        return None
    front = parts[1]
    name, desc = NAME.search(front), DESCRIPTION.search(front)
    folder = os.path.basename(os.path.dirname(path))
    description = " ".join(desc.group(1).split()).strip("'\"").replace('\\"', '"') if desc else ""
    return (name.group(1) if name else folder), description


def words_of(text: str) -> set[str]:
    """bm25 tokens without 1-letter ones: a contraction ("it's") leaves an "s" that almost every message has."""
    return {t for t in bm25.tokenize(text) if len(t) > 1}


def phrases(description: str) -> list[tuple[str, frozenset[str]]]:
    """(phrase, its token set) for the phrases quoted in a description that have at least 2 distinct words."""
    found = []
    for p in dict.fromkeys(QUOTED.findall(description)):
        toks = frozenset(words_of(p))
        if len(toks) >= 2:
            found.append((p, toks))
    return found


def plugin_skills(install: str) -> tuple[str | None, list[str]]:
    """(plugin name from its manifest, SKILL.md paths) for an installed plugin folder."""
    name, listed = None, None
    try:
        with open(os.path.join(install, ".claude-plugin", "plugin.json"), encoding="utf-8") as fh:
            manifest = json.load(fh)
        if isinstance(manifest, dict):
            name, listed = manifest.get("name"), manifest.get("skills")
    except (OSError, ValueError):
        pass
    if isinstance(listed, str):
        listed = [listed]
    paths = []
    if isinstance(listed, list) and listed:
        for rel in listed:
            d = os.path.normpath(os.path.join(install, str(rel)))
            if os.path.isfile(os.path.join(d, "SKILL.md")):
                paths.append(os.path.join(d, "SKILL.md"))
            else:
                paths += sorted(glob.glob(os.path.join(d, "*", "SKILL.md")))
    else:
        paths = sorted(glob.glob(os.path.join(install, "skills", "*", "SKILL.md")))
    return name, paths


def load_catalog(plugins_file: str, skills_dirs: list[str]) -> tuple[list[dict], list[str]]:
    """Every installed skill as {name, short, plugin, description, phrases}, plus warnings."""
    skills, warnings = [], []
    path = os.path.expanduser(plugins_file)
    try:
        with open(path, encoding="utf-8") as fh:
            installed = (json.load(fh) or {}).get("plugins") or {}
    except FileNotFoundError:
        installed = {}
        warnings.append(f"no plugin list at {path}: plugin skills are not in the catalog")
    except (OSError, ValueError, AttributeError) as e:
        installed = {}
        warnings.append(f"could not read {path} ({e.__class__.__name__}): plugin skills are not in the catalog")
    if not isinstance(installed, dict):
        installed = {}
    for key, entries in sorted(installed.items()):
        entries = [e for e in entries or [] if isinstance(e, dict) and os.path.isdir(str(e.get("installPath", "")))]
        if not entries:
            continue
        entry = max(entries, key=lambda e: str(e.get("lastUpdated") or e.get("installedAt") or ""))
        manifest_name, paths = plugin_skills(entry["installPath"])
        plugin = manifest_name or key.split("@")[0]
        for p in paths:
            got = read_skill(p)
            if got:
                skills.append(dict(name=f"{plugin}:{got[0]}", short=got[0], plugin=plugin, description=got[1], path=p))
    for d in skills_dirs:
        for p in sorted(glob.glob(os.path.join(os.path.expanduser(d), "*", "SKILL.md"))):
            got = read_skill(p)
            if got:
                skills.append(dict(name=got[0], short=got[0], plugin=None, description=got[1], path=p))
    seen, unique = set(), []
    for s in skills:
        if s["name"] not in seen:
            seen.add(s["name"])
            s["phrases"] = phrases(s["description"])
            unique.append(s)
    return unique, warnings


class Catalog:
    def __init__(self, skills: list[dict]):
        self.skills = skills
        self.by_name = {s["name"]: s for s in skills}
        self.by_short: dict[str, list[dict]] = {}
        for s in skills:
            self.by_short.setdefault(s["short"], []).append(s)
        # Each phrase is filed under one of its words, so a message is checked
        # only against phrases that share a word with it.
        self.index: dict[str, list[tuple[str, str, frozenset[str]]]] = {}
        for s in skills:
            for text, ph in s["phrases"]:
                self.index.setdefault(min(ph), []).append((s["name"], text, ph))

    def resolve(self, raw: str, strict: bool = False) -> str | None:
        """The catalog name for a skill as Claude or the user wrote it.

        strict (slash commands): None unless it is in the catalog, since most
        slash commands (/clear, /rename) are not skills. Otherwise an unknown
        name is kept as written.
        """
        raw = (raw or "").strip().lstrip("/")
        if not raw:
            return None
        if raw in self.by_name:
            return raw
        if ":" not in raw and len(self.by_short.get(raw, [])) == 1:
            return self.by_short[raw][0]["name"]
        return None if strict else raw

    def matches(self, text: str) -> dict[str, str]:
        """{skill: the longest of its quoted trigger phrases whose every word is in text}."""
        toks = words_of(text)
        hits: dict[str, tuple[int, str]] = {}
        for tok in toks:
            for name, phrase, ph in self.index.get(tok, ()):
                if ph <= toks and len(ph) > hits.get(name, (0, ""))[0]:
                    hits[name] = (len(ph), phrase)
        return {name: phrase for name, (_, phrase) in hits.items()}


def new_use(skill, via, ts, session, title) -> dict[str, Any]:
    return dict(
        skill=skill,
        via=via,
        ts=ts,
        session=session,
        title=title,
        replies=0,
        reaction=None,
        corrections=[],
        interrupts=0,
        denials_user=0,
        denials_classifier=0,
        load_error=False,
        markers=Counter(),
    )


def scan(path: str, cutoff: datetime, catalog: Catalog) -> dict | None:
    """Skill uses and typed messages of one transcript, both limited to the window."""
    session = os.path.basename(path)[:-6]
    title = None
    uses: list[dict[str, Any]] = []
    msgs: list[dict[str, Any]] = []
    unknown_cmds: Counter = Counter()
    active: dict[str, Any] | None = None  # the use whose friction window is still open
    loaded: set[str] = set()  # skills loaded earlier in this session
    since_human = 0  # your messages since the last use started
    last_text = ""
    by_tool_id: dict[str, dict[str, Any]] = {}

    with open(path, errors="replace") as fh:
        for line in fh:
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if not isinstance(o, dict):
                continue
            t, ts = o.get("type"), o.get("timestamp")
            dt = extract.parse_ts(ts) if ts else None
            in_window = dt is not None and dt >= cutoff
            if t == "ai-title":
                title = o.get("aiTitle") or o.get("title") or title
                continue
            if t == "assistant":
                msg = o.get("message")
                content = (msg.get("content") if isinstance(msg, dict) else None) or []
                if not isinstance(content, list):
                    continue
                txt = extract.text_of(content)
                if active is not None and txt:
                    for m in MARKER.finditer(txt):
                        active["markers"][m.group(1).lower()] += 1
                for c in content:
                    if not (isinstance(c, dict) and c.get("type") == "tool_use" and c.get("name") == "Skill"):
                        continue
                    name = catalog.resolve(str((c.get("input") or {}).get("skill") or ""))
                    if not name:
                        continue
                    if in_window:
                        short = name.split(":")[-1].lower()
                        low = last_text.lower()
                        if since_human == 0 and active is not None:
                            via = "chained"
                        elif short in low or short.replace("-", " ") in low:
                            via = "named"
                        else:
                            via = "auto"
                        active = new_use(name, via, ts, session, title)
                        uses.append(active)
                        by_tool_id[str(c.get("id"))] = active
                        if msgs:
                            msgs[-1]["turn"].add(name)
                        since_human = 0
                    loaded.add(name)
                continue

            # Your messages: a user entry from a human, or one typed while
            # Claude was still working (a queued_command attachment).
            if t == "attachment":
                att = o.get("attachment")
                if not (isinstance(att, dict) and att.get("type") == "queued_command"):
                    continue
                meta, origin, content = att.get("isMeta"), att.get("origin"), att.get("prompt")
            elif t == "user":
                msg = o.get("message")
                meta, origin = o.get("isMeta"), o.get("origin")
                content = msg.get("content") if isinstance(msg, dict) else None
            else:
                continue
            kind = origin.get("kind") if isinstance(origin, dict) else origin

            if kind == "human" and not meta:
                raw = extract.text_of(content)
                cmd = extract.command_text(raw)
                if cmd:
                    word = cmd.split()[0]
                    name = catalog.resolve(word, strict=True)
                    if name is None:
                        if in_window:
                            unknown_cmds[word] += 1
                    else:
                        if in_window:
                            active = new_use(name, "slash", ts, session, title)
                            uses.append(active)
                            msgs.append(dict(ts=ts, text=cmd, cmd=True, loaded=set(loaded), turn={name}))
                        loaded.add(name)
                        since_human = 0
                        last_text = cmd
                        continue
                own = extract.PASTE.sub(lambda mm: f"[PASTE {len(mm.group(1))} chars]", cmd or raw)
                own = extract.TAG_NOISE.sub("", own).strip()
                if not own:
                    continue
                if active is not None:
                    active["replies"] += 1
                    if active["replies"] > REACTIONS:
                        active = None
                    else:
                        if active["replies"] == 1:
                            active["reaction"] = extract.clip(own, 160)
                        if CORRECTION.search(own):
                            active["corrections"].append(extract.clip(own, 160))
                since_human += 1
                last_text = own
                if in_window:
                    msgs.append(dict(ts=ts, text=own, cmd=bool(cmd), loaded=set(loaded), turn=set()))
                continue

            if not isinstance(content, list):
                continue
            for c in content:
                if not isinstance(c, dict):
                    continue
                # A denied tool call also writes "[Request interrupted by user for
                # tool use]"; it is counted as a denial below, not as an interrupt.
                text = (c.get("text") or "") if c.get("type") == "text" else ""
                if "[Request interrupted by user" in text and "for tool use" not in text:
                    if active is not None:
                        active["interrupts"] += 1
                if c.get("type") != "tool_result":
                    continue
                use = by_tool_id.get(str(c.get("tool_use_id")))
                if use is not None and c.get("is_error"):
                    use["load_error"] = True
                if active is None:
                    continue
                body = c.get("content")
                body = body if isinstance(body, str) else extract.text_of(body)
                if "Permission for this action was denied" in body:
                    active["denials_classifier"] += 1
                elif "doesn't want to proceed" in body:
                    active["denials_user"] += 1

    if not uses and not msgs:
        return None
    return dict(session=session, title=title, uses=uses, msgs=msgs, unknown_cmds=unknown_cmds)


def triggers(sessions: list[dict], catalog: Catalog) -> dict[str, dict]:
    """Per skill: messages that matched its trigger phrases, and what happened to them."""
    out: dict[str, dict[str, Any]] = {}
    for s in sessions:
        for m in s["msgs"]:
            if m["cmd"] or extract.words(m["text"]) > TRIGGER_MAX_WORDS or ABOUT_SKILLS.search(m["text"]):
                continue
            for name, phrase in catalog.matches(m["text"]).items():
                t = out.setdefault(
                    name, dict(hit_used=0, in_context=0, competed=0, missed=0, phrases=Counter(), examples=[])
                )
                t["phrases"][phrase] += 1
                if name in m["turn"]:
                    t["hit_used"] += 1
                elif name in m["loaded"]:
                    t["in_context"] += 1
                elif m["turn"]:
                    t["competed"] += 1
                    t.setdefault("competed_with", Counter()).update(m["turn"])
                else:
                    t["missed"] += 1
                    if len(t["examples"]) < 3:
                        t["examples"].append(
                            dict(ts=m["ts"], title=s["title"], phrase=phrase, text=extract.clip(m["text"], 160))
                        )
    for t in out.values():
        t["phrases"] = t["phrases"].most_common(3)
        judged = t["hit_used"] + t["missed"]
        t["recall_pct"] = extract.pct(t["hit_used"], judged)
        if "competed_with" in t:
            t["competed_with"] = t["competed_with"].most_common(3)
    return out


def rough(use: dict) -> bool:
    return bool(use["interrupts"] or use["denials_user"] or use["corrections"])


def verdict(rec: dict, min_uses: int = 3) -> tuple[str, str]:
    """(verdict, why) for one skill record. A proposal for the retro to check, not a decision."""
    uses = rec["uses"]
    t = rec.get("triggers") or {}
    missed, recall = t.get("missed", 0), t.get("recall_pct")
    chained = rec["started"].get("chained", 0)
    engine = uses >= min_uses and chained >= CHAINED_SHARE * uses
    if missed >= 2 and (recall is None or recall < 50) and not engine:
        return "fix description", (
            f"{missed} of your messages matched its trigger phrases but it did not load"
            + (f" (it loaded for {recall}% of matching messages)" if recall is not None else "")
        )
    if uses == 0:
        return "unused", "no use in the window"
    if uses < min_uses:
        return "too few uses", f"{uses} use(s): not enough to judge"
    if rec["friction_pct"] is not None and rec["friction_pct"] >= 40:
        return "fix steps", (
            f"{rec['outcomes']['rough']} of {uses} uses had an interrupt, a denied tool call or a correction"
        )
    failed = rec["outcomes"].get("failed", 0)
    if failed * 4 >= uses:
        return "fix steps", f"{failed} of {uses} uses ended with a failed: marker"
    if engine:
        return "keep", f"loaded by another skill in {chained} of {uses} uses; its own triggers are not judged"
    if rec["started"].get("slash", 0) == uses and uses >= 5:
        return "check trigger", f"always typed by hand ({uses} of {uses}): check whether it should load on its own"
    return "keep", f"{uses} uses, {rec['friction_pct'] or 0}% rough"


def aggregate(sessions: list[dict], catalog: Catalog, plugins_filter: set[str], min_uses: int) -> dict:
    uses = [u for s in sessions for u in s["uses"]]
    trig = triggers(sessions, catalog)
    by_skill: dict[str, list[dict]] = {}
    for u in uses:
        by_skill.setdefault(u["skill"], []).append(u)

    def plugin_of(name):
        s = catalog.by_name.get(name)
        if s:
            return s["plugin"]
        return name.split(":")[0] if ":" in name else None

    def keep(name):
        return not plugins_filter or (plugin_of(name) or "") in plugins_filter

    records = []
    for name, us in by_skill.items():
        if not keep(name):
            continue
        n_rough = sum(rough(u) for u in us)
        markers = Counter()
        for u in us:
            markers.update(u["markers"])
        failed = sum(1 for u in us if u["markers"].get("failed"))
        rec = dict(
            skill=name,
            plugin=plugin_of(name),
            in_catalog=name in catalog.by_name,
            uses=len(us),
            sessions=len({u["session"] for u in us}),
            last_used=max(u["ts"] for u in us),
            started=dict(Counter(u["via"] for u in us)),
            outcomes=dict(
                rough=n_rough,
                failed=failed,
                clean=sum(1 for u in us if not rough(u) and not u["markers"].get("failed")),
            ),
            friction_pct=extract.pct(n_rough, len(us)),
            corrections=sum(len(u["corrections"]) for u in us),
            interrupts=sum(u["interrupts"] for u in us),
            denials_user=sum(u["denials_user"] for u in us),
            denials_classifier=sum(u["denials_classifier"] for u in us),
            load_errors=sum(u["load_error"] for u in us),
            repeats=sum(n - 1 for n in Counter(u["session"] for u in us).values() if n > 1),
            markers=dict(markers),
            triggers=trig.get(name) or {},
            examples=[
                dict(
                    ts=u["ts"],
                    title=u["title"],
                    via=u["via"],
                    interrupts=u["interrupts"],
                    denials_user=u["denials_user"],
                    corrections=u["corrections"][:2],
                    reaction=u["reaction"],
                )
                for u in us
                if rough(u)
            ][-3:],
        )
        rec["verdict"], rec["why"] = verdict(rec, min_uses)
        records.append(rec)
    records.sort(key=lambda r: (-r["uses"], r["skill"]))

    used_plugins = {r["plugin"] for r in records}
    unused = []
    for s in catalog.skills:
        if s["name"] in by_skill or not keep(s["name"]):
            continue
        if s["plugin"] is not None and s["plugin"] not in used_plugins:
            continue
        rec = dict(
            skill=s["name"],
            plugin=s["plugin"],
            uses=0,
            friction_pct=None,
            outcomes={},
            markers={},
            started={},
            triggers=trig.get(s["name"]) or {},
        )
        v, why = verdict(rec, min_uses)
        unused.append(dict(skill=s["name"], plugin=s["plugin"], triggers=rec["triggers"], verdict=v, why=why))
    unused.sort(key=lambda r: (r["verdict"] != "fix description", r["plugin"] or "", r["skill"]))

    plugins: dict[str, dict] = {}
    for s in catalog.skills:
        if s["plugin"] is None or not keep(s["name"]):
            continue
        p = plugins.setdefault(s["plugin"], dict(plugin=s["plugin"], skills=0, used=0, uses=0))
        p["skills"] += 1
        if s["name"] in by_skill:
            p["used"] += 1
            p["uses"] += len(by_skill[s["name"]])
    return dict(
        skills=records,
        unused=unused,
        plugins=sorted(plugins.values(), key=lambda p: (p["used"] > 0, p["uses"], p["plugin"])),
        verdicts=dict(Counter(r["verdict"] for r in records + unused)),
    )


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--since", help="ISO date; overrides --days")
    ap.add_argument("--out", default="skills.json", help="output file, or - for stdout")
    ap.add_argument("--projects-root", default="~/.claude/projects")
    ap.add_argument("--plugins-file", default="~/.claude/plugins/installed_plugins.json")
    ap.add_argument(
        "--skills-dir",
        action="append",
        help="a folder of skill folders (default: ~/.claude/skills); repeat for more",
    )
    ap.add_argument("--plugin", action="append", default=[], help="only score this plugin's skills; repeatable")
    ap.add_argument("--project", help="regex on the project folder name to keep")
    ap.add_argument("--exclude", default=r"^-private-tmp|^-tmp", help="regex on the project folder name to skip")
    ap.add_argument("--skip-session", action="append", default=[], help="session id to leave out (the retro itself)")
    ap.add_argument("--min-uses", type=int, default=3, help="uses a skill needs before it gets a verdict")
    a = ap.parse_args(argv)

    if a.since:
        cutoff = extract.parse_ts(a.since if "T" in a.since else a.since + "T00:00:00+00:00")
        if cutoff is None:
            sys.exit(f"bad --since: {a.since}")
        if cutoff.tzinfo is None:
            cutoff = cutoff.replace(tzinfo=timezone.utc)
    else:
        cutoff = datetime.now(timezone.utc) - timedelta(days=a.days)

    skills, warnings = load_catalog(a.plugins_file, a.skills_dir or ["~/.claude/skills"])
    catalog = Catalog(skills)
    root = os.path.expanduser(a.projects_root)
    exclude = re.compile(a.exclude) if a.exclude else None
    keep = re.compile(a.project) if a.project else None
    skip = set(a.skip_session)
    sessions, scanned, unreadable = [], 0, 0
    unknown_cmds: Counter = Counter()
    for path in sorted(glob.glob(os.path.join(root, "*", "*.jsonl"))):
        proj = os.path.basename(os.path.dirname(path))
        if (exclude and exclude.search(proj)) or (keep and not keep.search(proj)):
            continue
        if os.path.basename(path)[:-6] in skip:
            continue
        try:
            if datetime.fromtimestamp(os.path.getmtime(path), timezone.utc) < cutoff:
                continue
            scanned += 1
            s = scan(path, cutoff, catalog)
        except OSError:
            unreadable += 1
            continue
        if s:
            sessions.append(s)
            unknown_cmds.update(s["unknown_cmds"])

    result = aggregate(sessions, catalog, set(a.plugin), a.min_uses)
    total_uses = sum(r["uses"] for r in result["skills"])
    typed = sum(len(s["msgs"]) for s in sessions)
    if not catalog.skills:
        warnings.append("the skill catalog is empty: unused skills and missed triggers cannot be found")
    if typed and not total_uses and not a.plugin:
        warnings.append(
            f"no skill use found in {len(sessions)} sessions with {typed} typed messages:"
            " the transcript format may have changed"
        )
    if unreadable:
        warnings.append(f"{unreadable} transcript(s) could not be read")
    result["status"] = dict(
        window=dict(since=cutoff.isoformat(), until=datetime.now(timezone.utc).isoformat()),
        transcripts_scanned=scanned,
        sessions=len(sessions),
        sessions_with_skills=sum(1 for s in sessions if s["uses"]),
        typed_messages=typed,
        uses=total_uses,
        catalog=dict(
            skills=len(catalog.skills),
            plugins=len({s["plugin"] for s in catalog.skills if s["plugin"]}),
            with_trigger_phrases=sum(1 for s in catalog.skills if s["phrases"]),
        ),
        plugin_filter=sorted(a.plugin),
        other_slash_commands=unknown_cmds.most_common(10),
        warnings=warnings,
    )
    text = json.dumps(result, indent=1, default=sorted)
    if a.out == "-":
        print(text)
    else:
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        with open(a.out, "w") as fh:
            fh.write(text)
        print(
            f"{total_uses} skill uses of {len(result['skills'])} skills in {len(sessions)} sessions since "
            f"{cutoff:%Y-%m-%d}; {len(result['unused'])} unused; verdicts {result['verdicts']} -> {a.out}"
        )
    for w in warnings:
        print(f"warning: {w}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
