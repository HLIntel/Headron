"""`headron mind --micro change.faults [base] [seconds]`: would the tests notice if a line this change touched were wrong?

Each fault changes one thing on one changed line of Python: a comparison, an `and`, a constant, a returned value, a
call that is dropped. The tests that load that file then run in a copy of the tree. A fault no test notices is a line
the change added and nothing checks. The work stops at the time budget and says how many faults it did not try.

A test that passes proves nothing until it is shown to load the file. So each file is first replaced by one that only
raises, and a test that still passes is not counted (an installed copy of the package is the usual reason).

proves: each fault in `missed` was planted alone, and the tests it names still passed
does_not_prove: that a missed fault is a defect, since some change nothing a caller can see; anything about code that
  is not Python; that the tests check the right thing where a fault was noticed
closed_by: changefaults_test.py, which plants a tested line, an untested one, a test that never loads the file, a
  test that already fails and a budget that runs out
"""

from __future__ import annotations

import ast
import difflib
import os
import re
import sys
import tempfile
import time
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import effects
import gaterunner
import mutants
from atlascore import ls_files, parsed_python, text_of, walked
from changeproof import FAULTS, NO_BASE, Judge, asked, changed, read
from changerules import Change, functions, is_test
from microresult import MicroResult

BUDGET_S = 60.0
TRIED = 8  # test files asked whether they load one changed file
TESTS = 3  # test files run for one changed file: those named after it first, and `missed` names the ones that ran
FIRST_RUN_S = 60.0  # the tests as they are; a fault then gets four times what they took
RAISES = "raise RuntimeError('planted: does any test load this file?')\n"
_SWAPS: dict[type[ast.AST], tuple[str, str]] = {
    ast.Eq: ("==", "!="),
    ast.NotEq: ("!=", "=="),
    ast.Lt: ("<", "<="),
    ast.LtE: ("<=", "<"),
    ast.Gt: (">", ">="),
    ast.GtE: (">=", ">"),
    ast.In: ("in", "not in"),
    ast.Is: ("is", "is not"),
    ast.And: ("and", "or"),
    ast.Or: ("or", "and"),
}


@dataclass(frozen=True)
class Fault:
    path: str
    line: int
    says: str
    text: str  # the whole file with this one fault in it


def changed_lines(change: Change) -> set[int]:
    """The lines of the new text that the old one does not have, counted from 1."""
    old, new = (change.before or "").split("\n"), (change.after or "").split("\n")
    blocks = difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes()
    return {line + 1 for kind, _, _, start, end in blocks if kind != "equal" for line in range(start, end)}


def _edits(node: ast.AST) -> Iterator[tuple[ast.expr | ast.stmt, ast.expr | ast.stmt | None, str, str]]:
    """(from this node, to that one or itself, the text to find there or "" for all of it, its replacement)."""
    if isinstance(node, ast.Compare) and type(node.ops[0]) in _SWAPS:
        yield node.left, node.comparators[0], *_SWAPS[type(node.ops[0])]
    elif isinstance(node, ast.BoolOp):
        yield node.values[0], node.values[1], *_SWAPS[type(node.op)]
    elif isinstance(node, (ast.If, ast.While)) and isinstance(node.test, (ast.Name, ast.Call, ast.Attribute)):
        yield node.test, None, "", f"not {ast.unparse(node.test)}"
    elif isinstance(node, ast.Return) and node.value and not isinstance(node.value, ast.Constant):
        yield node.value, None, "", "None"
    elif isinstance(node, ast.Constant) and isinstance(node.value, (bool, int)):
        yield node, None, "", str(not node.value if isinstance(node.value, bool) else node.value + 1)
    elif isinstance(node, ast.Raise) or (isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)):
        yield node, None, "", "pass"


def _telling(node: ast.AST) -> int:
    """A line holds one fault, so the one closest to a mistake a person makes goes first: a boundary, then a value."""
    kinds = ((ast.Compare,), (ast.BoolOp,), (ast.If, ast.While), (ast.Constant,), (ast.Return,))
    return next((place for place, kind in enumerate(kinds) if isinstance(node, kind)), len(kinds))


