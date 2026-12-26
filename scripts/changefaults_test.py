"""Planted cases for changefaults.py: which faults it writes, and what it says about tests that do and do not look."""

from __future__ import annotations

import ast
import tempfile
from pathlib import Path

import microprogram
from changefaults import changed_lines, faults
from changerules import Change
from microresult import MicroResult
from testgroups import scratch_git

OLD = "def f(a):\n    return a\n"
NEW = OLD + "\n\ndef grade(n):\n    if n >= 50:\n        return n * 2\n    return 0\n"
WEAK = "from core import f, grade\n\nif __name__ == '__main__':\n    assert f(1) == 1\n    assert grade(60) == 120\n"
STRONG = WEAK + "    assert grade(50) == 100\n    assert grade(49) == 0\n"


def _fail(why: str) -> None:
    raise SystemExit(f"FAIL change.faults: {why}")


def fault_cases() -> None:
    """Each fault is one edit on a changed line that still parses, and an unchanged line gets none."""
    for line, says in (
        ("return a == 1", "`==` became `!=`"),
        ("return 'é' in a", "`in` became `not in`"),
        ("return a and b", "`and` became `or`"),
        ("if ready():\n        pass", "`ready()` became `not ready()`"),
        ("save(a)", "`save(a)` became `pass`"),
        ("raise ValueError(a)", "`raise ValueError(a)` became `pass`"),
        ("x = True", "`True` became `False`"),
        ("return build(a)", "`build(a)` became `None`"),
        ("'''text 3 and 4'''", ""),
    ):
        change = Change("core.py", OLD, f"{OLD}\n\ndef g(a, b):\n    {line}\n")
        said = [" ".join(fault.says.split()) for fault in faults(change)]
        if said != ([says] if says else []):
            _fail(f"{line!r} got {said}, expected {says!r}")
        if any(ast.dump(ast.parse(fault.text)) == ast.dump(ast.parse(change.after or "")) for fault in faults(change)):
            _fail(f"{line!r} got a fault that changes nothing")
    lines = {fault.line for fault in faults(Change("core.py", OLD, NEW))}
    if not lines <= changed_lines(Change("core.py", OLD, NEW)) or lines != {6, 7, 8}:
        _fail(f"the faults landed on lines {lines}")
    if faults(Change("core.py", NEW, NEW)) or faults(Change("core.py", OLD, "def f(:\n")):
        _fail("an unchanged file, or one that does not parse, got a fault")


def _asked(test: str, seconds: float = 60.0) -> MicroResult:
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        scratch_git(root, "init", "-q", "-b", "main")
        (root / "core.py").write_text(OLD, encoding="utf-8")
        (root / "core_test.py").write_text(test, encoding="utf-8")
        scratch_git(root, "add", "-A")
        scratch_git(root, "commit", "-qm", "start")
        (root / "core.py").write_text(NEW, encoding="utf-8")
        said = microprogram.run("change.faults", {"root": scratch, "base": "HEAD", "seconds": seconds})
        if (root / "core.py").read_text(encoding="utf-8") != NEW:
            _fail("a fault was written to the person's own file")
        return said


def verdict_cases() -> None:
    strong, weak = _asked(STRONG), _asked(WEAK)
    if strong.status != "ok" or strong.output["share"] != 1.0 or strong.output["noticed"] != 3:
        _fail(f"tests that check every line answered {strong.status}: {strong.output or strong.evidence_refs}")
    missed = [(row["line"], row["says"]) for row in (weak.output or {}).get("missed", [])]
    if weak.status != "refused" or missed != [(6, "`>=` became `>`"), (8, "`0` became `1`")]:
        _fail(f"tests that skip the boundary answered {weak.status}: {missed or weak.evidence_refs}")
    for test, why in (
        ("import core\n\nif __name__ == '__main__':\n    raise SystemExit(1)\n", "already fails"),
        ("if False:\n    import core\n\nif __name__ == '__main__':\n    pass\n", "never loads the file"),
        ("", "does not import the file"),
    ):
        said = _asked(test)
        if said.status != "unknown" or not (said.output or {}).get("untested"):
            _fail(f"a test that {why} answered {said.status}: {said.evidence_refs}")
        if (said.output["failing"] == ["core_test.py"]) != (why == "already fails"):
            _fail(f"a test that {why} was reported as failing: {said.output['failing']}")
    if (spent := _asked(STRONG, 0.001)).status != "unknown":
        _fail(f"a spent time budget answered {spent.status}")


def fault_plan_and_verdict_cases() -> None:
    fault_cases()
    verdict_cases()


if __name__ == "__main__":
    fault_plan_and_verdict_cases()
    print("changefaults: PASS")
