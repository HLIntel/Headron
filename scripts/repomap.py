#!/usr/bin/env python3
"""The parts of a repository a piece of work leans on, best first, cut to a number of tokens.

    headron map                                  what the most files here use
    headron map <file> ... [--goal "..."]        the parts of these files, what they call, what calls them, and what
                                                 the goal's words find

WHY. An agent that opens a repository reads whole files to find the few definitions it needs. The search index already
holds every declared part and every name each part calls, so what uses what is a lookup, never a second parse. An
edited file changes its own rows in the index, and the map with them.

It works in whichever repository it is run from, and sends nothing anywhere.

MEASURED, AND SO KEPT SIMPLE. Two ways to order parts by a walk over these links (PageRank, the usual choice) were tried
on past commits: neither found the other files a commit went on to change as often as the search over the goal's words.
So the links answer what they are certain of, who calls whom, and the search answers the goal.

proves: the same tree and question give the same map, it fits its budget, and every line range was read from the bytes
  whose digest is beside it
does_not_prove: that the parts are sufficient. A name is matched by spelling within the files a file imports, so a call
  through a variable or a callback is not seen
closed_by: repomap_test.py
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from functools import lru_cache
from itertools import groupby, zip_longest
from pathlib import Path, PurePosixPath
from typing import Any, NamedTuple

import atlasindex
from atlascore import ROOT, headron_home, ls_files, resolved_once, text_of, worktree
from contentcache import Snapshot, identity
from contextcost import tokens
from syntaxtree import PREAMBLE, parts_of

Place = tuple[int, int]  # a part in the index: its segment and its row
Links = Mapping[Place, Counter[Place]]
MAP_TOKENS = 1000  # what a map costs unless the caller says otherwise
LINE = 110  # a declaration is shown to this many characters
TEST_FILE = re.compile(r"(?:^|/)test_[^/]*\.py$|_test\.py$")
RUN_BY_NAME = re.compile(r"^(?:test_|Test)|Tests?$|TestCase$")  # what pytest and unittest collect
LISTED = 100  # how many parts of each kind a change's record names
FOUND = 10  # how many parts the goal's words may bring


class Uses(NamedTuple):
    rows: dict[Place, atlasindex.Row]
    calls: Links
    called_by: Links


def _folder(root: Path) -> Path:
    """Where a checkout's index is kept: another repository's is in HEADRON_HOME, never in its tree."""
    if resolved_once(root) == resolved_once(ROOT):
        return atlasindex.store_dir()
    return headron_home() / "index" / identity("tree", str(resolved_once(root)))[:16]


def of_tree(root: Path) -> atlasindex.Index:
    """The index of any checkout, brought up to date."""
    if resolved_once(root) == resolved_once(ROOT):
        return atlasindex.current()
    folder = _folder(root)
    live, held = atlasindex._live(root), atlasindex._load(folder)
    if held.checksums != live:
        held = atlasindex._updated(held, live, root)
        atlasindex._save(held, folder)
    return held


def of_files(root: Path, names: Iterable[str]) -> atlasindex.Index:
    """An index of these files alone, for a caller that may write nothing. A file whose bytes the kept index already
    holds is not read apart again."""
    now = Snapshot(root)
    return atlasindex._updated(
        atlasindex._load(_folder(root)), {name: held for name in names if (held := now.content(name))}, root
    )


def _reach(index: atlasindex.Index, rows: Mapping[Place, atlasindex.Row]) -> dict[str, set[str]]:
    """The files whose parts each file can name: its own, those it imports, and for Go its whole package."""
    reach = {path: {path} for path in index.checksums}
    folder = {path: path.rpartition("/")[0] for path in reach}
    modules, packages = defaultdict(set), defaultdict(set)
    for path in reach:
        if path.endswith(".py"):
            modules[PurePosixPath(path).stem.lower()].add(path)
        elif path.endswith(".go"):
            packages[folder[path]].add(path)
    for stem, paths in modules.items():
        for user in {rows[place].path for place, _ in index.postings(f"~from_{stem}")}:
            reach[user] |= {path for path in paths if folder[path] == folder[user]} or paths
    for paths in packages.values():
        for path in paths:
            reach[path] |= paths
    return reach


def uses(index: atlasindex.Index) -> Uses:
    """Which part calls which. A call reaches a part of its own file first, then of a file its own imports, so
    `rows.append` is not taken for a function named `append` somewhere else."""
    rows = {(at, number): row for at, number, row in index.rows()}
    reach = _reach(index, rows)
    declared: dict[str, list[Place]] = defaultdict(list)
    for place, row in rows.items():
        if row.shapes and row.symbol.isidentifier():
            declared[row.symbol.lower()].append(place)
    calls: dict[Place, Counter[Place]] = defaultdict(Counter)
    called_by: dict[Place, Counter[Place]] = defaultdict(Counter)
    for name, places in declared.items():
        for user, times in index.postings(f"~call_{name}"):
            path = rows[user].path
            own = [place for place in places if rows[place].path == path]
            for place in own or [place for place in places if rows[place].path in reach[path]]:
                if place != user:
                    calls[user][place] += times
                    called_by[place][user] += times
    return Uses(rows, calls, called_by)


def tests_calling(root: Path, files: Iterable[str]) -> dict[str, list[str]]:
    """For each file, the test files that call one of its parts, most calls first. Only files a runner collects tests
    from: one with no test function or class answers a runner with "nothing ran".

    It reads the files and the tests that spell one of their names, and writes nothing: a plan asks this."""
    found: dict[str, Counter[str]] = {name: Counter() for name in files}
    stems = {PurePosixPath(name).stem for name in found}
    tests = [
        name
        for name in ls_files(root, "*.py")
        if TEST_FILE.search(name)
        and (root / name).is_file()
        and stems & set(atlasindex.WORD.findall(text_of(root / name, errors="replace")))
    ]
    of = uses(of_files(root, {*found, *tests}))
    collected = {row.path for row in of.rows.values() if row.path in tests and RUN_BY_NAME.search(row.symbol)}
    for place, users in of.called_by.items():
        if (path := of.rows[place].path) in found:
            for user, times in users.items():
                if of.rows[user].path in collected:
                    found[path][of.rows[user].path] += times
    return {path: sorted(calls, key=lambda test: (-calls[test], test)) for path, calls in found.items()}


def _first_line(source: Sequence[str], row: atlasindex.Row) -> str:
    """How a part is declared, past the comment or the decorators that lead it."""
    code = [line.strip() for line in source[row.start - 1 : row.end]]
    named = re.compile(rf"(?:async\s+def|def|class)\s+{re.escape(row.symbol)}\b")
    said = (line for line in code if line and not line.startswith(("//", "/*", "*", "# ")))
    return (next(filter(named.match, code), None) or next(said, row.symbol))[:LINE]


def _orders(index: atlasindex.Index, files: set[str], goal: str) -> dict[str, list[Place]]:
    """Each role's parts, best first. Ties go by path and line, so one tree has one order."""
    of = uses(index)

    def best(scores: Mapping[Place, float]) -> list[Place]:
        return sorted(scores, key=lambda place: (-scores[place], of.rows[place].path, of.rows[place].start))

    own = [place for place, row in of.rows.items() if row.path in files]
    own = [place for place in own if of.rows[place].symbol != PREAMBLE] or own  # a file of settings is all preamble
    orders = {}
    if own:
        for role, links in (("calls", of.calls), ("called by", of.called_by)):
            near: Counter[Place] = Counter()
            for place in own:
                near.update({other: n for other, n in links.get(place, {}).items() if of.rows[other].path not in files})
            orders[role] = best(near)
    if goal:
        scores = index.ranked(atlasindex.terms_of(goal), "words")
        orders["goal"] = [p for p in best(scores) if of.rows[p].path not in files and of.rows[p].symbol != PREAMBLE]
        orders["goal"] = orders["goal"][:FOUND]
    if not files and not goal:
        users = {place: len({of.rows[user].path for user in by}) for place, by in of.called_by.items()}
        orders["most used"] = best(users)
    # The file in hand is read in its own order: it is one text, and its parts explain each other.
    return ({"here": sorted(own, key=lambda p: (of.rows[p].path, of.rows[p].start))} if files else {}) | orders