def faults(change: Change) -> list[Fault]:
    """At most one fault for each changed line, those of different functions first."""
    tree = parsed_python(change.after or "", change.path)
    if tree is None:
        return []
    data, touched = (change.after or "").encode(), changed_lines(change)
    starts = [0]
    for row in data.splitlines(keepends=True):
        starts.append(starts[-1] + len(row))
    found: dict[int, Fault] = {}
    # A setting, a limit or an option is a choice, not logic: a test that pins its value only repeats it.
    chosen = [n.value for n in walked(tree) if isinstance(n, ast.keyword)]
    chosen += [n for n in tree.body if isinstance(n, (ast.Assign, ast.AnnAssign))]
    settings = {id(part) for node in chosen for part in walked(node) if isinstance(part, ast.Constant)}
    for node in sorted(walked(tree), key=_telling):
        for first, last, old, new in () if id(node) in settings else _edits(node):
            end_line, end_column = first.end_lineno or first.lineno, first.end_col_offset or 0
            start, stop = starts[first.lineno - 1] + first.col_offset, starts[end_line - 1] + end_column
            if last is not None:
                start, stop = stop, starts[last.lineno - 1] + last.col_offset
            was = data[start:stop].decode()
            now = was.replace(old, new, 1) if old else new
            text = (data[:start] + now.encode() + data[stop:]).decode()
            line = data.count(b"\n", 0, start) + 1
            if line in touched and line not in found and now != was and parsed_python(text, change.path):
                says = f"`{' '.join(was.split())[:60]}` became `{' '.join(now.split())[:60]}`"
                found[line] = Fault(change.path, line, says, text)
    spans = [(getattr(node, "lineno", 0), getattr(node, "end_lineno", 0)) for _, node in functions(tree)]
    turn: dict[int, int] = {}
    order = []
    for line in sorted(found):
        inside = max((start for start, end in spans if start <= line <= end), default=0)
        turn[inside] = turn.get(inside, 0) + 1
        order.append((turn[inside], line))
    return [found[line] for _, line in sorted(order)]


class _Copy:
    """A copy of the tree the tests run in, so no fault is ever written to the person's own files."""

    def __init__(self, root: Path, into: Path, until: float) -> None:
        self.top, self.until = into, until
        self.files = ls_files(root, flags=("--cached", "--others", "--exclude-standard"))
        mutants.commit_copy(root, self.files, into)
        paths = [str(into), str(into / "src")]
        self._env = os.environ | {"PYTHONPATH": os.pathsep.join(paths)}

    def passes(self, test: str, limit: float) -> bool | None:
        """Whether one test file passes here; None when it ran out of time, which decides nothing."""
        limit = min(limit, self.until - time.monotonic())
        if limit <= 0:
            return None
        alone = "__main__" in text_of(self.top / test)
        argv = [test] if alone else ["-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", test]
        done = gaterunner.capture([sys.executable, *argv], cwd=self.top, env=self._env, timeout=limit, keep=4096)
        return None if done.stopped else done.returncode == 0

    def with_text(self, path: str, text: str, tests: Mapping[str, float]) -> bool | None:
        """Whether every test still passes with `text` in `path`: False at the first that fails."""
        target = self.top / path
        kept = target.read_bytes()
        target.write_text(text, encoding="utf-8", newline="")
        try:
            said: list[bool | None] = [True]
            for test, took in tests.items():
                said.append(self.passes(test, max(5.0, 4 * took)))
                if said[-1] is False:
                    return False
            return None if None in said else True
        finally:
            target.write_bytes(kept)


def tests_of(root: Path, path: str, listed: list[str]) -> list[str]:
    """Test files that may load this module, likeliest first: called after it, naming it, naming a module that does."""

    def named(paths: list[str], stems: set[str]) -> set[str]:
        names = re.compile(rf"\b(?:{'|'.join(map(re.escape, sorted(stems)))})\b")
        return {p for p in paths if names.search(text_of(root / p, errors="replace"))} if stems else set()

    code = [p for p in listed if p.endswith(".py") and (root / p).is_file()]
    stem = Path(path).stem if Path(path).stem != "__init__" else Path(path).parent.name
    direct = named(code, {stem})
    users = {Path(p).stem for p in direct if not is_test(p) and p != path}
    tests = [p for p in code if is_test(p)]
    found = named(tests, users | {stem})
    return sorted(found, key=lambda p: (stem not in Path(p).stem, p not in direct, p))[:TRIED]