def _held(path: str, text: str | None) -> list[tuple[str, list[int], str]]:
    """Each part of one file as (name, lines, text)."""
    lines = (text or "").splitlines()
    parts = parts_of(path, text)[0] if text else []
    return [(part.name, [part.first, part.last], "\n".join(lines[part.first - 1 : part.last])) for part in parts]


def standing(root: Path, parts: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Parts kept earlier, with the lines they stand on now: `lines` is null for one that is no longer there. A part is
    looked for again only when its file's bytes changed, and of two with one name the nearest is taken."""
    now, held, found = Snapshot(root), {}, []
    for part in parts:
        path, lines = part["path"], part["lines"]
        if now.content(path) != part["sha256"]:
            if path not in held:
                file = root / path
                held[path] = _held(path, text_of(file, errors="replace") if file.is_file() else None)
            places = [place for name, place, _ in held[path] if name == part["name"]]
            lines = min(places, key=lambda place: abs(place[0] - part["lines"][0]), default=None)
        found.append({"role": part["role"], "path": path, "lines": lines, "name": part["name"]})
    return found


def touched(root: Path, changes: Iterable[tuple[str, str | None, str | None]]) -> dict[str, Any]:
    """What a change did, part by part, and the parts it left alone that call one it changed. `changes` holds each file
    as (path, text before, text now). A removed part's lines are where it stood before."""
    rows: list[dict[str, Any]] = []
    for path, before, now in changes:
        was, held = _held(path, before), _held(path, now)
        same, old = {(name, text) for name, _, text in was}, {name for name, _, _ in was}
        gone: list[dict[str, Any]] = []
        rows += [
            {"how": "changed" if name in old else "added", "path": path, "lines": lines, "name": name}
            for name, lines, text in held
            if (name, text) not in same
        ]
        # Of several parts with one name, as many are removed as there are fewer now: an edited one is not also removed.
        stays = {(name, text) for name, _, text in held}
        fewer = Counter(name for name, _, _ in was) - Counter(name for name, _, _ in held)
        for name, lines, text in reversed(was):
            if fewer[name] > 0 and (name, text) not in stays:
                fewer[name] -= 1
                gone.append({"how": "removed", "path": path, "lines": lines, "name": name})
        rows += reversed(gone)
    of = uses(of_tree(root)) if rows else Uses({}, {}, {})
    mine = {(row["path"], row["lines"][0]) for row in rows if row["how"] != "removed"}
    users: Counter[Place] = Counter()
    for place, row in of.rows.items():
        if (row.path, row.start) in mine:
            users.update(of.called_by.get(place, {}))
    outside = [of.rows[place] for place in users if (of.rows[place].path, of.rows[place].start) not in mine]
    order = {(of.rows[place].path, of.rows[place].start): times for place, times in users.items()}
    outside.sort(key=lambda row: (-order[row.path, row.start], row.path, row.start))
    callers = [{"path": row.path, "lines": [row.start, row.end], "name": row.symbol} for row in outside]
    left_out = max(len(rows) - LISTED, 0) + max(len(callers) - LISTED, 0)
    return {"changed": rows[:LISTED], "callers": callers[:LISTED], "left_out": left_out}


def _line(part: Mapping[str, Any]) -> str:
    first, last = part["lines"]
    return f"  {first}-{last}  {part['declares']}\n"


def _size(text: str) -> int:
    return len(text.encode())


def repository_map(root: Path, files: Iterable[str] = (), goal: str = "", budget: int = MAP_TOKENS) -> dict[str, Any]:
    """The map as a record. Roles take turns, so a file with many callers does not crowd out what it calls."""

    @lru_cache(maxsize=16)
    def source(path: str) -> list[str]:
        return text_of(root / path, errors="replace").splitlines()

    index = of_tree(root)
    named = set(files)
    unread = sorted(named - index.checksums.keys())  # not tracked yet, or of a kind the index does not read
    orders = _orders(index, named, goal)
    rows = {(at, number): row for at, number, row in index.rows()}
    seen: set[Place] = set()
    parts: list[dict[str, Any]] = []
    headed: dict[tuple[str, str], int] = {}  # each role and file named so far, in the order the ranking met them
    spent = left_out = 0  # bytes, and parts
    for turn in zip_longest(*orders.values()):
        for role, place in zip(orders, turn, strict=True):
            if place is None or place in seen:
                continue
            seen.add(place)
            row = rows[place]
            heading = 0 if (role, row.path) in headed else _size(f"{role}: {row.path}\n")
            if tokens(spent + heading + _size(f"  {row.start}-{row.end}  \n")) > budget:
                left_out += 1
                continue
            part = {
                "role": role,
                "path": row.path,
                "lines": [row.start, row.end],
                "name": row.symbol,
                "declares": _first_line(source(row.path), row),
                "sha256": index.checksums[row.path],
            }
            cost = _size(_line(part)) + heading
            if tokens(spent + cost) > budget:
                left_out += 1
                continue
            spent += cost
            headed.setdefault((role, row.path), len(headed))
            parts.append(part)
    turn_of = {role: at for at, role in enumerate(orders)}
    parts.sort(key=lambda part: (turn_of[part["role"]], headed[part["role"], part["path"]], part["lines"]))
    return {
        "schema": "headron-map/1",
        "command": "map",
        "files": sorted(named),
        "unread": unread,
        "goal": goal,
        "budget": budget,
        "tokens": tokens(spent),
        "bytes": spent,
        "left_out": left_out,
        "parts": parts,
    }


def text_of_map(record: Mapping[str, Any]) -> str:
    """One heading per role and file, one line per part."""
    out = ""
    for (role, path), parts in groupby(record["parts"], key=lambda part: (part["role"], part["path"])):
        out += f"{role}: {path}\n" + "".join(map(_line, parts))
    return (
        f"{out}{len(record['parts'])} parts in about {record['tokens']} tokens; {record['left_out']} more did not fit"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="headron map", description=(__doc__ or "").splitlines()[0])
    parser.add_argument("files", nargs="*", help="the files the work is about; none maps the whole repository")
    parser.add_argument("--goal", default="", help="what the work is for, in words")
    parser.add_argument("--tokens", type=int, default=MAP_TOKENS, help="the most the map may cost")
    parser.add_argument("--json", action="store_true", help="emit the map as a JSON record")
    args = parser.parse_args(argv)
    root = worktree()
    try:
        files = [(Path.cwd() / name).resolve().relative_to(root.resolve()).as_posix() for name in args.files]
    except ValueError as error:
        print(f"REFUSED map: {error}", file=sys.stderr)
        return 2
    record = repository_map(root, files, args.goal, args.tokens)
    if record["unread"]:
        print(f"REFUSED map: not a tracked file the index reads: {', '.join(record['unread'])}", file=sys.stderr)
        return 2
    print(json.dumps(record, separators=(",", ":")) if args.json else text_of_map(record))
    return 0