def measure(root: Path, changes: list[Change], budget: float) -> dict[str, Any]:
    """Every fault tried until the budget ends, and why any file or fault was left out."""
    until = time.monotonic() + budget
    out: dict[str, Any] = {
        "planted": 0,
        "noticed": 0,
        "missed": [],
        "undecided": 0,
        "not_tried": 0,
        "untested": [],
        "failing": [],
    }
    with tempfile.TemporaryDirectory(prefix="headron-faults-") as folder:
        copy = _Copy(root, Path(folder), until)
        queue = []
        for change in changes:
            if not (planned := faults(change)):
                continue
            tests: dict[str, float] = {}
            for test in tests_of(root, change.path, copy.files):
                if len(tests) == TESTS or time.monotonic() >= until:
                    break
                began = time.monotonic()
                passed = copy.passes(test, FIRST_RUN_S)
                if passed is False and test not in out["failing"]:
                    out["failing"].append(test)
                if passed and copy.with_text(change.path, RAISES, {test: 15.0}) is False:
                    tests[test] = time.monotonic() - began
            if tests:
                queue += [(turn, fault, tests) for turn, fault in enumerate(planned)]
            else:
                why = "no test that passes loads this file" if time.monotonic() < until else "the time ran out first"
                out["untested"].append({"path": change.path, "faults": len(planned), "why": why})
        for _, fault, tests in sorted(queue, key=lambda row: row[0]):
            if time.monotonic() >= until:
                out["not_tried"] += 1
                continue
            passed = copy.with_text(fault.path, fault.text, tests)
            out["planted"] += 1
            out["undecided"] += passed is None
            out["noticed"] += passed is False
            if passed:
                out["missed"].append({"path": fault.path, "line": fault.line, "says": fault.says, "tests": [*tests]})
    return out


class ChangeFaults(Judge):
    """How many faults on the changed lines the tests notice. context: base and root, and `seconds` for the budget (the CLI: `[base] [seconds]`)."""

    name = "change.faults"
    timeout_s = 600.0
    declared = effects.Declared({"read", "write", "spawn"}, {"git", Path(sys.executable).name})

    def run(self, context: Mapping[str, Any]) -> MicroResult:
        try:
            root, base = asked(context)
            seconds = float(context.get("seconds") or next(iter((context.get("args") or ())[1:]), BUDGET_S))
            changes, _ = read(root, base, changed(root, base), (".py",))
            code = [c for c in changes if c.after is not None and not is_test(c.path)]
            output = measure(root, code, seconds)
        except FAULTS as error:
            return self._answer("unknown", None, (str(error),), f"{NO_BASE}{self.name} <ref>")
        decided = output["noticed"] + len(output["missed"])
        output = {"base": base, "share": round(output["noticed"] / decided, 3) if decided else None, **output}
        said = [
            f"{m['path']}:{m['line']}: {m['says']}, and {len(m['tests'])} test file(s) still passed"
            for m in output["missed"]
        ]
        said += [f"{test} fails before any fault is planted, so it was not used" for test in output["failing"]]
        if output["missed"]:
            return self._answer("refused", output, said, "add a test that fails for each line, or say why none can")
        left = [*said, *(f"{row['path']}: {row['why']}" for row in output["untested"])]
        left += [f"{output[key]} fault(s) {key.replace('_', ' ')}" for key in ("undecided", "not_tried") if output[key]]
        if left or not decided:
            why = left or [f"no changed line of Python can hold a fault since {base[:12]}"]
            return self._answer("unknown", output, why, "add a test that loads the file, or give it more seconds")
        return self._answer("ok", output, (f"the tests noticed all {decided} faults on the changed lines",), None)
